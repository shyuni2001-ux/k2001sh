"""Comprehensive tests for Dual SQLite + PostgreSQL backend, DB-backed TaxPolicyStore, and Keep-Alive workflow."""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import tempfile
import threading
import types
import unittest
import urllib.request
from pathlib import Path
from typing import Any
from unittest import mock

from backend.database import Database, normalize_database_url
from backend.server import create_server
from backend.tax_policy import TaxPolicyStore

REPO_ROOT = Path(__file__).resolve().parent.parent


class _MockPGOperationalError(Exception):
    """Simulated psycopg.OperationalError for serverless connection drop testing."""


_MockPGOperationalError.__name__ = "OperationalError"


class _MockPGIntegrityError(Exception):
    """Simulated psycopg.IntegrityError for UNIQUE constraint testing."""


_MockPGIntegrityError.__name__ = "IntegrityError"


class _MockPGCursor:
    """Translates PostgreSQL syntax (%s, SERIAL, information_schema) onto a real SQLite backend."""

    def __init__(self, sqlite_conn: sqlite3.Connection, fail_next_flag: list[bool]) -> None:
        self._conn = sqlite_conn
        self._fail_next_flag = fail_next_flag
        self._cur = sqlite_conn.cursor()

    def _translate(self, query: str) -> str:
        q = query.replace("%s", "?")
        q = re.sub(r"\bSERIAL\s+PRIMARY\s+KEY\b", "INTEGER PRIMARY KEY AUTOINCREMENT", q, flags=re.IGNORECASE)
        if "information_schema.tables" in q.lower():
            return "SELECT name FROM sqlite_master WHERE type='table' AND name=?"
        if "information_schema.columns" in q.lower():
            return "SELECT name AS column_name FROM pragma_table_info('transactions')"
        return q

    def execute(self, query: str, params: Any = None) -> "_MockPGCursor":
        if self._fail_next_flag[0]:
            self._fail_next_flag[0] = False
            raise _MockPGOperationalError("SSL connection has been closed unexpectedly")
        translated = self._translate(query)
        try:
            if params is None:
                self._cur.execute(translated)
            else:
                self._cur.execute(translated, params)
        except sqlite3.IntegrityError as exc:
            raise _MockPGIntegrityError(str(exc)) from exc
        return self

    def executemany(self, query: str, seq_of_params: Any) -> "_MockPGCursor":
        translated = self._translate(query)
        try:
            self._cur.executemany(translated, seq_of_params)
        except sqlite3.IntegrityError as exc:
            raise _MockPGIntegrityError(str(exc)) from exc
        return self

    def fetchone(self) -> dict[str, Any] | None:
        row = self._cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self._cur.fetchall()]

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount

    def __enter__(self) -> "_MockPGCursor":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._cur.close()


class _MockPGConnection:
    def __init__(self, sqlite_conn: sqlite3.Connection, fail_next_flag: list[bool]) -> None:
        self._conn = sqlite_conn
        self._fail_next_flag = fail_next_flag
        self.closed = False

    def cursor(self) -> _MockPGCursor:
        if self.closed:
            raise _MockPGOperationalError("connection is closed")
        return _MockPGCursor(self._conn, self._fail_next_flag)

    def execute(self, query: str, params: Any = None) -> _MockPGCursor:
        cur = self.cursor()
        return cur.execute(query, params)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self.closed = True


def _build_mock_psycopg_modules() -> tuple[dict[str, Any], dict[str, Any]]:
    """Build fake psycopg & psycopg.rows modules backed by a persistent in-memory SQLite DB."""
    backing_sqlite = sqlite3.connect(":memory:", check_same_thread=False)
    backing_sqlite.row_factory = sqlite3.Row
    state: dict[str, Any] = {
        "connect_calls": [],
        "fail_next": [False],
        "backing_sqlite": backing_sqlite,
    }

    rows_mod = types.ModuleType("psycopg.rows")
    sentinel_dict_row = object()
    rows_mod.dict_row = sentinel_dict_row  # type: ignore[attr-defined]

    pg_mod = types.ModuleType("psycopg")
    pg_mod.OperationalError = _MockPGOperationalError  # type: ignore[attr-defined]
    pg_mod.InterfaceError = _MockPGOperationalError  # type: ignore[attr-defined]
    pg_mod.IntegrityError = _MockPGIntegrityError  # type: ignore[attr-defined]
    pg_mod.rows = rows_mod  # type: ignore[attr-defined]

    def fake_connect(dsn: str, **kwargs: Any) -> _MockPGConnection:
        state["connect_calls"].append({"dsn": dsn, "kwargs": kwargs})
        return _MockPGConnection(backing_sqlite, state["fail_next"])

    pg_mod.connect = fake_connect  # type: ignore[attr-defined]
    return {"psycopg": pg_mod, "psycopg.rows": rows_mod}, state


