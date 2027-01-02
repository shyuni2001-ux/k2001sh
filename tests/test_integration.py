"""End-to-end integration tests for the iPhone Card Ledger PWA server.

Starts a live LedgerHTTPServer on an ephemeral port backed by a temporary SQLite
database and verifies static asset serving, REST API contracts, SMS webhook
parsing/dedup/auth, real-time SSE streaming, analytics math (monthly/quarterly/
yearly + cancellations), CRUD operations, and demo data lifecycle.
"""

from __future__ import annotations

import http.client
import json
import os
import queue
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from backend.server import create_server


class LiveServerTestCase(unittest.TestCase):
    """Base test case managing a live server on an ephemeral port with temp DB."""

    auto_seed: bool = True

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_ledger.db"
        self.server = create_server(
            host="127.0.0.1",
            port=0,
            db_path=self.db_path,
            auto_seed=self.auto_seed,
            quiet=True,
        )
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=3.0)
        self._tmpdir.cleanup()

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        req_headers = dict(headers or {})
        body = raw_body
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json; charset=utf-8")

        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body,
            headers=req_headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, {k.lower(): v for k, v in err.headers.items()}, err.read()

    def request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], dict[str, Any]]:
        status, resp_headers, raw = self.request(
            method,
            path,
            json_body=json_body,
            raw_body=raw_body,
            headers=headers,
        )
        data = json.loads(raw.decode("utf-8"))
        return status, resp_headers, data


