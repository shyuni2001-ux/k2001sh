"""Verification tests for PIN Lock auth gate, session cookies, rate limiting, reverse-proxy HTTPS & cloud configs."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from unittest import mock

from backend.database import Database
from backend.server import create_server

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestCloudEnvBootstrappingAndHygiene(unittest.TestCase):
    """Test APP_PIN / WEBHOOK_TOKEN / REQUIRE_TOKEN env bootstrapping and git/cloud files."""

    def test_env_var_bootstrapping_on_fresh_db(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "cloud_boot.db"
            env_patch = {
                "APP_PIN": "482910",
                "WEBHOOK_TOKEN": "render-secret-tok-xyz",
                "APP_ENV": "cloud",
            }
            with mock.patch.dict(os.environ, env_patch, clear=False):
                db = Database(db_path=db_path, auto_seed=False)
                self.assertTrue(db.is_pin_enabled())
                self.assertEqual(db.get_pin_length(), 6)
                self.assertTrue(db.verify_pin("482910"))
                self.assertFalse(db.verify_pin("000000"))

                settings = db.get_settings()
                self.assertEqual(settings["webhook_token"], "render-secret-tok-xyz")
                self.assertTrue(settings["require_token"])
                self.assertTrue(settings["pin_enabled"])
                self.assertEqual(settings["pin_length"], 6)
                # Sensitive fields must NEVER leak from get_settings()
                for forbidden in ("pin_hash", "pin_salt", "session_secret"):
                    self.assertNotIn(forbidden, settings)

    def test_gitignore_and_render_cloud_configs(self) -> None:
        gitignore = REPO_ROOT / ".gitignore"
        self.assertTrue(gitignore.is_file(), "Missing .gitignore")
        gi_text = gitignore.read_text(encoding="utf-8")
        for pattern in ("data/*.db", "data/*.log", "__pycache__/"):
            self.assertIn(pattern, gi_text)

        ry_text = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
        for needle in ("APP_ENV", "REQUIRE_TOKEN", "WEBHOOK_TOKEN", "generateValue: true", "DB_PATH"):
            self.assertIn(needle, ry_text)

        df_text = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("APP_ENV=cloud", df_text)


class TestPinAuthGateAndReverseProxyLive(unittest.TestCase):
    """Live HTTP verification of PIN lock, cookies, rate limiting, webhook bypass, and HTTPS proxy headers."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "auth_live.db"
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

    def request_raw(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        req_headers = dict(headers or {})
        body = None
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json; charset=utf-8")
        req = urllib.request.Request(f"{self.base_url}{path}", data=body, headers=req_headers, method=method)
        try:
            with self._opener.open(req, timeout=5.0) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, hdrs, resp.read()
        except urllib.error.HTTPError as err:
            hdrs = {k.lower(): v for k, v in err.headers.items()}
            return err.code, hdrs, err.read()

    def request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], dict[str, Any]]:
        status, hdrs, raw = self.request_raw(method, path, json_body=json_body, headers=headers)
        return status, hdrs, json.loads(raw.decode("utf-8"))

    @staticmethod
    def _extract_cookie_pair(set_cookie_header: str) -> str:
        return set_cookie_header.split(";", 1)[0].strip()

    def test_pin_lifecycle_auth_gate_webhook_and_reverse_proxy(self) -> None:
        # 1) PIN disabled by default
        status, _, auth0 = self.request_json("GET", "/api/auth/status")
        self.assertEqual(status, 200)
        self.assertFalse(auth0["pin_enabled"])
        self.assertTrue(auth0["authenticated"])

        # Enable require_token so we can also test POST /api/sms with X-API-Key while PIN-locked
        status, _, set_res = self.request_json(
            "PATCH",
            "/api/settings",
            json_body={"require_token": True, "webhook_token": "ios-shortcut-key-777"},
        )
        self.assertEqual(status, 200)

        # 2) PIN validation rejects invalid PINs
        for bad_pin in ("123", "1234567", "abcd", "12a4", ""):
            status, _, err = self.request_json("POST", "/api/auth/pin", json_body={"new_pin": bad_pin})
            self.assertEqual(status, 400, f"Expected 400 for bad PIN {bad_pin!r}")
            self.assertFalse(err["ok"])

        # 3) Set valid 4-digit PIN -> returns 200 + HttpOnly session cookie
        status, hdrs, pin_set = self.request_json("POST", "/api/auth/pin", json_body={"new_pin": "2580"})
        self.assertEqual(status, 200)
        self.assertTrue(pin_set["ok"])
        self.assertTrue(pin_set["pin_enabled"])
        self.assertEqual(pin_set["pin_length"], 4)
        self.assertIn("cardglance_session=", hdrs.get("set-cookie", ""))
        self.assertIn("HttpOnly", hdrs.get("set-cookie", ""))

        # 4) Without cookie when PIN enabled: protected APIs MUST return 401 auth_required=True!
        status, _, auth_locked = self.request_json("GET", "/api/auth/status")
        self.assertEqual(status, 200)
        self.assertTrue(auth_locked["pin_enabled"])
        self.assertFalse(auth_locked["authenticated"])

        protected_checks = [
            ("GET", "/api/meta", None),
            ("GET", "/api/transactions", None),
            ("GET", "/api/analytics/summary?year=2026&month=12", None),
            ("GET", "/api/tax/summary?year=2026", None),
            ("GET", "/api/settings", None),
            ("GET", "/api/events", None),
            ("POST", "/api/sync/batch", {"operations": []}),
            ("POST", "/api/auth/pin", {"current_pin": "2580", "disable": True}),
        ]
        for method, path, body in protected_checks:
            with self.subTest(protected=f"{method} {path}"):
                st, _, res = self.request_json(method, path, json_body=body)
                self.assertEqual(st, 401)
                self.assertTrue(res.get("auth_required"))

        # Static shell & /api/health MUST remain publicly accessible
        for pub_path in ("/", "/index.html", "/api/health"):
            st, _, _ = self.request_raw("GET", pub_path)
            self.assertEqual(st, 200)

        # POST /api/sms (iOS Shortcuts webhook) MUST still work with X-API-Key even while PIN-locked!
        status, _, sms_res = self.request_json(
            "POST",
            "/api/sms",
            json_body={
                "text": "[Web발신]\n신한카드승인 홍*동(1234) 12/31 10:10\n7,500원 일시불\n스타벅스",
                "sender": "1544-7200",
                "received_at": "2026-12-31T10:10:00",
            },
            headers={"X-API-Key": "ios-shortcut-key-777"},
        )
        self.assertEqual(status, 201)
        self.assertTrue(sms_res["ok"])

        # 5) Login with right PIN + X-Forwarded-Proto: https -> 200 + HttpOnly + Secure cookie
        status, login_hdrs, login_res = self.request_json(
            "POST",
            "/api/auth/login",
            json_body={"pin": "2580"},
            headers={"X-Forwarded-Proto": "https"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(login_res["ok"])
        self.assertTrue(login_res["authenticated"])
        sc = login_hdrs.get("set-cookie", "")
        self.assertIn("cardglance_session=", sc)
        self.assertIn("HttpOnly", sc)
        self.assertIn("Secure", sc)
        cookie_header = self._extract_cookie_pair(sc)

        # 6) Authenticated cookie unlocks protected APIs + test Reverse-Proxy URL detection
        status, _, meta = self.request_json(
            "GET",
            "/api/meta",
            headers={
                "Cookie": cookie_header,
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "my-ledger.onrender.com",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(meta["webhook_url_local"], "https://my-ledger.onrender.com/api/sms")
        self.assertEqual(meta["public_base_url"], "https://my-ledger.onrender.com")
        self.assertTrue(meta["is_cloud"])
        self.assertTrue(meta["pin_enabled"])
        self.assertEqual(meta["pin_length"], 4)

        status, _, txs = self.request_json("GET", "/api/transactions", headers={"Cookie": cookie_header})
        self.assertEqual(status, 200)
        self.assertEqual(txs["total"], 1)

        # 7) POST /api/auth/pin with wrong current_pin -> 403
        status, _, wrong_cur = self.request_json(
            "POST",
            "/api/auth/pin",
            json_body={"current_pin": "9999", "disable": True},
            headers={"Cookie": cookie_header},
        )
        self.assertEqual(status, 403)
        self.assertFalse(wrong_cur["ok"])

        # 8) POST /api/auth/logout expires cookie (Max-Age=0)
        status, logout_hdrs, logout_res = self.request_json("POST", "/api/auth/logout")
        self.assertEqual(status, 200)
        self.assertTrue(logout_res["ok"])
        self.assertIn("Max-Age=0", logout_hdrs.get("set-cookie", ""))

        # 9) Disable PIN with right current_pin & valid session -> re-opens APIs
        status, _, dis_res = self.request_json(
            "POST",
            "/api/auth/pin",
            json_body={"current_pin": "2580", "disable": True},
            headers={"Cookie": cookie_header},
        )
        self.assertEqual(status, 200)
        self.assertFalse(dis_res["pin_enabled"])

        status, _, unlocked_meta = self.request_json("GET", "/api/meta")
        self.assertEqual(status, 200)
        self.assertFalse(unlocked_meta["pin_enabled"])

    def test_login_brute_force_5_failures_lockout_429(self) -> None:
        status, _, _ = self.request_json("POST", "/api/auth/pin", json_body={"new_pin": "1357"})
        self.assertEqual(status, 200)

        # First 4 failures -> 401; 5th failure -> 429 lockout
        for attempt in range(1, 5):
            st, _, res = self.request_json("POST", "/api/auth/login", json_body={"pin": "0000"})
            self.assertEqual(st, 401, f"Attempt {attempt} expected 401")
            self.assertFalse(res["ok"])

        st5, _, res5 = self.request_json("POST", "/api/auth/login", json_body={"pin": "0000"})
        self.assertEqual(st5, 429)
        self.assertFalse(res5["ok"])
        self.assertGreater(res5.get("retry_after", 0), 0)

        # Even correct PIN is blocked during active lockout
        st6, _, res6 = self.request_json("POST", "/api/auth/login", json_body={"pin": "1357"})
        self.assertEqual(st6, 429)
        self.assertFalse(res6["ok"])


if __name__ == "__main__":
    unittest.main()
