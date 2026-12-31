"""Verification tests for always-on server hardening, batch offline sync, scripts & cloud configs."""

from __future__ import annotations

import http.client
import json
import os
import queue
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from backend.server import create_server

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestAlwaysOnAssetsAndScripts(unittest.TestCase):
    """Verify macOS launchd service scripts, Dockerfile, and render.yaml."""

    def test_service_scripts_executable_and_valid_bash(self) -> None:
        scripts = [
            REPO_ROOT / "scripts" / "install_service.sh",
            REPO_ROOT / "scripts" / "uninstall_service.sh",
            REPO_ROOT / "scripts" / "status_service.sh",
        ]
        for script in scripts:
            with self.subTest(script=script.name):
                self.assertTrue(script.is_file(), f"Missing {script}")
                self.assertTrue(os.access(script, os.X_OK), f"{script.name} is not executable")
                res = subprocess.run(
                    ["bash", "-n", str(script)],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                self.assertEqual(res.returncode, 0, f"bash -n failed for {script.name}: {res.stderr}")

        install_txt = (REPO_ROOT / "scripts" / "install_service.sh").read_text(encoding="utf-8")
        for needle in ("com.cardglance.server", "RunAtLoad", "KeepAlive", "ThrottleInterval", "/api/health"):
            self.assertIn(needle, install_txt)

    def test_dockerfile_and_render_yaml_valid(self) -> None:
        dockerfile = REPO_ROOT / "Dockerfile"
        render_yaml = REPO_ROOT / "render.yaml"
        self.assertTrue(dockerfile.is_file())
        self.assertTrue(render_yaml.is_file())

        df_text = dockerfile.read_text(encoding="utf-8")
        self.assertIn("FROM python:3.11", df_text)
        self.assertIn("HEALTHCHECK", df_text)
        self.assertIn("/api/health", df_text)
        self.assertIn("run.py", df_text)

        ry_text = render_yaml.read_text(encoding="utf-8")
        self.assertIn("services:", ry_text)
        self.assertIn("healthCheckPath: /api/health", ry_text)
        self.assertIn("DB_PATH", ry_text)
        self.assertIn("dockerfilePath: ./Dockerfile", ry_text)


class TestAlwaysOnLiveServer(unittest.TestCase):
    """Live server tests for /api/health, abrupt TCP resets, and POST /api/sync/batch + SSE."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "always_on.db"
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

    def test_health_endpoint_fields(self) -> None:
        status, health = self.request_json("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertIn("version", health)
        self.assertIsInstance(health["uptime_sec"], int)
        self.assertGreaterEqual(health["uptime_sec"], 0)
        self.assertIsInstance(health["lan_ip"], str)
        self.assertTrue(len(health["lan_ip"]) > 0)
        self.assertEqual(health["port"], self.port)
        self.assertEqual(health["pid"], os.getpid())
        self.assertIn("timestamp", health)

    def test_abrupt_tcp_reset_does_not_crash_server(self) -> None:
        # Simulate multiple iOS Safari keep-alive RST drops & half-sent requests
        for _ in range(5):
            sock = socket.create_connection(("127.0.0.1", self.port), timeout=3.0)
            # Send partial HTTP request then force TCP RST with SO_LINGER(1, 0)
            sock.sendall(b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: keep-alive\r\n\r\n")
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            sock.close()

        # Also open and immediately drop without sending bytes
        sock2 = socket.create_connection(("127.0.0.1", self.port), timeout=3.0)
        sock2.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        sock2.close()

        # Server must stay completely healthy and serve subsequent requests cleanly
        status, health = self.request_json("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")

    def test_batch_sync_idempotent_ops_and_sse_broadcast(self) -> None:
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

            sms_body = (
                "[Web발신]\n"
                "신한카드승인 홍*동(1234) 12/31 09:15\n"
                "6,500원 일시불\n"
                "스타벅스코리아"
            )
            batch_ops = [
                {
                    "op": "create_tx",
                    "client_id": "offline-tx-001",
                    "payload": {
                        "merchant": "GS25 오프라인점",
                        "amount": 4500,
                        "card_company": "카카오뱅크",
                        "category": "마트/편의점",
                        "payment_method": "debit",
                        "tx_datetime": "2026-12-31T08:10:00",
                    },
                },
                {
                    "op": "sms",
                    "client_id": "offline-sms-001",
                    "payload": {
                        "text": sms_body,
                        "sender": "1544-7200",
                        "received_at": "2026-12-31T09:15:30",
                    },
                },
                {
                    "op": "update_settings",
                    "client_id": "offline-set-001",
                    "payload": {"monthly_budget": 2_400_000},
                },
            ]

            status, res1 = self.request_json("POST", "/api/sync/batch", {"operations": batch_ops})
            self.assertEqual(status, 200)
            self.assertTrue(res1["ok"])
            self.assertEqual(res1["applied_count"], 3)
            self.assertEqual([r["status"] for r in res1["results"]], ["applied", "applied", "applied"])
            created_tx_id = res1["results"][0]["transaction"]["id"]

            # Must broadcast SSE data_reset
            ev_type, ev_data = events_q.get(timeout=2.0)
            self.assertEqual(ev_type, "data_reset")
            self.assertEqual(ev_data["action"], "batch_sync")
            self.assertEqual(ev_data["applied_count"], 3)

            # Verify settings updated
            status, settings = self.request_json("GET", "/api/settings")
            self.assertEqual(status, 200)
            self.assertEqual(settings["monthly_budget"], 2_400_000)

            # Idempotent replay of the exact same create_tx & sms operations -> duplicate!
            status, res2 = self.request_json(
                "POST",
                "/api/sync/batch",
                {"operations": batch_ops[:2]},
            )
            self.assertEqual(status, 200)
            self.assertEqual(res2["applied_count"], 0)
            self.assertEqual([r["status"] for r in res2["results"]], ["duplicate", "duplicate"])
            self.assertEqual(res2["results"][0]["transaction"]["id"], created_tx_id)

            # Confirm still only 2 transactions in DB
            status, listed = self.request_json("GET", "/api/transactions")
            self.assertEqual(listed["total"], 2)

            # Batch update_tx + delete_tx + idempotent second delete_tx
            status, res3 = self.request_json(
                "POST",
                "/api/sync/batch",
                {
                    "operations": [
                        {
                            "op": "update_tx",
                            "client_id": "offline-upd-001",
                            "payload": {"id": created_tx_id, "memo": "동기화 수정 완료"},
                        },
                        {
                            "op": "delete_tx",
                            "client_id": "offline-del-001",
                            "payload": {"id": created_tx_id},
                        },
                        {
                            "op": "delete_tx",
                            "client_id": "offline-del-002",
                            "payload": {"id": created_tx_id},
                        },
                    ]
                },
            )
            self.assertEqual(status, 200)
            self.assertEqual([r["status"] for r in res3["results"]], ["applied", "applied", "duplicate"])
        finally:
            stop_flag.set()
            conn.close()
            t.join(timeout=2.0)


if __name__ == "__main__":
    unittest.main()
