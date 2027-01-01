"""End-to-end verification of Screenshot/Photo Multi-Transaction OCR Upload (POST /api/sms/ocr).

Renders a real PNG image containing 3 Korean card approval/cancel SMS messages
via macOS AppKit/CoreText, runs real Apple Vision OCR through live HTTP endpoints
(both JSON base64 and multipart/form-data), verifies multi-tx extraction, SSE
broadcast, duplicate deduplication, preview mode (auto_save=False), PIN auth gate,
and Render Docker Tesseract dependencies.
"""

from __future__ import annotations

import base64
import http.client
import json
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from unittest import mock

from backend.database import Database
from backend.ocr_service import (
    _reconstruct_lines_from_tsv,
    _slice_tall_image_bounds,
    extract_transactions_from_image,
)
from backend.server import create_server

REPO_ROOT = Path(__file__).resolve().parent.parent

SAMPLE_OCR_TEXT = """[Web발신]
신한카드승인 홍*동(1234) 12/28 09:15
6,500원 일시불
스타벅스코리아

[Web발신]
KB국민체크(8901) 승인
홍*동님 12/29 08:25
일시불 58,400원 티머니 후불교통

[Web발신]
삼성카드승인취소 홍*동
12/30 14:20
45,000원 일시불
쿠팡(주)"""

SAMPLE_CARD_APP_5_ITEMS_TEXT = """신한카드 이용내역
12월 31일 (목)

스타벅스 강남역점
14:23 · 일시불
-6,500원

쿠팡(주)
11:05 · 신한카드 Deep Dream · 일시불
-45,900원

배달의민족
19:40 · 3개월 할부
-28,500원

GS25 역삼점
09:12 · 일시불
-4,800원

교보문고 광화문점
16:30 · 일시불
-18,000원"""