class TestDatabaseUrlNormalizationAndConfigs(unittest.TestCase):
    """Verify DATABASE_URL normalization, Dockerfile psycopg[binary], and GitHub Keep-Alive workflow."""

    def test_normalize_database_url(self) -> None:
        # Remote postgres:// -> postgresql:// + sslmode=require
        self.assertEqual(
            normalize_database_url("postgres://user:pw@ep-demo.us-east-2.aws.neon.tech/neondb"),
            "postgresql://user:pw@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require",
        )
        # Existing sslmode preserved without duplication
        self.assertEqual(
            normalize_database_url("postgresql://u:p@db.supabase.co:5432/postgres?sslmode=verify-full"),
            "postgresql://u:p@db.supabase.co:5432/postgres?sslmode=verify-full",
        )
        # Localhost / 127.0.0.1 untouched (no sslmode=require added)
        self.assertEqual(
            normalize_database_url("postgresql://u:p@localhost:5432/ledger"),
            "postgresql://u:p@localhost:5432/ledger",
        )
        self.assertEqual(
            normalize_database_url("postgres://u:p@127.0.0.1:5432/ledger"),
            "postgresql://u:p@127.0.0.1:5432/ledger",
        )
        self.assertEqual(normalize_database_url("   "), "")
        self.assertEqual(normalize_database_url(None), "")

    def test_dockerfile_and_keep_alive_workflow(self) -> None:
        df_text = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("psycopg[binary]", df_text)

        wf_path = REPO_ROOT / ".github" / "workflows" / "keep-alive.yml"
        self.assertTrue(wf_path.is_file(), "Missing .github/workflows/keep-alive.yml")
        wf_text = wf_path.read_text(encoding="utf-8")
        self.assertIn("*/10 * * * *", wf_text)
        self.assertIn("workflow_dispatch", wf_text)
        self.assertIn("https://card-glance-ledger.onrender.com/api/health", wf_text)


class TestPostgreSQLCodePathAndAutoReconnect(unittest.TestCase):
    """Exercise full PostgreSQL code path in Database via mock psycopg adapter."""

    def test_full_postgres_crud_pin_demo_policies_and_reconnect_retry(self) -> None:
        modules, pg_state = _build_mock_psycopg_modules()
        try:
            with mock.patch.dict(sys.modules, modules):
                with tempfile.TemporaryDirectory() as td:
                    db = Database(
                        db_path=Path(td) / "ignored.db",
                        auto_seed=False,
                        database_url="postgres://user:pass@ep-cool.neon.tech/neondb",
                    )
                    self.assertEqual(db.storage_backend, "postgresql")
                    self.assertEqual(len(pg_state["connect_calls"]), 1)
                    first_conn = pg_state["connect_calls"][0]
                    self.assertIn("sslmode=require", first_conn["dsn"])
                    self.assertEqual(first_conn["kwargs"]["connect_timeout"], 10)
                    self.assertEqual(first_conn["kwargs"]["keepalives"], 1)

                    # 1) Create transaction (RETURNING id) + dedup conflict handling
                    tx1, is_dup1 = db.create_transaction(
                        {
                            "card_company": "신한카드",
                            "amount": 12500,
                            "merchant": "스타벅스 강남점",
                            "category": "카페/간식",
                            "tx_type": "approval",
                            "payment_method": "credit",
                            "tax_special_type": "none",
                            "tx_datetime": "2026-12-31T10:00:00",
                            "dedup_hash": "pg-hash-001",
                        }
                    )
                    self.assertFalse(is_dup1)
                    self.assertIsInstance(tx1["id"], int)
                    self.assertEqual(tx1["merchant"], "스타벅스 강남점")

                    tx1_dup, is_dup2 = db.create_transaction(
                        {
                            "card_company": "신한카드",
                            "amount": 12500,
                            "merchant": "스타벅스 강남점",
                            "category": "카페/간식",
                            "tx_type": "approval",
                            "tx_datetime": "2026-12-31T10:00:00",
                            "dedup_hash": "pg-hash-001",
                        }
                    )
                    self.assertTrue(is_dup2)
                    self.assertEqual(tx1_dup["id"], tx1["id"])
                    self.assertEqual(db.find_by_dedup_hash("pg-hash-001")["id"], tx1["id"])

                    # 2) List, Update, Delete
                    listed = db.list_transactions(year=2026, month=12, q="스타벅스")
                    self.assertEqual(listed["total"], 1)
                    self.assertEqual(listed["sum_amount"], 12500)

                    updated = db.update_transaction(tx1["id"], {"amount": 15000, "tx_type": "cancel", "memo": "취소됨"})
                    self.assertEqual(updated["amount"], -15000)
                    self.assertEqual(updated["tx_type"], "cancel")

                    # 3) PIN auth on Postgres
                    self.assertFalse(db.is_pin_enabled())
                    db.set_pin("2580")
                    self.assertTrue(db.is_pin_enabled())
                    self.assertTrue(db.verify_pin("2580"))
                    self.assertFalse(db.verify_pin("0000"))
                    db.disable_pin()
                    self.assertFalse(db.is_pin_enabled())

                    # 4) Seed & Clear demo data on Postgres
                    inserted_demo = db.seed_demo_data()
                    self.assertGreater(inserted_demo, 500)
                    stats = db.get_meta_stats()
                    self.assertTrue(stats["demo_mode"])
                    self.assertEqual(stats["total_count"], stats["demo_count"] + 1)

                    cleared = db.clear_demo_data(clear_all=False)
                    self.assertEqual(cleared, inserted_demo)
                    self.assertEqual(db.get_meta_stats()["total_count"], 1)

                    # 5) Tax policy overrides persistence on Postgres
                    db.save_tax_policy_override(2026, {"year": 2026, "rates": {"credit": 0.21}})
                    overrides = db.get_all_tax_policy_overrides()
                    self.assertIn(2026, overrides)
                    self.assertEqual(overrides[2026]["rates"]["credit"], 0.21)
                    db.delete_tax_policy_override(2026)
                    self.assertNotIn(2026, db.get_all_tax_policy_overrides())

                    # 6) Simulate dropped serverless connection -> auto-reconnect & retry succeeds!
                    conns_before = len(pg_state["connect_calls"])
                    pg_state["fail_next"][0] = True
                    fetched = db.get_transaction(tx1["id"])
                    self.assertIsNotNone(fetched)
                    self.assertEqual(fetched["id"], tx1["id"])
                    self.assertEqual(len(pg_state["connect_calls"]), conns_before + 1)

                    self.assertTrue(db.delete_transaction(tx1["id"]))
                    self.assertIsNone(db.get_transaction(tx1["id"]))
                    db.close()
        finally:
            pg_state["backing_sqlite"].close()


