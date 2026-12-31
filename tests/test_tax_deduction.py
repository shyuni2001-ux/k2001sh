"""Comprehensive tests for Year-End Tax Deduction engine, policy store, hot-reload, and API/SSE."""

from __future__ import annotations

import http.client
import json
import os
import queue
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from backend.database import Database
from backend.server import create_server
from backend.tax_deduction import compute_tax_summary, estimate_tax_bracket
from backend.tax_policy import TaxPolicyStore


class TestTaxDeductionMath(unittest.TestCase):
    """Exact Korean statutory year-end tax deduction & refund math tests."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.store = TaxPolicyStore(Path(self._tmpdir.name) / "tax_policies.json")
        self.policy_2026 = self.store.get_policy(2026)
        self.policy_2027 = self.store.get_policy(2027)
        self.policy_2025 = self.store.get_policy(2025)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    @staticmethod
    def _tx(
        amount: int,
        payment_method: str = "credit",
        tax_special_type: str = "none",
        year: int = 2026,
    ) -> dict[str, Any]:
        return {
            "amount": amount,
            "payment_method": payment_method,
            "tax_special_type": tax_special_type,
            "tx_datetime": f"{year}-06-15T12:00:00",
        }

    def test_below_threshold_zero_deduction_and_before_threshold_phase(self) -> None:
        # Salary 60,000,000 -> 25% threshold = 15,000,000; spend = 10,000,000
        txs = [
            self._tx(7_000_000, "credit"),
            self._tx(3_000_000, "debit"),
        ]
        res = compute_tax_summary(2026, txs, 60_000_000, 0, 0, self.policy_2026)
        self.assertEqual(res["threshold"]["amount"], 15_000_000)
        self.assertEqual(res["threshold"]["current_spent"], 10_000_000)
        self.assertEqual(res["threshold"]["remaining"], 5_000_000)
        self.assertFalse(res["threshold"]["is_reached"])
        self.assertEqual(res["deduction"]["basic_applied"], 0)
        self.assertEqual(res["deduction"]["extra_applied"], 0)
        self.assertEqual(res["deduction"]["total_applied"], 0)
        self.assertEqual(res["refund"]["estimated_refund"], 0)
        self.assertEqual(res["strategy"]["phase"], "before_threshold")

    def test_credit_first_threshold_ordering_and_2x_debit_advantage(self) -> None:
        # Salary 60,000,000 -> threshold 15,000,000
        # Credit 15,000,000 consumes 100% of threshold!
        # Debit 4,000,000 + Cash Receipt 1,000,000 (extra) = 5,000,000 -> full 30% = 1,500,000
        txs = [
            self._tx(15_000_000, "credit"),
            self._tx(4_000_000, "debit"),
        ]
        res = compute_tax_summary(2026, txs, 60_000_000, 0, 1_000_000, self.policy_2026)
        self.assertTrue(res["threshold"]["is_reached"])
        self.assertEqual(res["deduction"]["credit_excess"], 0)
        self.assertEqual(res["deduction"]["debit_and_cash_excess"], 5_000_000)
        self.assertEqual(res["deduction"]["credit_deduction"], 0)
        self.assertEqual(res["deduction"]["debit_and_cash_deduction"], 1_500_000)
        self.assertEqual(res["deduction"]["basic_applied"], 1_500_000)
        self.assertEqual(res["deduction"]["basic_limit"], 3_000_000)
        self.assertEqual(res["deduction"]["basic_pct"], 50.0)
        self.assertEqual(res["strategy"]["phase"], "use_debit")

        # 60M salary with 0 kids falls in 15% bracket -> 16.5% effective rate
        self.assertAlmostEqual(res["tax_rate"]["effective_rate"], 0.165, places=4)
        self.assertEqual(res["refund"]["estimated_refund"], round(1_500_000 * 0.165))
        self.assertEqual(res["refund"]["max_basic_refund"], round(3_000_000 * 0.165))
        self.assertEqual(res["refund"]["max_total_refund"], round(6_000_000 * 0.165))
        # Incremental +1,000,000: credit = 150k * 0.165 = 24,750; debit = 300k * 0.165 = 49,500 (exact 2x)
        self.assertEqual(res["refund"]["per_1m_credit_refund"], 24_750)
        self.assertEqual(res["refund"]["per_1m_debit_refund"], 49_500)

    def test_salary_tiers_and_children_bonuses_and_culture_cap(self) -> None:
        # 2026 under/equal 70M: base 3M + child1 +500k (3.5M) + child2+ +1M (4.0M); extra 3M
        for kids, expected_basic in [(0, 3_000_000), (1, 3_500_000), (2, 4_000_000), (3, 4_000_000)]:
            res = compute_tax_summary(2026, [], 70_000_000, kids, 0, self.policy_2026)
            self.assertEqual(res["deduction"]["basic_limit"], expected_basic)
            self.assertEqual(res["deduction"]["extra_limit"], 3_000_000)

        # 2026 over 70M: base 2.5M + child1 +250k (2.75M) + child2+ +500k (3.0M); extra 2M
        for kids, expected_basic in [(0, 2_500_000), (1, 2_750_000), (2, 3_000_000)]:
            res = compute_tax_summary(2026, [], 85_000_000, kids, 0, self.policy_2026)
            self.assertEqual(res["deduction"]["basic_limit"], expected_basic)
            self.assertEqual(res["deduction"]["extra_limit"], 2_000_000)

        # 2025 had no child bonus
        res_2025 = compute_tax_summary(2025, [], 60_000_000, 2, 0, self.policy_2025)
        self.assertEqual(res_2025["deduction"]["basic_limit"], 3_000_000)

        # Culture eligibility cap: <= 70M goes into extra (30%), > 70M folds into payment method (credit 15%)
        txs_culture = [
            self._tx(20_000_000, "credit", "none"),
            self._tx(2_000_000, "credit", "culture"),
        ]
        under_cap = compute_tax_summary(2026, txs_culture, 70_000_000, 0, 0, self.policy_2026)
        # Threshold = 17.5M; base_credit = 20M -> excess 2.5M * 15% = 375k; culture 2M * 30% = 600k extra
        self.assertEqual(under_cap["deduction"]["basic_applied"], 375_000)
        self.assertEqual(under_cap["deduction"]["extra_applied"], 600_000)

        over_cap = compute_tax_summary(2026, txs_culture, 80_000_000, 0, 0, self.policy_2026)
        # Threshold = 20M; culture 2M folds into credit -> base_credit = 22M -> excess 2M * 15% = 300k; extra = 0
        self.assertEqual(over_cap["deduction"]["basic_applied"], 300_000)
        self.assertEqual(over_cap["deduction"]["extra_applied"], 0)

    def test_marginal_tax_brackets_with_local_income_tax(self) -> None:
        # Check representative salaries hit 6.6%, 16.5%, 26.4%, 38.5%
        r_30m = estimate_tax_bracket(30_000_000, 0, self.policy_2026)
        r_60m = estimate_tax_bracket(60_000_000, 0, self.policy_2026)
        r_100m = estimate_tax_bracket(100_000_000, 0, self.policy_2026)
        r_150m = estimate_tax_bracket(150_000_000, 0, self.policy_2026)

        self.assertAlmostEqual(r_30m["effective_rate"], 0.066, places=4)
        self.assertAlmostEqual(r_60m["effective_rate"], 0.165, places=4)
        self.assertAlmostEqual(r_100m["effective_rate"], 0.264, places=4)
        self.assertAlmostEqual(r_150m["effective_rate"], 0.385, places=4)

        # Verify salary_table has 8 tiers and marks closest bracket as current
        res = compute_tax_summary(2026, [], 60_000_000, 0, 0, self.policy_2026)
        self.assertEqual(len(res["salary_table"]), 8)
        currents = [row for row in res["salary_table"] if row["is_current"]]
        self.assertEqual(len(currents), 1)
        self.assertEqual(currents[0]["salary"], 60_000_000)

    def test_2026_transit_40_vs_2027_sunset_30_and_basic_maxed(self) -> None:
        # Salary 60M -> threshold 15M; credit 15M + debit 10M (3M basic maxed) + transit 1M
        txs_2026 = [
            self._tx(15_000_000, "credit", "none", year=2026),
            self._tx(10_000_000, "debit", "none", year=2026),
            self._tx(1_000_000, "debit", "transit", year=2026),
        ]
        res_2026 = compute_tax_summary(2026, txs_2026, 60_000_000, 0, 0, self.policy_2026)
        self.assertEqual(res_2026["deduction"]["basic_applied"], 3_000_000)
        self.assertEqual(res_2026["deduction"]["extra_applied"], 400_000)  # 40%
        self.assertEqual(res_2026["strategy"]["phase"], "basic_maxed")

        txs_2027 = [
            self._tx(15_000_000, "credit", "none", year=2027),
            self._tx(10_000_000, "debit", "none", year=2027),
            self._tx(1_000_000, "debit", "transit", year=2027),
        ]
        res_2027 = compute_tax_summary(2027, txs_2027, 60_000_000, 0, 0, self.policy_2027)
        self.assertEqual(res_2027["policy"]["rates"]["transit"], 0.30)
        self.assertEqual(res_2027["deduction"]["extra_applied"], 300_000)  # 30% sunset


class TestTaxPolicyStoreAndMigration(unittest.TestCase):
    """Test external JSON hot-reload, sync/reset, and non-destructive legacy DB migration."""

    def test_policy_external_edit_hot_reload_sync_and_reset(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            policy_path = Path(td) / "tax_policies.json"
            store = TaxPolicyStore(policy_path)
            self.assertEqual(store.get_policy(2026)["rates"]["credit"], 0.15)

            # External edit to tax_policies.json (no restart!)
            raw = json.loads(policy_path.read_text(encoding="utf-8"))
            raw["policies"]["2026"]["rates"]["credit"] = 0.22
            raw["policies"]["2026"]["version"] = "2026.99"
            policy_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
            # Bump mtime explicitly in case filesystem resolution is coarse
            st = os.stat(policy_path)
            os.utime(policy_path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))

            reloaded = store.get_policy(2026)
            self.assertEqual(reloaded["rates"]["credit"], 0.22)
            self.assertEqual(reloaded["version"], "2026.99")

            # Sync via pasted JSON payload
            synced = store.sync_policy(
                policy_payload={
                    "2027": {
                        "rates": {"transit": 0.40},
                        "source_name": "2027 대중교통 40% 연장 확정",
                        "note": "일몰 연장 적용",
                    }
                }
            )
            self.assertIn(2027, synced["updated_years"])
            self.assertEqual(store.get_policy(2027)["rates"]["transit"], 0.40)

            # Reset 2026 back to statutory default
            reset_pol = store.reset_policy(2026)
            self.assertEqual(reset_pol["rates"]["credit"], 0.15)
            self.assertEqual(reset_pol["version"], "2026.1")

    def test_legacy_db_migration_and_backfill(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "legacy.db"
            conn = sqlite3.connect(str(db_path))
            conn.executescript(
                """
                CREATE TABLE transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    card_company TEXT NOT NULL,
                    card_last4 TEXT,
                    amount INTEGER NOT NULL,
                    raw_amount INTEGER NOT NULL,
                    currency TEXT DEFAULT 'KRW',
                    merchant TEXT NOT NULL,
                    category TEXT NOT NULL,
                    tx_type TEXT NOT NULL,
                    installment_months INTEGER DEFAULT 0,
                    accumulated_amount INTEGER,
                    tx_datetime TEXT NOT NULL,
                    memo TEXT DEFAULT '',
                    raw_sms TEXT DEFAULT '',
                    sender TEXT DEFAULT '',
                    dedup_hash TEXT UNIQUE,
                    is_demo INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                INSERT INTO transactions (
                    card_company, amount, raw_amount, merchant, category, tx_type, tx_datetime, is_demo, created_at
                ) VALUES
                    ('카카오뱅크', 50000, 50000, '티머니', '교통/주유', 'approval', '2026-05-01T08:00:00', 1, '2026-05-01T08:00:00'),
                    ('신한카드', 35000, 35000, '교보문고', '문화/여가', 'approval', '2026-05-02T14:00:00', 1, '2026-05-02T14:00:00');
                """
            )
            conn.commit()
            conn.close()

            db = Database(db_path=db_path, auto_seed=False)
            rows = db.list_transactions(limit=10)["items"]
            self.assertEqual(len(rows), 2)
            by_merch = {r["merchant"]: r for r in rows}
            self.assertEqual(by_merch["티머니"]["payment_method"], "debit")
            self.assertEqual(by_merch["티머니"]["tax_special_type"], "transit")
            self.assertEqual(by_merch["교보문고"]["tax_special_type"], "culture")

            settings = db.get_settings()
            self.assertEqual(settings["annual_salary"], 60_000_000)
            self.assertEqual(settings["children_count"], 0)
            self.assertEqual(settings["cash_receipt_extra"], 0)
            self.assertEqual(settings["policy_feed_url"], "")


class TestTaxLiveServerAndSSE(unittest.TestCase):
    """Live HTTP + SSE end-to-end verification of tax endpoints and instant policy propagation."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "tax_live.db"
        self.policy_path = Path(self._tmpdir.name) / "tax_policies.json"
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
        body: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json; charset=utf-8"} if data is not None else {}
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=5.0) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_live_policy_patch_sync_reset_hot_reload_and_sse(self) -> None:
        # Insert 20M credit (salary 60M -> threshold 15M, credit excess = 5M)
        status, created = self.request_json(
            "POST",
            "/api/transactions",
            {
                "merchant": "쿠팡",
                "amount": 20_000_000,
                "card_company": "신한카드",
                "category": "쇼핑",
                "payment_method": "credit",
                "tax_special_type": "none",
                "tx_datetime": "2026-04-10T10:00:00",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["transaction"]["payment_method"], "credit")

        # Initial summary at 15% credit rate -> 5M * 15% = 750,000
        status, s0 = self.request_json("GET", "/api/tax/summary?year=2026&salary=60000000&children=0")
        self.assertEqual(status, 200)
        self.assertEqual(s0["deduction"]["credit_deduction"], 750_000)

        # Subscribe to SSE stream to verify immediate tax_policy_updated event
        connected_evt = threading.Event()
        events_q: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue()
        stop_flag = threading.Event()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5.0)
        conn.request("GET", "/api/events")
        resp = conn.getresponse()
        self.assertEqual(resp.status, 200)

        def reader() -> None:
            cur_ev = ""
            try:
                while not stop_flag.is_set():
                    raw = resp.readline()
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

            # 1) PATCH /api/tax/policy/2026 -> change credit rate 15% -> 20% and base limit 3M -> 3.5M
            status, patched = self.request_json(
                "PATCH",
                "/api/tax/policy/2026",
                {
                    "rates": {"credit": 0.20},
                    "basic_limits": {"under_or_equal": {"base": 3_500_000}},
                    "note": "테스트 신용카드 공제율 20% 상향",
                },
            )
            self.assertEqual(status, 200)
            self.assertTrue(patched["ok"])
            self.assertEqual(patched["policy"]["rates"]["credit"], 0.20)
            self.assertEqual(patched["policy"]["basic_limits"]["under_or_equal"]["base"], 3_500_000)

            # Verify SSE broadcast arrived immediately
            ev_type, ev_data = events_q.get(timeout=2.0)
            self.assertEqual(ev_type, "tax_policy_updated")
            self.assertEqual(ev_data["year"], 2026)

            # Verify next GET /api/tax/summary reflects 20% immediately (5M * 20% = 1,000,000)
            status, s1 = self.request_json("GET", "/api/tax/summary?year=2026&salary=60000000&children=0")
            self.assertEqual(status, 200)
            self.assertEqual(s1["deduction"]["credit_deduction"], 1_000_000)
            self.assertEqual(s1["deduction"]["basic_limit"], 3_500_000)

            # 2) POST /api/tax/policy/sync with pasted JSON payload
            status, synced = self.request_json(
                "POST",
                "/api/tax/policy/sync",
                {
                    "policy": {
                        "2026": {
                            "rates": {"credit": 0.18},
                            "note": "동기화 테스트",
                        }
                    }
                },
            )
            self.assertEqual(status, 200)
            self.assertTrue(synced["ok"])
            self.assertIn(2026, synced["updated_years"])
            ev_type2, _ = events_q.get(timeout=2.0)
            self.assertEqual(ev_type2, "tax_policy_updated")

            status, s2 = self.request_json("GET", "/api/tax/summary?year=2026&salary=60000000&children=0")
            self.assertEqual(s2["deduction"]["credit_deduction"], 900_000)

            # 3) External edit to tax_policies.json hot-reloads on next HTTP request without server restart!
            disk_json = json.loads(self.policy_path.read_text(encoding="utf-8"))
            disk_json["policies"]["2026"]["rates"]["credit"] = 0.25
            self.policy_path.write_text(json.dumps(disk_json, ensure_ascii=False, indent=2), encoding="utf-8")
            st = os.stat(self.policy_path)
            os.utime(self.policy_path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))

            status, s3 = self.request_json("GET", "/api/tax/summary?year=2026&salary=60000000&children=0")
            self.assertEqual(status, 200)
            self.assertEqual(s3["deduction"]["credit_deduction"], 1_250_000)

            # 4) POST /api/tax/policy/2026/reset restores statutory defaults (15%, 3M)
            status, reset_res = self.request_json("POST", "/api/tax/policy/2026/reset")
            self.assertEqual(status, 200)
            self.assertTrue(reset_res["ok"])
            self.assertEqual(reset_res["policy"]["rates"]["credit"], 0.15)
            ev_type3, _ = events_q.get(timeout=2.0)
            self.assertEqual(ev_type3, "tax_policy_updated")

            status, s4 = self.request_json("GET", "/api/tax/summary?year=2026&salary=60000000&children=0")
            self.assertEqual(s4["deduction"]["credit_deduction"], 750_000)
            self.assertEqual(s4["deduction"]["basic_limit"], 3_000_000)

            # 5) GET /api/tax/policies & /api/tax/policy/2026
            status, all_pol = self.request_json("GET", "/api/tax/policies")
            self.assertEqual(status, 200)
            self.assertEqual(all_pol["available_years"], [2024, 2025, 2026, 2027])

            status, one_pol = self.request_json("GET", "/api/tax/policy/2026")
            self.assertEqual(status, 200)
            self.assertTrue(one_pol["ok"])
            self.assertEqual(one_pol["policy"]["year"], 2026)

            # 6) SMS webhook saves payment_method & tax_special_type automatically
            status, sms_res = self.request_json(
                "POST",
                "/api/sms",
                {
                    "text": "[Web발신]\nKB국민체크(8901) 승인\n홍*동님 06/10 08:25\n일시불 58,400원 티머니 후불교통",
                    "sender": "1588-1688",
                    "received_at": "2026-06-10T08:25:00",
                },
            )
            self.assertEqual(status, 201)
            self.assertEqual(sms_res["transaction"]["payment_method"], "debit")
            self.assertEqual(sms_res["transaction"]["tax_special_type"], "transit")
        finally:
            stop_flag.set()
            conn.close()
            t.join(timeout=2.0)

    def test_next_year_simulation_golden_ratio_comparison_and_live_policy(self) -> None:
        # Seed 2026 actual transactions so actual_prev_year_monthly_avg is non-zero
        self.request_json(
            "POST",
            "/api/transactions",
            {
                "merchant": "이마트",
                "amount": 12_000_000,
                "card_company": "신한카드",
                "category": "마트/편의점",
                "payment_method": "credit",
                "tax_special_type": "none",
                "tx_datetime": "2026-03-10T12:00:00",
            },
        )
        self.request_json(
            "POST",
            "/api/transactions",
            {
                "merchant": "티머니",
                "amount": 1_200_000,
                "card_company": "카카오뱅크",
                "category": "교통/주유",
                "payment_method": "debit",
                "tax_special_type": "transit",
                "tx_datetime": "2026-04-10T08:00:00",
            },
        )

        # 1) 2027 simulation with annual inputs: salary 60M (threshold 15M), credit 20M, debit 5M, transit 2M
        # Total = 27M; golden_ratio puts 15M on credit + 12M on debit (all_credit would be 15% vs golden 30%!)
        status, sim = self.request_json(
            "POST",
            "/api/tax/simulate",
            {
                "year": 2027,
                "annual_salary": 60_000_000,
                "children_count": 0,
                "credit_annual": 20_000_000,
                "debit_annual": 5_000_000,
                "cash_receipt_annual": 0,
                "transit_annual": 2_000_000,
                "culture_annual": 0,
                "market_annual": 0,
                "compare_year": 2026,
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(sim["simulation"]["is_simulation"])
        self.assertEqual(sim["year"], 2027)
        # 2027 transit default is 30%: 2M * 30% = 600,000 extra deduction
        self.assertEqual(sim["deduction"]["extra_applied"], 600_000)

        # Golden ratio check (credit = 25% threshold = 15M, debit = remaining)
        gr = sim["golden_ratio"]
        self.assertEqual(gr["credit_annual"], 15_000_000)
        self.assertEqual(gr["debit_annual"], sim["spending"]["total"] - 15_000_000)
        self.assertGreater(gr["estimated_refund"], gr["all_credit_refund"])
        self.assertEqual(gr["extra_gain_vs_all_credit"], gr["estimated_refund"] - gr["all_credit_refund"])

        # Kid-friendly summary strings present
        ks = sim["kid_summary"]
        for key in ("step1_status", "step2_tip", "step3_status"):
            self.assertTrue(isinstance(ks.get(key), str) and len(ks[key]) > 0)

        # Comparison: 2026 had 40% transit vs 2027 30% -> 2026 refund is higher for same spend!
        comp = sim["comparison"]
        self.assertEqual(comp["compare_year"], 2026)
        self.assertAlmostEqual(comp["compare_policy_transit_rate"], 0.40, places=4)
        self.assertGreater(comp["same_spend_prev_year_refund"], sim["refund"]["estimated_refund"])
        self.assertTrue(comp["policy_diff_note"])
        # actual_prev_year_monthly_avg reflects 12M/12 = 1M credit & 1.2M/12 = 100k transit
        avg = comp["actual_prev_year_monthly_avg"]
        self.assertEqual(avg["credit"], 1_000_000)
        self.assertEqual(avg["transit"], 100_000)

        # 2) Monthly convenience inputs test
        status, sim_m = self.request_json(
            "POST",
            "/api/tax/simulate",
            {
                "year": 2027,
                "annual_salary": 60_000_000,
                "credit_monthly": 1_250_000,  # 15,000,000/yr
                "debit_monthly": 500_000,     # 6,000,000/yr -> 1,800,000 basic deduction
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(sim_m["spending"]["credit"], 15_000_000)
        self.assertEqual(sim_m["spending"]["debit"], 6_000_000)
        self.assertEqual(sim_m["deduction"]["basic_applied"], 1_800_000)

        # 3) Instant policy update on 2027 (extend transit 30% -> 40%) immediately updates next simulation!
        status, patched = self.request_json(
            "PATCH",
            "/api/tax/policy/2027",
            {"rates": {"transit": 0.40}, "note": "2027 대중교통 40% 연장 확정"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(patched["policy"]["rates"]["transit"], 0.40)

        status, sim_after = self.request_json(
            "POST",
            "/api/tax/simulate",
            {
                "year": 2027,
                "annual_salary": 60_000_000,
                "credit_annual": 20_000_000,
                "debit_annual": 5_000_000,
                "transit_annual": 2_000_000,
                "compare_year": 2026,
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(sim_after["deduction"]["extra_applied"], 800_000)  # 2M * 40%!
        self.assertEqual(sim_after["refund"]["estimated_refund"], sim_after["comparison"]["same_spend_prev_year_refund"])


if __name__ == "__main__":
    unittest.main()
