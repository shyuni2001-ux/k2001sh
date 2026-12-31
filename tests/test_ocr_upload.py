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


def render_korean_sms_png(text: str, out_path: Path) -> None:
    """Render crisp high-resolution Korean SMS text to a real PNG file using headless CoreGraphics/CoreText."""
    swift_code = r"""
import CoreGraphics
import CoreText
import Foundation
import ImageIO

let text = CommandLine.arguments[1]
let outPath = CommandLine.arguments[2]

let width = 920
let height = 1040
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

// White background
ctx.setFillColor(red: 1.0, green: 1.0, blue: 1.0, alpha: 1.0)
ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))

// Crisp black Korean font via CoreText (100% headless, no AppKit/WindowServer)
let font = CTFontCreateWithName("AppleSDGothicNeo-Medium" as CFString, 32.0, nil)
let black = CGColor(colorSpace: colorSpace, components: [0.0, 0.0, 0.0, 1.0])!
let attrs: [CFString: Any] = [
    kCTFontAttributeName: font,
    kCTForegroundColorAttributeName: black
]

let lines = text.components(separatedBy: "\n")
var y: CGFloat = CGFloat(height) - 72.0
for line in lines {
    if !line.isEmpty {
        let attrStr = CFAttributedStringCreate(nil, line as CFString, attrs as CFDictionary)!
        let ctLine = CTLineCreateWithAttributedString(attrStr)
        ctx.textPosition = CGPoint(x: 52.0, y: y)
        CTLineDraw(ctLine, ctx)
    }
    y -= 50.0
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

        run = subprocess.run(
            [str(bin_path), text, str(out_path)],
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
    """Verify Render Docker image installs Tesseract Korean/English OCR & Pillow."""

    def test_dockerfile_contains_tesseract_and_pillow(self) -> None:
        df_text = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
        for pkg in ("tesseract-ocr", "tesseract-ocr-kor", "tesseract-ocr-eng", "pillow"):
            self.assertIn(pkg, df_text, f"Dockerfile missing {pkg}")


class TestRealPNGMultiTransactionOCRUpload(unittest.TestCase):
    """Live server end-to-end tests uploading a real rendered PNG with 3 Korean card SMS messages."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._img_tmpdir = tempfile.TemporaryDirectory()
        cls.png_path = Path(cls._img_tmpdir.name) / "multi_card_sms.png"
        if sys.platform == "darwin":
            render_korean_sms_png(SAMPLE_OCR_TEXT, cls.png_path)
            cls.png_bytes = cls.png_path.read_bytes()
        else:
            cls.png_bytes = b""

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


if __name__ == "__main__":
    unittest.main()