def render_korean_sms_pngs(items: list[tuple[str, Path, int]]) -> None:
    """Compile headless CoreGraphics/CoreText renderer once and render 1..N crisp Korean PNGs."""
    swift_code = r"""
import CoreGraphics
import CoreText
import Foundation
import ImageIO

let text = CommandLine.arguments[1]
let outPath = CommandLine.arguments[2]
let height = Int(CommandLine.arguments[3]) ?? 1040

let width = 920
let colorSpace = CGColorSpaceCreateDeviceRGB()
guard let ctx = CGContext(
    data: nil,
    width: width,
    height: height,
    bitsPerComponent: 8,
    bytesPerRow: width * 4,
    space: colorSpace,
    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
) else {
    fputs("Failed to create CGContext\n", stderr)
    exit(1)
}

ctx.setFillColor(red: 1.0, green: 1.0, blue: 1.0, alpha: 1.0)
ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))

let font = CTFontCreateWithName("AppleSDGothicNeo-Medium" as CFString, 30.0, nil)
let black = CGColor(colorSpace: colorSpace, components: [0.0, 0.0, 0.0, 1.0])!
let attrs: [CFString: Any] = [
    kCTFontAttributeName: font,
    kCTForegroundColorAttributeName: black
]

let lines = text.components(separatedBy: "\n")
var y: CGFloat = CGFloat(height) - 68.0
for line in lines {
    if !line.isEmpty {
        let attrStr = CFAttributedStringCreate(nil, line as CFString, attrs as CFDictionary)!
        let ctLine = CTLineCreateWithAttributedString(attrStr)
        ctx.textPosition = CGPoint(x: 52.0, y: y)
        CTLineDraw(ctLine, ctx)
    }
    y -= 48.0
}

guard let cgImg = ctx.makeImage() else {
    fputs("Failed to make CGImage\n", stderr)
    exit(1)
}
let outURL = URL(fileURLWithPath: outPath) as CFURL
guard let dest = CGImageDestinationCreateWithURL(outURL, "public.png" as CFString, 1, nil) else {
    fputs("Failed to create PNG destination\n", stderr)
    exit(1)
}
CGImageDestinationAddImage(dest, cgImg, nil)
if !CGImageDestinationFinalize(dest) {
    fputs("Failed to finalize PNG\n", stderr)
    exit(1)
}
"""
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        swift_path = td_path / "render_png.swift"
        bin_path = td_path / "render_png"
        mod_cache = td_path / "module_cache"
        mod_cache.mkdir()
        swift_path.write_text(swift_code, encoding="utf-8")

        comp = subprocess.run(
            [
                "/usr/bin/swiftc",
                "-module-cache-path",
                str(mod_cache),
                str(swift_path),
                "-o",
                str(bin_path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if comp.returncode != 0:
            raise RuntimeError(f"Failed compiling PNG renderer: {comp.stderr}")

        for text, out_path, height in items:
            run = subprocess.run(
                [str(bin_path), text, str(out_path), str(height)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if run.returncode != 0:
                raise RuntimeError(f"Failed running PNG renderer: {run.stderr}")


def build_multipart_body(
    fields: dict[str, str],
    files: list[tuple[str, str, str, bytes]],
    boundary: str = "----CardGlanceTestBoundary7MA4YWxkTrZu0gW",
) -> tuple[bytes, str]:
    """Build RFC 2046 multipart/form-data payload."""
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode("utf-8")
        )
    for field_name, filename, content_type, data in files:
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n".encode("utf-8")
            + data
            + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class TestDockerfileOCRDependencies(unittest.TestCase):
    """Verify Render Docker image installs fast Tesseract Korean/English OCR, OMP_THREAD_LIMIT=1 & Pillow."""

    def test_dockerfile_contains_tesseract_and_pillow(self) -> None:
        df_text = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
        for pkg in (
            "OMP_THREAD_LIMIT=1",
            "tesseract-ocr",
            "tesseract-ocr-kor",
            "tesseract-ocr-eng",
            "pillow",
        ):
            self.assertIn(pkg, df_text, f"Dockerfile missing {pkg}")
        self.assertNotIn("tessdata_best", df_text, "Heavy tessdata_best should not be downloaded on Render Free")


class TestTesseractTSVAndTilingHelpers(unittest.TestCase):
    """Unit tests for Tesseract TSV visual-row reconstruction & tall scrolling screenshot tiling."""

    def test_tsv_visual_row_reconstruction_joins_two_columns(self) -> None:
        # Simulate Tesseract reading left column first, then right column (scrambled order!)
        header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
        rows = [
            header,
            "5\t1\t1\t1\t1\t1\t40\t100\t120\t28\t95\t스타벅스",
            "5\t1\t1\t1\t1\t2\t170\t102\t110\t28\t94\t강남역점",
            "5\t1\t1\t1\t2\t1\t40\t180\t110\t28\t96\t쿠팡(주)",
            "5\t1\t1\t1\t3\t1\t40\t260\t140\t28\t95\t배달의민족",
            # Right-aligned amounts emitted later in a separate block!
            "5\t1\t2\t1\t1\t1\t680\t101\t130\t28\t97\t-6,500원",
            "5\t1\t2\t1\t2\t1\t670\t179\t140\t28\t96\t-45,900원",
            "5\t1\t2\t1\t3\t1\t670\t261\t140\t28\t96\t-28,500원",
        ]
        reconstructed = _reconstruct_lines_from_tsv("\n".join(rows))
        self.assertEqual(
            reconstructed.splitlines(),
            [
                "스타벅스 강남역점 -6,500원",
                "쿠팡(주) -45,900원",
                "배달의민족 -28,500원",
            ],
        )

    def test_tall_scrolling_screenshot_vertical_tiling(self) -> None:
        # Normal height <= 2600 -> single unsplit tile
        self.assertEqual(_slice_tall_image_bounds(1800), [(0, 1800)])

        # Tall scrolling screenshot (1170 x 4500) -> 3 overlapping strips covering [0, 4500]
        bounds = _slice_tall_image_bounds(4500, tile_height=2200, overlap=240, tall_threshold=2600)
        self.assertEqual(len(bounds), 3)
        self.assertEqual(bounds[0], (0, 2200))
        self.assertEqual(bounds[-1][1], 4500)
        for i in range(1, len(bounds)):
            prev_y0, prev_y1 = bounds[i - 1]
            cur_y0, cur_y1 = bounds[i]
            self.assertLess(cur_y0, prev_y1)
            self.assertGreaterEqual(prev_y1 - cur_y0, 240)


class TestRealPNGMultiTransactionOCRUpload(unittest.TestCase):
    """Live server end-to-end tests uploading real rendered PNGs & testing POST /api/sms/parse-multi."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._img_tmpdir = tempfile.TemporaryDirectory()
        cls.png_path = Path(cls._img_tmpdir.name) / "multi_card_sms.png"
        cls.card_app_png_path = Path(cls._img_tmpdir.name) / "card_app_5items.png"
        if sys.platform == "darwin":
            render_korean_sms_pngs(
                [
                    (SAMPLE_OCR_TEXT, cls.png_path, 1040),
                    (SAMPLE_CARD_APP_5_ITEMS_TEXT, cls.card_app_png_path, 1280),
                ]
            )
            cls.png_bytes = cls.png_path.read_bytes()
            cls.card_app_png_bytes = cls.card_app_png_path.read_bytes()
        else:
            cls.png_bytes = b""
            cls.card_app_png_bytes = b""

    @classmethod
    def tearDownClass(cls) -> None:
        cls._img_tmpdir.cleanup()

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "ocr_live.db"
        self.server = create_server(
            host="127.0.0.1",
            port=0,
            db_path=self.db_path,
            auto_seed=False,
            quiet=True,
        )
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=3.0)
        self._tmpdir.cleanup()

    def request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 45.0,
    ) -> tuple[int, dict[str, str], dict[str, Any]]:
        req_headers = dict(headers or {})
        body = raw_body
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json; charset=utf-8")
        req = urllib.request.Request(f"{self.base_url}{path}", data=body, headers=req_headers, method=method)
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, hdrs, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            hdrs = {k.lower(): v for k, v in err.headers.items()}
            return err.code, hdrs, json.loads(err.read().decode("utf-8"))

    @unittest.skipUnless(sys.platform == "darwin", "Real macOS Vision OCR test requires macOS")
    def test_real_png_base64_multipart_autosave_dedup_sse_and_pin_gate(self) -> None:
        self.assertGreater(len(self.png_bytes), 1000)

        # 0) /api/meta reports ocr_available=True and engine
        status, _, meta = self.request_json("GET", "/api/meta")
        self.assertEqual(status, 200)
        self.assertTrue(meta["ocr_available"])
        self.assertTrue(len(meta["ocr_engine"]) > 0)

        b64 = "data:image/png;base64," + base64.b64encode(self.png_bytes).decode("ascii")

        # 1) Preview mode (auto_save=False) via JSON base64 -> detects 3 transactions, saves 0
        status, _, preview = self.request_json(
            "POST",
            "/api/sms/ocr",
            json_body={
                "auto_save": False,
                "images": [
                    {
                        "filename": "multi_card_sms.png",
                        "mime_type": "image/png",
                        "data_base64": b64,
                    }
                ],
            },
        )
        self.assertEqual(status, 200, f"Unexpected OCR preview status {status}: {preview}")
        self.assertTrue(preview["ok"], f"OCR preview failed: {preview}")
        self.assertEqual(preview["auto_save"], False)
        self.assertEqual(preview["image_count"], 1)
        self.assertEqual(preview["detected_count"], 3, f"Expected 3 items, raw_texts={preview.get('raw_texts')}")
        self.assertEqual(preview["created_count"], 0)
        self.assertTrue(all(it["status"] == "ready" for it in preview["items"]))

        # Confirm DB is still completely empty after preview
        _, _, tx_empty = self.request_json("GET", "/api/transactions")
        self.assertEqual(tx_empty["total"], 0)

        # 2) Auto-save mode (auto_save=True) via JSON base64 + verify SSE broadcast!
        connected_evt = threading.Event()
        events_q: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue()
        stop_flag = threading.Event()

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10.0)
        conn.request("GET", "/api/events")
        sse_resp = conn.getresponse()
        self.assertEqual(sse_resp.status, 200)

        def reader() -> None:
            cur_ev = ""
            try:
                while not stop_flag.is_set():
                    raw = sse_resp.readline()
                    if not raw:
                        break
                    line = raw.decode("utf-8", errors="replace").strip()
                    if line == ": connected":
                        connected_evt.set()
                    elif line.startswith("event:"):
                        cur_ev = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        events_q.put((cur_ev, json.loads(line.split(":", 1)[1].strip())))
                        cur_ev = ""
            except OSError:
                pass

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        try:
            self.assertTrue(connected_evt.wait(timeout=3.0))

            status, _, saved = self.request_json(
                "POST",
                "/api/sms/ocr",
                json_body={
                    "auto_save": True,
                    "images": [
                        {
                            "filename": "multi_card_sms.png",
                            "mime_type": "image/png",
                            "data_base64": b64,
                        }
                    ],
                },
            )
            self.assertEqual(status, 200)
            self.assertTrue(saved["ok"])
            self.assertEqual(saved["detected_count"], 3)
            self.assertEqual(saved["created_count"], 3)
            self.assertEqual(saved["duplicate_count"], 0)
            self.assertTrue(all(it["status"] == "created" for it in saved["items"]))

            # Verify extracted card companies, debit/transit, and negative cancel amount
            txs_created = [it["transaction"] for it in saved["items"]]
            companies = {tx["card_company"] for tx in txs_created}
            self.assertEqual(companies, {"신한카드", "KB국민카드", "삼성카드"})
            amounts = sorted(tx["amount"] for tx in txs_created)
            self.assertEqual(amounts, [-45000, 6500, 58400])
            kb_tx = next(tx for tx in txs_created if tx["card_company"] == "KB국민카드")
            self.assertEqual(kb_tx["payment_method"], "debit")
            self.assertEqual(kb_tx["tax_special_type"], "transit")

            # Verify SSE broadcast fired (data_reset for >1 created)
            ev_type, ev_data = events_q.get(timeout=3.0)
            self.assertEqual(ev_type, "data_reset")
            self.assertEqual(ev_data["action"], "ocr_upload")
            self.assertEqual(ev_data["created_count"], 3)

            # Confirm DB now has exactly 3 rows
            _, _, tx_after = self.request_json("GET", "/api/transactions")
            self.assertEqual(tx_after["total"], 3)

            # 3) Upload exact same PNG again via multipart/form-data -> ALL 3 marked duplicate!
            mp_body, mp_ct = build_multipart_body(
                fields={"auto_save": "true"},
                files=[("images", "multi_card_sms.png", "image/png", self.png_bytes)],
            )
            status, _, dup_res = self.request_json(
                "POST",
                "/api/sms/ocr",
                raw_body=mp_body,
                headers={"Content-Type": mp_ct},
            )
            self.assertEqual(status, 200)
            self.assertTrue(dup_res["ok"])
            self.assertEqual(dup_res["detected_count"], 3)
            self.assertEqual(dup_res["created_count"], 0)
            self.assertEqual(dup_res["duplicate_count"], 3)
            self.assertTrue(all(it["status"] == "duplicate" for it in dup_res["items"]))

            # DB still has exactly 3 rows
            _, _, tx_still = self.request_json("GET", "/api/transactions")
            self.assertEqual(tx_still["total"], 3)

            # 4) Enable PIN lock -> unauthenticated POST /api/sms/ocr returns 401 auth_required=True!
            status, pin_hdrs, _ = self.request_json("POST", "/api/auth/pin", json_body={"new_pin": "2580"})
            self.assertEqual(status, 200)
            cookie_pair = pin_hdrs["set-cookie"].split(";", 1)[0].strip()

            status, _, unauth = self.request_json(
                "POST",
                "/api/sms/ocr",
                json_body={"auto_save": False, "data_base64": b64, "filename": "locked.png"},
            )
            self.assertEqual(status, 401)
            self.assertTrue(unauth.get("auth_required"))

            # Authenticated with session cookie -> 200 OK!
            status, _, authed = self.request_json(
                "POST",
                "/api/sms/ocr",
                json_body={"auto_save": False, "data_base64": b64, "filename": "unlocked.png"},
                headers={"Cookie": cookie_pair},
            )
            self.assertEqual(status, 200)
            self.assertTrue(authed["ok"])
            self.assertEqual(authed["detected_count"], 3)
        finally:
            stop_flag.set()
            conn.close()
            t.join(timeout=2.0)

    @unittest.skipUnless(sys.platform == "darwin", "Real macOS Vision OCR test requires macOS")
    def test_real_png_5item_card_app_usage_history_screenshot(self) -> None:
        self.assertGreater(len(self.card_app_png_bytes), 1000)
        b64 = "data:image/png;base64," + base64.b64encode(self.card_app_png_bytes).decode("ascii")

        status, _, res = self.request_json(
            "POST",
            "/api/sms/ocr",
            json_body={
                "auto_save": True,
                "images": [
                    {
                        "filename": "card_app_5items.png",
                        "mime_type": "image/png",
                        "data_base64": b64,
                    }
                ],
            },
        )
        self.assertEqual(status, 200, f"Card-app OCR failed: {res}")
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(res["detected_count"], 4, f"Expected >=4 items, got {res}")
        self.assertGreaterEqual(res["created_count"], 4)

        # In card-app usage lists, leading '-' (-6,500원) is normal spending -> approval & positive amount!
        txs = [it["transaction"] for it in res["items"] if it.get("transaction")]
        self.assertGreaterEqual(len(txs), 4)
        for tx in txs:
            self.assertEqual(tx["tx_type"], "approval", f"Expected approval for card-app expense: {tx}")
            self.assertGreater(tx["amount"], 0)
            self.assertEqual(tx["card_company"], "신한카드")

        amounts = {tx["amount"] for tx in txs}
        self.assertIn(6500, amounts)
        self.assertIn(45900, amounts)
        self.assertIn(28500, amounts)

    def test_parse_multi_endpoint_preview_autosave_dedup_sse_and_pin_gate(self) -> None:
        # 1) auto_save=False preview -> extracts all 5 items without writing to DB
        status, _, preview = self.request_json(
            "POST",
            "/api/sms/parse-multi",
            json_body={"text": SAMPLE_CARD_APP_5_ITEMS_TEXT, "auto_save": False},
        )
        self.assertEqual(status, 200)
        self.assertTrue(preview["ok"])
        self.assertEqual(preview["detected_count"], 5)
        self.assertEqual(preview["created_count"], 0)
        self.assertTrue(all(it["status"] == "ready" for it in preview["items"]))

        _, _, tx_empty = self.request_json("GET", "/api/transactions")
        self.assertEqual(tx_empty["total"], 0)

        # 2) auto_save=True -> inserts all 5 items
        status, _, saved = self.request_json(
            "POST",
            "/api/sms/parse-multi",
            json_body={"text": SAMPLE_CARD_APP_5_ITEMS_TEXT, "auto_save": True},
        )
        self.assertEqual(status, 200)
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["detected_count"], 5)
        self.assertEqual(saved["created_count"], 5)
        self.assertEqual(saved["duplicate_count"], 0)

        # 3) Replay same text -> all 5 duplicates
        status, _, dup = self.request_json(
            "POST",
            "/api/sms/parse-multi",
            json_body={"text": SAMPLE_CARD_APP_5_ITEMS_TEXT, "auto_save": True},
        )
        self.assertEqual(status, 200)
        self.assertEqual(dup["created_count"], 0)
        self.assertEqual(dup["duplicate_count"], 5)

        # 4) PIN Auth Gate blocks unauthenticated POST /api/sms/parse-multi with 401
        status, pin_hdrs, _ = self.request_json("POST", "/api/auth/pin", json_body={"new_pin": "2580"})
        self.assertEqual(status, 200)
        cookie_pair = pin_hdrs["set-cookie"].split(";", 1)[0].strip()

        status, _, unauth = self.request_json(
            "POST",
            "/api/sms/parse-multi",
            json_body={"text": SAMPLE_CARD_APP_5_ITEMS_TEXT, "auto_save": False},
        )
        self.assertEqual(status, 401)
        self.assertTrue(unauth.get("auth_required"))

        status, _, authed = self.request_json(
            "POST",
            "/api/sms/parse-multi",
            json_body={"text": SAMPLE_CARD_APP_5_ITEMS_TEXT, "auto_save": False},
            headers={"Cookie": cookie_pair},
        )
        self.assertEqual(status, 200)
        self.assertTrue(authed["ok"])
        self.assertEqual(authed["detected_count"], 5)

    def test_gemini_setting_isolation_structured_json_delimited_parse_and_zero_data_loss(self) -> None:
        # 1) gemini_api_key saved via PATCH /api/settings NEVER leaks in GET /api/settings
        status, _, s0 = self.request_json("GET", "/api/settings")
        self.assertEqual(status, 200)
        self.assertNotIn("gemini_api_key", s0)
        self.assertFalse(s0["gemini_ocr_enabled"])

        status, _, s1 = self.request_json(
            "PATCH",
            "/api/settings",
            json_body={"gemini_api_key": "AIzaSy-test-secret-key-12345"},
        )
        self.assertEqual(status, 200)
        self.assertNotIn("gemini_api_key", s1)
        self.assertTrue(s1["gemini_ocr_enabled"])

        status, _, meta1 = self.request_json("GET", "/api/meta")
        self.assertTrue(meta1["gemini_ocr_enabled"])
        self.assertEqual(meta1["ocr_engine"], "gemini_vision")
        self.assertEqual(self.server.db.get_gemini_api_key(), "AIzaSy-test-secret-key-12345")

        # Clearing gemini_api_key with "" resets gemini_ocr_enabled to False
        status, _, s2 = self.request_json("PATCH", "/api/settings", json_body={"gemini_api_key": ""})
        self.assertEqual(status, 200)
        self.assertNotIn("gemini_api_key", s2)
        self.assertFalse(s2["gemini_ocr_enabled"])

        # 2) Mocked Gemini Vision structured JSON converts cleanly into parse_card_sms dicts with dedup_hash
        fake_gemini_payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "raw_text": "스타벅스 6,500원\n티머니 50,000원\n쿠팡 취소 20,000원",
                                        "transactions": [
                                            {
                                                "card_company": "신한카드",
                                                "payment_method": "credit",
                                                "merchant": "스타벅스 강남점",
                                                "amount": 6500,
                                                "tx_type": "approval",
                                                "installment_months": 0,
                                                "tx_datetime": "2026-12-31T09:15:00",
                                                "category": "식비",
                                            },
                                            {
                                                "card_company": "카카오뱅크",
                                                "payment_method": "debit",
                                                "merchant": "티머니 후불교통",
                                                "amount": 50000,
                                                "tx_type": "approval",
                                                "installment_months": 0,
                                                "tx_datetime": "2026-12-31T08:00:00",
                                                "category": "교통/차량",
                                            },
                                            {
                                                "card_company": "삼성카드",
                                                "payment_method": "credit",
                                                "merchant": "쿠팡(주)",
                                                "amount": 20000,
                                                "tx_type": "cancel",
                                                "installment_months": 0,
                                                "tx_datetime": "2026-12-31T14:00:00",
                                                "category": "쇼핑/생활",
                                            },
                                        ],
                                    },
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }

        class _FakeResp:
            def read(self) -> bytes:
                return json.dumps(fake_gemini_payload, ensure_ascii=False).encode("utf-8")

            def __enter__(self) -> "_FakeResp":
                return self

            def __exit__(self, *args: Any) -> None:
                pass

        with mock.patch("backend.ocr_service.urllib.request.urlopen", return_value=_FakeResp()):
            gem_res = extract_transactions_from_image(
                b"\x89PNG\r\n\x1a\nfake",
                filename="test.png",
                mime_type="image/png",
                gemini_api_key="AIzaSy-mock-key",
            )
        self.assertTrue(gem_res["ok"])
        self.assertEqual(gem_res["engine"], "gemini_vision")
        self.assertEqual(len(gem_res["items"]), 3)
        for item in gem_res["items"]:
            self.assertTrue(item["parsed"])
            self.assertTrue(item["dedup_hash"])
        self.assertEqual(gem_res["items"][1]["tax_special_type"], "transit")
        self.assertEqual(gem_res["items"][2]["amount"], -20000)

        # 3) POST /api/sms/parse-multi handles CSV/pipe delimited text AND preserves existing DB rows
        st, _, existing = self.request_json(
            "POST",
            "/api/transactions",
            json_body={
                "merchant": "기존보존가맹점",
                "amount": 9900,
                "card_company": "현대카드",
                "tx_datetime": "2026-12-30T12:00:00",
            },
        )
        self.assertEqual(st, 201)

        delimited_text = "2026-12-31, 스타벅스, 6500, 신한카드\n12/31 | 쿠팡 | 45,900원"
        st, _, multi = self.request_json(
            "POST",
            "/api/sms/parse-multi",
            json_body={"text": delimited_text, "auto_save": True},
        )
        self.assertEqual(st, 200)
        self.assertTrue(multi["ok"])
        self.assertEqual(multi["detected_count"], 2)
        self.assertEqual(multi["created_count"], 2)
        self.assertEqual(sorted(it["transaction"]["amount"] for it in multi["items"]), [6500, 45900])

        _, _, all_txs = self.request_json("GET", "/api/transactions")
        self.assertEqual(all_txs["total"], 3)
        self.assertIn("기존보존가맹점", {t["merchant"] for t in all_txs["items"]})

        # 4) Zero data loss: re-initializing Database on an existing DB with 0 rows MUST NOT re-seed demo data
        with tempfile.TemporaryDirectory() as td:
            zpath = Path(td) / "zero_loss.db"
            db1 = Database(db_path=zpath, auto_seed=True)
            self.assertGreater(db1.get_meta_stats()["total_count"], 100)
            db1.clear_demo_data(clear_all=True)
            self.assertEqual(db1.get_meta_stats()["total_count"], 0)
            db1.close()

            # Simulate container restart / redeploy with auto_seed=True
            db2 = Database(db_path=zpath, auto_seed=True)
            self.assertEqual(db2.get_meta_stats()["total_count"], 0)
            self.assertFalse(db2.get_meta_stats()["demo_mode"])
            db2.close()

    def test_incheon_eum_parse_multi_gemini_memo_and_meta(self) -> None:
        # 1) GET /api/meta includes "인천e음" in card_companies
        st, _, meta = self.request_json("GET", "/api/meta")
        self.assertEqual(st, 200)
        self.assertIn("인천e음", meta["card_companies"])

        # 2) POST /api/sms/parse-multi on realistic 인천e음 이용내역 Live Text dump
        incheon_live_text = """인천e음 이용내역
2026.12.28
송도정육점
14:22 · 결제완료
-25,000원
캐시백 사용 2,500원

계좌 자동충전
10:00 · 충전완료
+200,000원

파리바게뜨 송도점
09:15 · 결제완료
-12,000원
캐시백 적립 1,200원

송도센트럴약국
18:05 · 결제취소
4,600원"""

        st, _, res = self.request_json(
            "POST",
            "/api/sms/parse-multi",
            json_body={"text": incheon_live_text, "auto_save": True},
        )
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        self.assertEqual(res["detected_count"], 3, f"Expected 3 items (skipping top-up), got: {res}")
        self.assertEqual(res["created_count"], 3)

        txs_by_merch = {it["transaction"]["merchant"]: it["transaction"] for it in res["items"]}
        self.assertIn("송도정육점", txs_by_merch)
        self.assertIn("파리바게뜨 송도점", txs_by_merch)
        self.assertIn("송도센트럴약국", txs_by_merch)
        self.assertNotIn("계좌 자동충전", txs_by_merch)

        # 송도정육점: 25,000 - 2,500 = 22,500원 debit + cashback memo persisted in DB!
        butcher = txs_by_merch["송도정육점"]
        self.assertEqual(butcher["card_company"], "인천e음")
        self.assertEqual(butcher["payment_method"], "debit")
        self.assertEqual(butcher["tx_type"], "approval")
        self.assertEqual(butcher["amount"], 22500)
        self.assertIn("2,500", butcher["memo"])

        # 파리바게뜨 송도점: earned cashback ignored -> 12,000원 debit
        bakery = txs_by_merch["파리바게뜨 송도점"]
        self.assertEqual(bakery["card_company"], "인천e음")
        self.assertEqual(bakery["payment_method"], "debit")
        self.assertEqual(bakery["amount"], 12000)

        # 송도센트럴약국: cancel -> -4,600원 debit
        pharm = txs_by_merch["송도센트럴약국"]
        self.assertEqual(pharm["card_company"], "인천e음")
        self.assertEqual(pharm["payment_method"], "debit")
        self.assertEqual(pharm["tx_type"], "cancel")
        self.assertEqual(pharm["amount"], -4600)

        # 3) Mocked Gemini Vision JSON with 인천e음 + memo persisted via POST /api/sms/ocr!
        self.request_json("PATCH", "/api/settings", json_body={"gemini_api_key": "AIzaSy-incheon-test"})
        fake_gem_resp = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "raw_text": "인천e음 송도카페 15,000원 (충전금 13,500원, 캐시백 1,500원)",
                                        "transactions": [
                                            {
                                                "card_company": "인천e음",
                                                "payment_method": "debit",
                                                "merchant": "송도카페",
                                                "amount": 13500,
                                                "tx_type": "approval",
                                                "installment_months": 0,
                                                "tx_datetime": "2026-12-29T15:30:00",
                                                "category": "식비",
                                                "memo": "인천e음 · 캐시백 1,500원 차감 (총 15,000원)",
                                            }
                                        ],
                                    },
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }

        class _FakeResp:
            def read(self) -> bytes:
                return json.dumps(fake_gem_resp, ensure_ascii=False).encode("utf-8")

            def __enter__(self) -> "_FakeResp":
                return self

            def __exit__(self, *args: Any) -> None:
                pass

        b64 = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nfakeimg").decode("ascii")
        with mock.patch("backend.ocr_service.urllib.request.urlopen", return_value=_FakeResp()):
            st, _, ocr_res = self.request_json(
                "POST",
                "/api/sms/ocr",
                json_body={"auto_save": True, "data_base64": b64, "filename": "eum.png"},
            )
        self.assertEqual(st, 200)
        self.assertTrue(ocr_res["ok"])
        self.assertEqual(ocr_res["engine"], "gemini_vision")
        self.assertEqual(ocr_res["created_count"], 1)
        cafe_tx = ocr_res["items"][0]["transaction"]
        self.assertEqual(cafe_tx["card_company"], "인천e음")
        self.assertEqual(cafe_tx["payment_method"], "debit")
        self.assertEqual(cafe_tx["amount"], 13500)
        self.assertEqual(cafe_tx["memo"], "인천e음 · 캐시백 1,500원 차감 (총 15,000원)")

    def test_source_hint_incheon_eeum_and_gemini_warning_sanitization(self) -> None:
        secret_key = "AIzaSy-SUPER-SECRET-DO-NOT-LEAK-999"
        self.request_json("PATCH", "/api/settings", json_body={"gemini_api_key": secret_key})

        # 1) source_hint="incheon_eeum" forces card_company="인천e음" & payment_method="debit"
        #    even when Gemini JSON omits "인천e음", and sends thinkingBudget=0 for gemini-2.5-*!
        captured_req_bodies: list[dict[str, Any]] = []
        omitted_issuer_payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "raw_text": "송도베이커리 8,000원",
                                        "transactions": [
                                            {
                                                "card_company": "기타카드",
                                                "payment_method": "credit",
                                                "merchant": "송도베이커리",
                                                "amount": 8000,
                                                "tx_type": "approval",
                                                "installment_months": 0,
                                                "tx_datetime": "2026-12-30T11:00:00",
                                                "category": "식비",
                                            }
                                        ],
                                    },
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }

        class _FakeResp:
            def read(self) -> bytes:
                return json.dumps(omitted_issuer_payload, ensure_ascii=False).encode("utf-8")

            def __enter__(self) -> "_FakeResp":
                return self

            def __exit__(self, *args: Any) -> None:
                pass

        def fake_urlopen_ok(req: urllib.request.Request, timeout: float = 20.0) -> _FakeResp:
            captured_req_bodies.append(json.loads((req.data or b"{}").decode("utf-8")))
            return _FakeResp()

        b64 = "data:image/png;base64," + base64.b64encode(self.png_bytes or b"\x89PNG\r\n\x1a\nfake").decode("ascii")
        with mock.patch("backend.ocr_service.urllib.request.urlopen", side_effect=fake_urlopen_ok):
            st, _, res = self.request_json(
                "POST",
                "/api/sms/ocr",
                json_body={
                    "auto_save": False,
                    "source_hint": "incheon_eeum",
                    "data_base64": b64,
                    "filename": "hint.png",
                },
            )
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])
        self.assertEqual(res["detected_count"], 1)
        parsed0 = res["items"][0]["parsed"]
        self.assertEqual(parsed0["card_company"], "인천e음")
        self.assertEqual(parsed0["payment_method"], "debit")
        self.assertTrue(captured_req_bodies)
        self.assertEqual(
            captured_req_bodies[0].get("generationConfig", {}).get("thinkingConfig", {}).get("thinkingBudget"),
            0,
        )

        # 2) Gemini HTTP 403 error surfaces cleanly as `warning` WITHOUT leaking secret API key!
        import io as _io

        def fake_urlopen_403(req: urllib.request.Request, timeout: float = 20.0) -> Any:
            err_json = json.dumps(
                {"error": {"code": 403, "message": f"API key not valid for {secret_key}"}}
            ).encode("utf-8")
            raise urllib.error.HTTPError(
                url=req.full_url,
                code=403,
                msg="Forbidden",
                hdrs={},  # type: ignore[arg-type]
                fp=_io.BytesIO(err_json),
            )

        with mock.patch("backend.ocr_service.urllib.request.urlopen", side_effect=fake_urlopen_403):
            with mock.patch(
                "backend.ocr_service._extract_via_macos_vision",
                return_value="송도정육점\n14:22 · 결제완료\n-15,000원",
            ):
                st2, _, res2 = self.request_json(
                    "POST",
                    "/api/sms/ocr",
                    json_body={
                        "auto_save": False,
                        "source_hint": "incheon_eeum",
                        "data_base64": b64,
                        "filename": "fallback.png",
                    },
                )
        self.assertEqual(st2, 200)
        self.assertTrue(res2["ok"])
        self.assertTrue(res2.get("warning"), f"Expected sanitized Gemini warning, got: {res2}")
        self.assertNotIn(secret_key, str(res2.get("warning")))
        self.assertIn("403", str(res2.get("warning")))
        # Fallback text also forced 인천e음 + debit via source_hint!
        self.assertGreaterEqual(res2["detected_count"], 1)
        self.assertEqual(res2["items"][0]["parsed"]["card_company"], "인천e음")
        self.assertEqual(res2["items"][0]["parsed"]["payment_method"], "debit")

    def test_incheon_eeum_usage_cash_preview_and_autosave_guard(self) -> None:
        # Start from clean DB
        _, _, before = self.request_json("GET", "/api/transactions")
        self.assertEqual(before["total"], 0)

        # 1) POST /api/sms/parse-multi preview (auto_save=False, include_eeum_cash=True)
        mixed_eeum_text = """인천e음 이용내역
2026.12.28
송도정육점
14:22 · 결제완료
-25,000원
캐시백 사용 2,500원

계좌 자동충전
10:00 · 충전완료
+200,000원

캐시백 지급
09:30 · 캐시백 지급
+5,000원

파리바게뜨 송도점
09:15 · 결제완료
-12,000원"""

        st, _, pm = self.request_json(
            "POST",
            "/api/sms/parse-multi",
            json_body={
                "text": mixed_eeum_text,
                "source_hint": "incheon_eeum",
                "auto_save": False,
                "include_eeum_cash": True,
            },
        )
        self.assertEqual(st, 200)
        self.assertTrue(pm["ok"])
        self.assertEqual(pm["usage_count"], 2, f"Expected 2 usage items, got: {pm}")
        self.assertEqual(pm["cash_count"], 2, f"Expected 2 cash items, got: {pm}")
        self.assertEqual(pm["created_count"], 0)

        usage_items = [it for it in pm["items"] if it.get("eeum_kind") == "usage"]
        cash_items = [it for it in pm["items"] if it.get("eeum_kind") == "cash"]
        self.assertEqual(len(usage_items), 2)
        self.assertEqual(len(cash_items), 2)
        self.assertEqual({it["parsed"]["merchant"] for it in usage_items}, {"송도정육점", "파리바게뜨 송도점"})
        self.assertTrue(all(it["parsed"]["card_company"] == "인천e음" and it["parsed"]["payment_method"] == "debit" for it in pm["items"]))
        self.assertTrue(any("충전" in it["parsed"]["merchant"] for it in cash_items))
        self.assertTrue(any("캐시백" in it["parsed"]["merchant"] for it in cash_items))

        # Preview MUST NOT write anything to DB!
        _, _, after_pm = self.request_json("GET", "/api/transactions")
        self.assertEqual(after_pm["total"], 0)

        # 2) POST /api/sms/ocr preview (auto_save=False, include_eeum_cash=True) with mocked Gemini JSON
        self.request_json("PATCH", "/api/settings", json_body={"gemini_api_key": "AIzaSy-eeum-kind-test"})
        gem_payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "raw_text": "송도정육점 -22,500원 / 계좌 자동충전 +200,000원",
                                        "transactions": [
                                            {
                                                "card_company": "인천e음",
                                                "payment_method": "debit",
                                                "eeum_kind": "usage",
                                                "merchant": "송도정육점",
                                                "amount": 22500,
                                                "tx_type": "approval",
                                                "installment_months": 0,
                                                "tx_datetime": "2026-12-28T14:22:00",
                                                "category": "식비",
                                                "memo": "캐시백 2,500원 사용",
                                            },
                                            {
                                                "card_company": "인천e음",
                                                "payment_method": "debit",
                                                "eeum_kind": "cash",
                                                "merchant": "계좌 자동충전",
                                                "amount": 200000,
                                                "tx_type": "approval",
                                                "installment_months": 0,
                                                "tx_datetime": "2026-12-28T10:00:00",
                                                "category": "기타",
                                                "memo": "인천e음 캐시·충전",
                                            },
                                        ],
                                    },
                                    ensure_ascii=False,
                                )
                            }
                        ]
                    }
                }
            ]
        }

        class _FakeGemResp:
            def read(self) -> bytes:
                return json.dumps(gem_payload, ensure_ascii=False).encode("utf-8")

            def __enter__(self) -> "_FakeGemResp":
                return self

            def __exit__(self, *args: Any) -> None:
                pass

        b64 = "data:image/png;base64," + base64.b64encode(self.png_bytes or b"\x89PNG\r\n\x1a\nfake").decode("ascii")
        with mock.patch("backend.ocr_service.urllib.request.urlopen", return_value=_FakeGemResp()):
            st2, _, ocr_prev = self.request_json(
                "POST",
                "/api/sms/ocr",
                json_body={
                    "source_hint": "incheon_eeum",
                    "auto_save": False,
                    "include_eeum_cash": True,
                    "data_base64": b64,
                    "filename": "eeum_mixed.png",
                },
            )
        self.assertEqual(st2, 200)
        self.assertTrue(ocr_prev["ok"])
        self.assertEqual(ocr_prev["usage_count"], 1)
        self.assertEqual(ocr_prev["cash_count"], 1)
        self.assertEqual(ocr_prev["created_count"], 0)
        self.assertEqual({it["eeum_kind"] for it in ocr_prev["items"]}, {"usage", "cash"})

        # Preview OCR MUST NOT write to DB!
        _, _, after_ocr_prev = self.request_json("GET", "/api/transactions")
        self.assertEqual(after_ocr_prev["total"], 0)

        # 3) Safety guard: POST /api/sms/ocr with auto_save=True MUST NEVER auto-insert eeum_kind="cash"!
        with mock.patch("backend.ocr_service.urllib.request.urlopen", return_value=_FakeGemResp()):
            st3, _, ocr_auto = self.request_json(
                "POST",
                "/api/sms/ocr",
                json_body={
                    "source_hint": "incheon_eeum",
                    "auto_save": True,
                    "include_eeum_cash": True,
                    "data_base64": b64,
                    "filename": "eeum_mixed_auto.png",
                },
            )
        self.assertEqual(st3, 200)
        self.assertTrue(ocr_auto["ok"])
        self.assertEqual(ocr_auto["created_count"], 1)
        cash_auto = [it for it in ocr_auto["items"] if it.get("eeum_kind") == "cash"]
        self.assertEqual(len(cash_auto), 1)
        self.assertEqual(cash_auto[0]["status"], "skipped_cash")

        _, _, db_after_auto = self.request_json("GET", "/api/transactions")
        self.assertEqual(db_after_auto["total"], 1)
        self.assertEqual(db_after_auto["items"][0]["merchant"], "송도정육점")
        self.assertNotIn("계좌 자동충전", {t["merchant"] for t in db_after_auto["items"]})


if __name__ == "__main__":
    unittest.main()