class TestStaticAssetsAndCoreEndpoints(LiveServerTestCase):
    auto_seed = True

    def test_static_assets_status_and_mime_types(self) -> None:
        expected = [
            ("/", "text/html"),
            ("/styles.css", "text/css"),
            ("/app.js", "application/javascript"),
            ("/charts.js", "application/javascript"),
            ("/manifest.webmanifest", "application/manifest+json"),
            ("/sw.js", "application/javascript"),
            ("/icon.svg", "image/svg+xml"),
        ]
        for path, mime_prefix in expected:
            with self.subTest(path=path):
                status, headers, body = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertTrue(
                    headers.get("content-type", "").startswith(mime_prefix),
                    f"Expected {mime_prefix} for {path}, got {headers.get('content-type')}",
                )
                self.assertGreater(len(body), 0)

        # Verify sw.js has no-cache header
        status, headers, _ = self.request("GET", "/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("no-cache", headers.get("cache-control", "").lower())

        # Verify nonexistent static asset returns 404
        status, _, _ = self.request("GET", "/does-not-exist.xyz")
        self.assertEqual(status, 404)

    def test_health_meta_and_settings(self) -> None:
        status, headers, health = self.request_json("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertIn("version", health)
        self.assertIn("no-cache", headers.get("cache-control", "").lower())

        status, _, meta = self.request_json("GET", "/api/meta")
        self.assertEqual(status, 200)
        for key in (
            "categories",
            "card_companies",
            "available_years",
            "webhook_url_local",
            "webhook_token",
            "require_token",
            "monthly_budget",
            "demo_mode",
            "demo_count",
            "total_count",
            "sample_sms",
        ):
            self.assertIn(key, meta)
        self.assertTrue(meta["demo_mode"])
        self.assertGreater(meta["demo_count"], 500)
        self.assertGreaterEqual(len(meta["sample_sms"]), 12)
        self.assertIn(f":{self.port}/api/sms", meta["webhook_url_local"])
        self.assertIn(2024, meta["available_years"])
        self.assertIn(2025, meta["available_years"])
        self.assertIn(2026, meta["available_years"])

        # Settings GET & PATCH
        status, _, settings = self.request_json("GET", "/api/settings")
        self.assertEqual(status, 200)
        self.assertFalse(settings["require_token"])
        self.assertEqual(settings["monthly_budget"], 2_000_000)

        status, _, updated = self.request_json(
            "PATCH",
            "/api/settings",
            json_body={
                "monthly_budget": 1_750_000,
                "require_token": True,
                "webhook_token": "custom-secret-token-123",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(updated["ok"])
        self.assertEqual(updated["monthly_budget"], 1_750_000)
        self.assertTrue(updated["require_token"])
        self.assertEqual(updated["webhook_token"], "custom-secret-token-123")

        status, _, reloaded = self.request_json("GET", "/api/settings")
        self.assertEqual(status, 200)
        self.assertEqual(reloaded["monthly_budget"], 1_750_000)
        self.assertTrue(reloaded["require_token"])
        self.assertEqual(reloaded["webhook_token"], "custom-secret-token-123")


class TestSMSWebhookAndSSE(LiveServerTestCase):
    auto_seed = False

    def test_sms_webhook_formats_issuers_dedup_invalid_and_auth(self) -> None:
        # 1. JSON payload (Shinhan approval)
        sms_shinhan = (
            "[Web발신]\n"
            "신한카드승인 홍*동(1234) 12/28 09:15\n"
            "6,500원 일시불\n"
            "스타벅스코리아\n"
            "누적 342,500원"
        )
        status, _, res = self.request_json(
            "POST",
            "/api/sms",
            json_body={
                "text": sms_shinhan,
                "sender": "1544-7200",
                "received_at": "2026-12-28T09:15:30",
            },
        )
        self.assertEqual(status, 201)
        self.assertTrue(res["ok"])
        self.assertFalse(res["duplicate"])
        tx1 = res["transaction"]
        self.assertEqual(tx1["card_company"], "신한카드")
        self.assertEqual(tx1["card_last4"], "1234")
        self.assertEqual(tx1["amount"], 6500)
        self.assertEqual(tx1["raw_amount"], 6500)
        self.assertEqual(tx1["tx_type"], "approval")
        self.assertEqual(tx1["category"], "식비")
        self.assertEqual(tx1["accumulated_amount"], 342500)
        self.assertFalse(tx1["is_demo"])

        # Duplicate dedup check -> 200 duplicate=True, same transaction ID
        status, _, dup = self.request_json(
            "POST",
            "/api/sms",
            json_body={
                "text": sms_shinhan,
                "sender": "1544-7200",
                "received_at": "2026-12-28T09:15:45",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(dup["ok"])
        self.assertTrue(dup["duplicate"])
        self.assertEqual(dup["transaction"]["id"], tx1["id"])

        # 2. Raw text/plain payload (Samsung 3-month installment)
        sms_samsung = (
            "[Web발신]\n"
            "삼성카드승인 홍*동\n"
            "5*6*\n"
            "12/28 19:20\n"
            "쿠팡(주)\n"
            "135,900원 3개월\n"
            "누적1,234,567원"
        )
        status, _, res2 = self.request_json(
            "POST",
            "/api/sms?received_at=2026-12-28T19:20:00",
            raw_body=sms_samsung.encode("utf-8"),
            headers={"Content-Type": "text/plain; charset=utf-8"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(res2["transaction"]["card_company"], "삼성카드")
        self.assertEqual(res2["transaction"]["amount"], 135900)
        self.assertEqual(res2["transaction"]["installment_months"], 3)
        self.assertEqual(res2["transaction"]["category"], "쇼핑/생활")

        # 3. Form-urlencoded payload (KB cancellation)
        sms_kb_cancel = (
            "[Web발신]\n"
            "KB국민카드승인취소\n"
            "홍*동님\n"
            "12/27 14:25\n"
            "11,200원\n"
            "일시불\n"
            "투썸플레이스 강남점"
        )
        form_bytes = urllib.parse.urlencode(
            {
                "text": sms_kb_cancel,
                "sender": "1588-1688",
                "received_at": "2026-12-27T14:25:10",
            }
        ).encode("utf-8")
        status, _, res3 = self.request_json(
            "POST",
            "/api/sms",
            raw_body=form_bytes,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(res3["transaction"]["card_company"], "KB국민카드")
        self.assertEqual(res3["transaction"]["tx_type"], "cancel")
        self.assertEqual(res3["transaction"]["amount"], -11200)
        self.assertEqual(res3["transaction"]["raw_amount"], 11200)

        # 4. Preview endpoint does NOT persist
        status, _, preview = self.request_json(
            "POST",
            "/api/sms/preview",
            json_body={
                "text": "[Web발신]\n현대카드승인 25,000원 일시불 12/29 12:00 배달의민족",
                "received_at": "2026-12-29T12:00:00",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(preview["ok"])
        self.assertEqual(preview["parsed"]["card_company"], "현대카드")
        self.assertEqual(preview["parsed"]["amount"], 25000)

        # Ensure only the 3 posted transactions are stored
        status, _, listed = self.request_json("GET", "/api/transactions")
        self.assertEqual(status, 200)
        self.assertEqual(listed["total"], 3)

        # 5. Invalid non-card spam SMS -> 422
        status, _, invalid = self.request_json(
            "POST",
            "/api/sms",
            json_body={"text": "[Web발신] 인증번호 [482910] 타인 노출 금지"},
        )
        self.assertEqual(status, 422)
        self.assertFalse(invalid["ok"])
        self.assertFalse(invalid["parsed"]["parsed"])

        # 6. Token auth enforcement
        status, _, _ = self.request_json(
            "PATCH",
            "/api/settings",
            json_body={"require_token": True, "webhook_token": "tok-abc-999"},
        )
        self.assertEqual(status, 200)

        sms_woori = "[Web발신]\n우리카드승인 18,500원 일시불 12/29 13:10 교촌치킨"
        # Missing token -> 401
        status, _, unauth = self.request_json("POST", "/api/sms", json_body={"text": sms_woori})
        self.assertEqual(status, 401)
        self.assertFalse(unauth["ok"])

        # Wrong token -> 401
        status, _, _ = self.request_json(
            "POST",
            "/api/sms",
            json_body={"text": sms_woori},
            headers={"X-API-Key": "wrong-token"},
        )
        self.assertEqual(status, 401)

        # Valid X-API-Key header -> 201
        status, _, authed1 = self.request_json(
            "POST",
            "/api/sms",
            json_body={"text": sms_woori, "received_at": "2026-12-29T13:10:00"},
            headers={"X-API-Key": "tok-abc-999"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(authed1["transaction"]["card_company"], "우리카드")

        # Valid ?token= query param -> 201
        sms_hana = "[Web발신]\n하나카드승인 9,800원 일시불 12/29 15:40 GS25"
        status, _, authed2 = self.request_json(
            "POST",
            "/api/sms?token=tok-abc-999",
            json_body={"text": sms_hana, "received_at": "2026-12-29T15:40:00"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(authed2["transaction"]["card_company"], "하나카드")

    def test_sse_receives_transaction_created_immediately(self) -> None:
        connected_evt = threading.Event()
        received_events: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue()
        stop_flag = threading.Event()

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5.0)
        conn.request("GET", "/api/events")
        resp = conn.getresponse()
        self.assertEqual(resp.status, 200)
        self.assertIn("text/event-stream", resp.getheader("Content-Type", ""))

        def reader() -> None:
            current_event = ""
            try:
                while not stop_flag.is_set():
                    line_bytes = resp.readline()
                    if not line_bytes:
                        break
                    line = line_bytes.decode("utf-8", errors="replace").strip()
                    if line == ": connected":
                        connected_evt.set()
                    elif line.startswith("event:"):
                        current_event = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        raw_data = line.split(":", 1)[1].strip()
                        received_events.put((current_event, json.loads(raw_data)))
                        current_event = ""
            except OSError:
                pass

        t = threading.Thread(target=reader, daemon=True)
        t.start()

        try:
            self.assertTrue(connected_evt.wait(timeout=3.0), "SSE did not send : connected")
            self.assertGreaterEqual(self.server.broker.client_count, 1)

            # Trigger SMS webhook and assert SSE delivers transaction_created immediately
            t0 = time.monotonic()
            status, _, created = self.request_json(
                "POST",
                "/api/sms",
                json_body={
                    "text": "[Web발신]\n카카오뱅크 체크승인 14,500원 12/30 11:20 올리브영",
                    "received_at": "2026-12-30T11:20:00",
                },
            )
            self.assertEqual(status, 201)

            ev_type, ev_data = received_events.get(timeout=2.0)
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 2.0)
            self.assertEqual(ev_type, "transaction_created")
            self.assertEqual(ev_data["transaction"]["id"], created["transaction"]["id"])
            self.assertEqual(ev_data["transaction"]["merchant"], "올리브영")
            self.assertEqual(ev_data["transaction"]["amount"], 14500)
        finally:
            stop_flag.set()
            conn.close()
            t.join(timeout=2.0)


class TestAnalyticsSummaryMath(LiveServerTestCase):
    auto_seed = False

    def _add_tx(
        self,
        *,
        tx_datetime: str,
        amount: int,
        merchant: str,
        card_company: str = "신한카드",
        category: str = "식비",
        tx_type: str = "approval",
    ) -> dict[str, Any]:
        status, _, res = self.request_json(
            "POST",
            "/api/transactions",
            json_body={
                "tx_datetime": tx_datetime,
                "amount": amount,
                "merchant": merchant,
                "card_company": card_company,
                "category": category,
                "tx_type": tx_type,
            },
        )
        self.assertEqual(status, 201)
        return res["transaction"]

    def test_monthly_quarterly_yearly_analytics_and_cancellations(self) -> None:
        # Set budget to 500,000 for deterministic budget_pct math
        status, _, _ = self.request_json(
            "PATCH",
            "/api/settings",
            json_body={"monthly_budget": 500_000},
        )
        self.assertEqual(status, 200)

        # 2024 data (for 3-year yearly_totals)
        self._add_tx(tx_datetime="2024-06-15T12:00:00", amount=400_000, merchant="이마트", category="식비")

        # 2025 data:
        # - 2025-10 (Q4): 150,000
        # - 2025-12 (Q4, YoY baseline for 2026-12): 200,000
        # - 2025 Q4 total = 350,000; 2025 yearly total = 350,000
        self._add_tx(tx_datetime="2025-10-10T10:00:00", amount=150_000, merchant="쿠팡", category="쇼핑/생활")
        self._add_tx(tx_datetime="2025-12-05T10:00:00", amount=200_000, merchant="대한항공", category="여가/여행")

        # 2026 Q3 (prev quarter baseline for 2026 Q4): 300,000
        self._add_tx(tx_datetime="2026-08-20T18:00:00", amount=300_000, merchant="신라스테이", category="여가/여행")

        # 2026-10 (Q4): 100,000
        self._add_tx(tx_datetime="2026-10-03T12:00:00", amount=100_000, merchant="이마트", card_company="현대카드", category="식비")

        # 2026-11 (prev month baseline for 2026-12, also Q4):
        # Day 2: 80,000, Day 10: 120,000 -> Nov total = 200,000
        self._add_tx(tx_datetime="2026-11-02T09:00:00", amount=80_000, merchant="쿠팡", card_company="삼성카드", category="쇼핑/생활")
        self._add_tx(tx_datetime="2026-11-10T14:00:00", amount=120_000, merchant="배달의민족", card_company="신한카드", category="식비")

        # 2026-12 (selected month, Q4):
        # Day 1: approval 100,000 (신한카드, 식비, 배달의민족)
        # Day 2: approval 200,000 (삼성카드, 쇼핑/생활, 쿠팡)
        # Day 2: cancel -50,000 (삼성카드, 쇼핑/생활, 쿠팡)  <-- reduces total!
        # Dec net total = 250,000; approval count = 2; cancel_count = 1; cancel_total = 50,000
        self._add_tx(tx_datetime="2026-12-01T12:00:00", amount=100_000, merchant="배달의민족", card_company="신한카드", category="식비")
        self._add_tx(tx_datetime="2026-12-02T15:00:00", amount=200_000, merchant="쿠팡", card_company="삼성카드", category="쇼핑/생활")
        self._add_tx(tx_datetime="2026-12-02T16:00:00", amount=50_000, merchant="쿠팡", card_company="삼성카드", category="쇼핑/생활", tx_type="cancel")

        status, _, summary = self.request_json("GET", "/api/analytics/summary?year=2026&month=12&quarter=4")
        self.assertEqual(status, 200)
        self.assertEqual(summary["period"], {"year": 2026, "month": 12, "quarter": 4})

        # --- Monthly checks ---
        m = summary["monthly"]
        self.assertEqual(m["total"], 250_000)
        self.assertEqual(m["count"], 2)
        self.assertEqual(m["cancel_count"], 1)
        self.assertEqual(m["cancel_total"], 50_000)
        # MoM: 250k vs 200k => +50k (+25.0%)
        self.assertEqual(m["prev_month_total"], 200_000)
        self.assertEqual(m["prev_month_diff"], 50_000)
        self.assertEqual(m["prev_month_pct"], 25.0)
        # YoY: 250k vs 200k => +50k (+25.0%)
        self.assertEqual(m["prev_year_same_month_total"], 200_000)
        self.assertEqual(m["prev_year_same_month_diff"], 50_000)
        self.assertEqual(m["prev_year_same_month_pct"], 25.0)
        # Budget: 250k / 500k => 50.0%
        self.assertEqual(m["budget"], 500_000)
        self.assertEqual(m["budget_pct"], 50.0)
        # Daily series: 31 days in Dec
        self.assertEqual(len(m["daily_series"]), 31)
        self.assertEqual(m["daily_series"][0], {"day": 1, "current": 100_000, "current_cum": 100_000, "prev": 0, "prev_cum": 0})
        self.assertEqual(m["daily_series"][1], {"day": 2, "current": 150_000, "current_cum": 250_000, "prev": 80_000, "prev_cum": 80_000})
        self.assertEqual(m["daily_series"][-1]["current_cum"], 250_000)
        self.assertEqual(m["daily_series"][-1]["prev_cum"], 200_000)
        # Recent 6 months: 2026-07..2026-12
        self.assertEqual(len(m["recent_6_months"]), 6)
        self.assertEqual([x["month"] for x in m["recent_6_months"]], [7, 8, 9, 10, 11, 12])
        self.assertEqual(m["recent_6_months"][-1]["total"], 250_000)
        self.assertEqual(m["recent_6_months"][-2]["total"], 200_000)
        # Breakdowns reflect cancellation reduction (삼성카드: 200k - 50k = 150k = 60%, 신한카드: 100k = 40%)
        card_map = {c["card_company"]: c for c in m["by_card"]}
        self.assertEqual(card_map["삼성카드"]["total"], 150_000)
        self.assertEqual(card_map["삼성카드"]["pct"], 60.0)
        self.assertEqual(card_map["신한카드"]["total"], 100_000)
        self.assertEqual(card_map["신한카드"]["pct"], 40.0)

        # --- Quarterly checks ---
        # 2026 Q4 = Oct(100k) + Nov(200k) + Dec(250k) = 550k
        # 2026 Q3 = 300k => QoQ diff = +250k, pct = +83.3%
        # 2025 Q4 = 350k => YoY diff = +200k, pct = +57.1%
        q = summary["quarterly"]
        self.assertEqual(q["quarter"], 4)
        self.assertEqual(q["total"], 550_000)
        self.assertEqual(q["count"], 5)
        self.assertEqual(q["prev_quarter_total"], 300_000)
        self.assertEqual(q["prev_quarter_diff"], 250_000)
        self.assertEqual(q["prev_quarter_pct"], 83.3)
        self.assertEqual(q["prev_year_same_quarter_total"], 350_000)
        self.assertEqual(q["prev_year_same_quarter_diff"], 200_000)
        self.assertEqual(q["prev_year_same_quarter_pct"], 57.1)
        self.assertEqual(len(q["quarters_comparison"]), 4)
        self.assertEqual(q["quarters_comparison"][3]["current_year"], 550_000)
        self.assertEqual(q["quarters_comparison"][3]["prev_year"], 350_000)
        self.assertEqual(len(q["months_in_quarter"]), 3)
        self.assertEqual([x["month"] for x in q["months_in_quarter"]], [10, 11, 12])
        self.assertEqual([x["total"] for x in q["months_in_quarter"]], [100_000, 200_000, 250_000])
        self.assertEqual([x["prev_year_total"] for x in q["months_in_quarter"]], [150_000, 0, 200_000])

        # --- Yearly checks ---
        # 2026 total = Q3(300k) + Q4(550k) = 850k; 2025 total = 350k => YoY diff = +500k (+142.9%)
        y = summary["yearly"]
        self.assertEqual(y["year"], 2026)
        self.assertEqual(y["total"], 850_000)
        self.assertEqual(y["prev_year_total"], 350_000)
        self.assertEqual(y["prev_year_diff"], 500_000)
        self.assertEqual(y["prev_year_pct"], 142.9)
        self.assertEqual(len(y["monthly_comparison"]), 12)
        self.assertEqual(y["monthly_comparison"][11]["current_year"], 250_000)
        self.assertEqual(y["monthly_comparison"][11]["prev_year"], 200_000)
        self.assertEqual(
            [(row["year"], row["total"]) for row in y["yearly_totals"]],
            [(2024, 400_000), (2025, 350_000), (2026, 850_000)],
        )

        # Zero-division safety check: 2024-01 has 0 current and 0 baseline -> 0.0, 2024-06 has 400k vs 0 -> None
        status, _, zero_summary = self.request_json("GET", "/api/analytics/summary?year=2024&month=6&quarter=2")
        self.assertEqual(status, 200)
        self.assertIsNone(zero_summary["monthly"]["prev_month_pct"])
        self.assertIsNone(zero_summary["monthly"]["prev_year_same_month_pct"])

    def test_analytics_eeum_summary_monthly_quarterly_yearly(self) -> None:
        # 2026-01 (Q1): 인천e음 50,000 + 신한카드 50,000
        self._add_tx(tx_datetime="2026-01-15T12:00:00", amount=50_000, merchant="송도마트", card_company="인천e음", category="쇼핑/생활")
        self._add_tx(tx_datetime="2026-01-16T12:00:00", amount=50_000, merchant="스타벅스", card_company="신한카드", category="식비")
        # 2026-04 (Q2): 인천e음 30,000 + 20,000 - 10,000(cancel) = 40,000 (2 approvals); 삼성카드 160,000 -> total 200,000 (20.0%)
        self._add_tx(tx_datetime="2026-04-05T12:00:00", amount=30_000, merchant="송도정육점", card_company="인천e음", category="식비")
        self._add_tx(tx_datetime="2026-04-10T18:00:00", amount=20_000, merchant="파리바게뜨", card_company="인천e음", category="식비")
        self._add_tx(tx_datetime="2026-04-11T09:00:00", amount=10_000, merchant="파리바게뜨", card_company="인천e음", category="식비", tx_type="cancel")
        self._add_tx(tx_datetime="2026-04-12T15:00:00", amount=160_000, merchant="쿠팡", card_company="삼성카드", category="쇼핑/생활")
        # 2026-05 (Q2): 인천e음 60,000 -> Q2 total = 260,000, eeum = 100,000 (38.5%), other = 160,000
        self._add_tx(tx_datetime="2026-05-03T11:00:00", amount=60_000, merchant="송도약국", card_company="인천e음", category="의료/건강")

        st, _, summary = self.request_json("GET", "/api/analytics/summary?year=2026&month=4&quarter=2")
        self.assertEqual(st, 200)

        # Monthly (2026-04): total=200k, eeum=40k, count=2, pct=20.0, other=160k
        m_es = summary["monthly"]["eeum_summary"]
        self.assertEqual(summary["monthly"]["total"], 200_000)
        self.assertEqual(m_es, {"total": 40_000, "count": 2, "pct": 20.0, "other_cards_total": 160_000})

        # Quarterly (2026 Q2): total=260k, eeum=100k, count=3, pct=38.5, other=160k
        q_es = summary["quarterly"]["eeum_summary"]
        self.assertEqual(summary["quarterly"]["total"], 260_000)
        self.assertEqual(q_es, {"total": 100_000, "count": 3, "pct": 38.5, "other_cards_total": 160_000})

        # Yearly (2026): total=360k, eeum=150k, count=4, pct=41.7, other=210k
        y_es = summary["yearly"]["eeum_summary"]
        self.assertEqual(summary["yearly"]["total"], 360_000)
        self.assertEqual(y_es, {"total": 150_000, "count": 4, "pct": 41.7, "other_cards_total": 210_000})

        # Empty period zero-division safety
        st_empty, _, empty_sum = self.request_json("GET", "/api/analytics/summary?year=2025&month=1&quarter=1")
        self.assertEqual(st_empty, 200)
        for scope in ("monthly", "quarterly", "yearly"):
            self.assertEqual(
                empty_sum[scope]["eeum_summary"],
                {"total": 0, "count": 0, "pct": 0.0, "other_cards_total": 0},
            )

        # Card-filtered summary (?card=인천e음) for dedicated 인천e음 한눈에 dashboard
        from urllib.parse import quote
        st_card, _, eeum_only = self.request_json(
            "GET", f"/api/analytics/summary?year=2026&month=4&quarter=2&card={quote('인천e음')}"
        )
        self.assertEqual(st_card, 200)
        self.assertEqual(eeum_only["monthly"]["total"], 40_000)
        self.assertEqual(eeum_only["monthly"]["count"], 2)
        self.assertEqual(eeum_only["quarterly"]["total"], 100_000)
        self.assertEqual(eeum_only["yearly"]["total"], 150_000)


class TestTransactionsCRUDAndDemoLifecycle(LiveServerTestCase):
    auto_seed = False

    def test_full_crud_and_filters(self) -> None:
        # POST manual transactions
        status, _, c1 = self.request_json(
            "POST",
            "/api/transactions",
            json_body={
                "merchant": "스타벅스 강남점",
                "amount": 6500,
                "card_company": "신한카드",
                "category": "식비",
                "installment_months": 0,
                "tx_datetime": "2026-12-10T08:30:00",
                "memo": "아이스 아메리카노",
            },
        )
        self.assertEqual(status, 201)
        tx1_id = c1["transaction"]["id"]

        status, _, c2 = self.request_json(
            "POST",
            "/api/transactions",
            json_body={
                "merchant": "무신사 스토어",
                "amount": 120000,
                "card_company": "현대카드",
                "category": "쇼핑/생활",
                "installment_months": 3,
                "tx_datetime": "2026-11-05T19:00:00",
                "memo": "겨울 자켓",
            },
        )
        self.assertEqual(status, 201)
        tx2_id = c2["transaction"]["id"]

        # GET with filters (month + date_from/date_to range + text search q)
        status, _, by_month = self.request_json("GET", "/api/transactions?year=2026&month=12")
        self.assertEqual(status, 200)
        self.assertEqual(by_month["total"], 1)
        self.assertEqual(by_month["sum_amount"], 6500)

        from urllib.parse import quote
        status, _, by_range = self.request_json(
            "GET", f"/api/transactions?date_from=2026-11-01&date_to=2026-11-30&q={quote('무신사')}"
        )
        self.assertEqual(status, 200)
        self.assertEqual(by_range["total"], 1)
        self.assertEqual(by_range["sum_amount"], 120000)

        status, _, by_range_empty = self.request_json(
            "GET", f"/api/transactions?date_from=2026-12-01&date_to=2026-12-31&q={quote('무신사')}"
        )
        self.assertEqual(status, 200)
        self.assertEqual(by_range_empty["total"], 0)

        status, _, by_quarter = self.request_json("GET", "/api/transactions?year=2026&quarter=4")
        self.assertEqual(status, 200)
        self.assertEqual(by_quarter["total"], 2)
        self.assertEqual(by_quarter["sum_amount"], 126500)
        # Ordered DESC by tx_datetime
        self.assertEqual(by_quarter["items"][0]["id"], tx1_id)

        status, _, by_card = self.request_json("GET", "/api/transactions?card=" + urllib.parse.quote("현대카드"))
        self.assertEqual(status, 200)
        self.assertEqual(by_card["total"], 1)
        self.assertEqual(by_card["items"][0]["id"], tx2_id)

        status, _, by_cat = self.request_json("GET", "/api/transactions?category=" + urllib.parse.quote("식비"))
        self.assertEqual(status, 200)
        self.assertEqual(by_cat["total"], 1)

        status, _, by_q = self.request_json("GET", "/api/transactions?q=" + urllib.parse.quote("아메리카노"))
        self.assertEqual(status, 200)
        self.assertEqual(by_q["total"], 1)
        self.assertEqual(by_q["items"][0]["id"], tx1_id)

        # PATCH transaction: update amount, merchant, and switch to cancel -> amount must become negative!
        status, _, patched = self.request_json(
            "PATCH",
            f"/api/transactions/{tx1_id}",
            json_body={
                "merchant": "스타벅스 역삼점",
                "amount": 7200,
                "tx_type": "cancel",
                "memo": "주문 취소",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(patched["ok"])
        self.assertEqual(patched["transaction"]["merchant"], "스타벅스 역삼점")
        self.assertEqual(patched["transaction"]["tx_type"], "cancel")
        self.assertEqual(patched["transaction"]["amount"], -7200)
        self.assertEqual(patched["transaction"]["raw_amount"], 7200)

        # DELETE transaction
        status, _, deleted = self.request_json("DELETE", f"/api/transactions/{tx1_id}")
        self.assertEqual(status, 200)
        self.assertTrue(deleted["ok"])
        self.assertEqual(deleted["deleted_id"], tx1_id)

        # Deleting again -> 404
        status, _, _ = self.request_json("DELETE", f"/api/transactions/{tx1_id}")
        self.assertEqual(status, 404)

    def test_demo_load_and_clear(self) -> None:
        # Insert 1 real (non-demo) transaction
        status, _, real = self.request_json(
            "POST",
            "/api/transactions",
            json_body={
                "merchant": "실사용 테스트",
                "amount": 15000,
                "card_company": "신한카드",
                "category": "식비",
                "tx_datetime": "2026-12-29T12:00:00",
            },
        )
        self.assertEqual(status, 201)

        # Load demo data
        status, _, loaded = self.request_json("POST", "/api/demo/load")
        self.assertEqual(status, 200)
        self.assertTrue(loaded["ok"])
        self.assertGreater(loaded["inserted"], 500)

        status, _, meta1 = self.request_json("GET", "/api/meta")
        self.assertTrue(meta1["demo_mode"])
        self.assertEqual(meta1["total_count"], meta1["demo_count"] + 1)

        # Clear demo data only -> real transaction preserved
        status, _, cleared = self.request_json("POST", "/api/demo/clear")
        self.assertEqual(status, 200)
        self.assertTrue(cleared["ok"])
        self.assertGreater(cleared["deleted"], 500)

        status, _, meta2 = self.request_json("GET", "/api/meta")
        self.assertFalse(meta2["demo_mode"])
        self.assertEqual(meta2["demo_count"], 0)
        self.assertEqual(meta2["total_count"], 1)

        # Clear all (?all=true) -> 0 rows left
        status, _, cleared_all = self.request_json("POST", "/api/demo/clear?all=true")
        self.assertEqual(status, 200)
        self.assertEqual(cleared_all["deleted"], 1)

        status, _, meta3 = self.request_json("GET", "/api/meta")
        self.assertEqual(meta3["total_count"], 0)


if __name__ == "__main__":
    unittest.main()