class TestDBBackedTaxPolicyAndLiveEndpoints(unittest.TestCase):
    """Verify DB-backed TaxPolicyStore survives ephemeral disk wipe and /api/health & /api/meta storage fields."""

    def test_tax_policy_survives_json_file_deletion_and_health_meta_storage_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "ephemeral_test.db"
            policy_path = Path(td) / "tax_policies.json"
            server = create_server(
                host="127.0.0.1",
                port=0,
                db_path=db_path,
                auto_seed=False,
                quiet=True,
            )
            port = server.server_address[1]
            base_url = f"http://127.0.0.1:{port}"
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def req_json(method: str, path: str, body: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> tuple[int, dict[str, Any]]:
                hdrs = dict(headers or {})
                data = None
                if body is not None:
                    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
                    hdrs["Content-Type"] = "application/json; charset=utf-8"
                req = urllib.request.Request(f"{base_url}{path}", data=data, headers=hdrs, method=method)
                with opener.open(req, timeout=5.0) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))

            try:
                # 1) /api/health and /api/meta expose storage_backend and persistent_db
                st, health = req_json("GET", "/api/health")
                self.assertEqual(st, 200)
                self.assertEqual(health["storage_backend"], "sqlite")
                self.assertTrue(health["persistent_db"])

                st, meta_local = req_json("GET", "/api/meta")
                self.assertEqual(st, 200)
                self.assertEqual(meta_local["storage_backend"], "sqlite")
                self.assertTrue(meta_local["persistent_db"])

                # Under cloud HTTPS proxy headers with SQLite -> persistent_db must be False!
                st, meta_cloud_sqlite = req_json(
                    "GET",
                    "/api/meta",
                    headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "card-glance-ledger.onrender.com"},
                )
                self.assertEqual(st, 200)
                self.assertEqual(meta_cloud_sqlite["storage_backend"], "sqlite")
                self.assertTrue(meta_cloud_sqlite["is_cloud"])
                self.assertFalse(meta_cloud_sqlite["persistent_db"])

                # 2) PATCH 2026 policy via API
                st, patched = req_json(
                    "PATCH",
                    "/api/tax/policy/2026",
                    {"rates": {"credit": 0.21}, "note": "Render 재시작 영구보존 테스트"},
                )
                self.assertEqual(st, 200)
                self.assertEqual(patched["policy"]["rates"]["credit"], 0.21)
            finally:
                server.shutdown()
                server.server_close()
                t.join(timeout=3.0)

            # 3) Delete local tax_policies.json (simulating Render ephemeral disk wipe!)
            if policy_path.exists():
                policy_path.unlink()
            self.assertFalse(policy_path.exists())

            # Instantiate fresh TaxPolicyStore backed by the same DB -> must restore custom 2026 policy!
            fresh_db = Database(db_path=db_path, auto_seed=False)
            fresh_store = TaxPolicyStore(policy_path=policy_path, db=fresh_db)
            restored = fresh_store.get_policy(2026)
            self.assertEqual(restored["rates"]["credit"], 0.21)
            self.assertTrue(any("Render 재시작 영구보존 테스트" in c.get("note", "") for c in restored.get("changelog", [])))


if __name__ == "__main__":
    unittest.main()
