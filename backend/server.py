"""Python 3.11 stdlib HTTP + SSE real-time server for the iPhone Card Ledger PWA."""

from __future__ import annotations

import base64
import datetime as dt
import email.parser
import email.policy
import hashlib
import hmac
import ipaddress
import json
import mimetypes
import os
import queue
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from backend import __version__
from backend.analytics import compute_analytics_summary
from backend.database import Database
from backend.ocr_service import extract_transactions_from_image, get_ocr_capabilities
from backend.sms_parser import (
    CARD_COMPANIES,
    CATEGORIES,
    SAMPLE_SMS_LIST,
    classify_category,
    classify_tax_special_type,
    detect_payment_method,
    parse_card_sms,
    parse_multi_card_sms,
)
from backend.tax_deduction import compute_tax_summary, simulate_tax_deduction
from backend.tax_policy import TaxPolicyStore

STATIC_MIME_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
}

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATIC_DIR = PROJECT_ROOT / "static"

SESSION_COOKIE_NAME = "cardglance_session"
SESSION_TTL_SECONDS = 30 * 24 * 60 * 60  # 30 days
MAX_LOGIN_FAILURES = 5
LOGIN_LOCKOUT_SECONDS = 60


def _create_session_token(secret: str, ttl: int = SESSION_TTL_SECONDS) -> str:
    exp_ts = int(time.time()) + ttl
    sig = hmac.new(secret.encode("utf-8"), str(exp_ts).encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{exp_ts}.{sig}"


def _verify_session_token(token: str, secret: str) -> bool:
    if not token or "." not in token:
        return False
    parts = token.split(".", 1)
    if len(parts) != 2:
        return False
    exp_str, sig = parts
    if not exp_str.isdigit() or not sig:
        return False
    if int(exp_str) <= int(time.time()):
        return False
    expected = hmac.new(secret.encode("utf-8"), exp_str.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def _is_public_host(host_header: str) -> bool:
    """Return True if host_header is a public (non-local, non-private-IP) domain/host."""
    clean = (host_header or "").strip()
    if not clean:
        return False
    parsed = urllib.parse.urlsplit(f"http://{clean}")
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        return False
    if hostname.endswith(".local"):
        return False
    try:
        ip_obj = ipaddress.ip_address(hostname)
        return not (ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_unspecified)
    except ValueError:
        # Domain name like my-ledger.onrender.com
        return "." in hostname


class LoginRateLimiter:
    """Per-IP brute-force protection for PIN login (5 failures -> 60s lockout)."""

    def __init__(
        self,
        max_failures: int = MAX_LOGIN_FAILURES,
        lockout_seconds: int = LOGIN_LOCKOUT_SECONDS,
    ) -> None:
        self.max_failures = max_failures
        self.lockout_seconds = lockout_seconds
        self._lock = threading.Lock()
        self._state: dict[str, tuple[int, float]] = {}

    def check_locked(self, client_ip: str) -> int:
        now = time.monotonic()
        with self._lock:
            fails, locked_until = self._state.get(client_ip, (0, 0.0))
            if locked_until > now:
                return max(1, int(round(locked_until - now)))
            if locked_until > 0.0 and locked_until <= now:
                self._state.pop(client_ip, None)
            return 0

    def record_failure(self, client_ip: str) -> int:
        now = time.monotonic()
        with self._lock:
            fails, locked_until = self._state.get(client_ip, (0, 0.0))
            if locked_until > now:
                return max(1, int(round(locked_until - now)))
            if locked_until > 0.0 and locked_until <= now:
                fails = 0
            fails += 1
            if fails >= self.max_failures:
                new_until = now + self.lockout_seconds
                self._state[client_ip] = (fails, new_until)
                return self.lockout_seconds
            self._state[client_ip] = (fails, 0.0)
            return 0

    def reset(self, client_ip: str) -> None:
        with self._lock:
            self._state.pop(client_ip, None)


def _parse_ipv4(ip_str: str) -> ipaddress.IPv4Address | None:
    try:
        return ipaddress.IPv4Address(ip_str.strip())
    except ValueError:
        return None


def _is_usable_lan_ipv4(addr: ipaddress.IPv4Address | None) -> bool:
    if addr is None:
        return False
    return not (addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast)


def _get_lan_ip_from_ifconfig() -> str | None:
    """Parse `ifconfig` output, preferring en0/en1 private IPv4 then any usable IPv4."""
    try:
        proc = subprocess.run(
            ["ifconfig"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        output = proc.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return None

    if not output:
        return None

    candidates: list[tuple[int, str]] = []
    current_iface = ""
    iface_re = re.compile(r"^([A-Za-z0-9._-]+):")
    inet_re = re.compile(r"\binet\s+(?:addr:)?(\d{1,3}(?:\.\d{1,3}){3})\b")

    for line in output.splitlines():
        iface_match = iface_re.match(line)
        if iface_match:
            current_iface = iface_match.group(1)
            continue

        inet_match = inet_re.search(line)
        if not inet_match:
            continue

        ip_str = inet_match.group(1)
        addr = _parse_ipv4(ip_str)
        if not _is_usable_lan_ipv4(addr):
            continue
        assert addr is not None

        if current_iface == "en0" and addr.is_private:
            priority = 0
        elif current_iface == "en1" and addr.is_private:
            priority = 1
        elif current_iface in ("en0", "en1"):
            priority = 2
        elif addr.is_private and current_iface.startswith(("en", "eth", "wlan")):
            priority = 3
        elif addr.is_private:
            priority = 4
        else:
            priority = 5

        candidates.append((priority, str(addr)))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def get_lan_ip() -> str:
    """Detect the local LAN IPv4 address for iPhone Wi-Fi access."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if _is_usable_lan_ipv4(_parse_ipv4(ip)):
                return ip
    except OSError:
        pass

    ifconfig_ip = _get_lan_ip_from_ifconfig()
    if ifconfig_ip:
        return ifconfig_ip

    try:
        hostname = socket.gethostname()
        fallback_ip: str | None = None
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            addr = _parse_ipv4(ip)
            if _is_usable_lan_ipv4(addr):
                assert addr is not None
                if addr.is_private:
                    return str(addr)
                if fallback_ip is None:
                    fallback_ip = str(addr)
        if fallback_ip:
            return fallback_ip
    except OSError:
        pass

    return "127.0.0.1"


class SSEBroker:
    """Thread-safe Server-Sent Events pub/sub broker."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue[tuple[str, str] | None]] = set()
        self._closed = False

    def subscribe(self) -> queue.Queue[tuple[str, str] | None]:
        q: queue.Queue[tuple[str, str] | None] = queue.Queue(maxsize=100)
        with self._lock:
            if self._closed:
                q.put_nowait(None)
            else:
                self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[tuple[str, str] | None]) -> None:
        with self._lock:
            self._subscribers.discard(q)

    def broadcast(self, event_type: str, data: dict[str, Any]) -> None:
        payload = json.dumps(data, ensure_ascii=False)
        with self._lock:
            subscribers = list(self._subscribers)
        for q in subscribers:
            try:
                q.put_nowait((event_type, payload))
            except queue.Full:
                # Drop oldest message so slow clients never block broadcasters.
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    q.put_nowait((event_type, payload))
                except queue.Full:
                    pass

    def close_all(self) -> None:
        with self._lock:
            self._closed = True
            subscribers = list(self._subscribers)
            self._subscribers.clear()
        for q in subscribers:
            try:
                q.put_nowait(None)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(None)
                except (queue.Empty, queue.Full):
                    pass

    @property
    def client_count(self) -> int:
        with self._lock:
            return len(self._subscribers)


class LedgerHTTPServer(ThreadingHTTPServer):
    """Threading HTTP server carrying shared DB, SSE broker, and config."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        db: Database,
        static_dir: Path | str = DEFAULT_STATIC_DIR,
        quiet: bool = False,
        policy_path: Path | str | None = None,
    ) -> None:
        self.db = db
        self.static_dir = Path(static_dir).resolve()
        self.broker = SSEBroker()
        self.policy_store = TaxPolicyStore(
            policy_path if policy_path is not None else (db.db_path.parent / "tax_policies.json"),
            db=db,
        )
        self.tax_policies = self.policy_store
        self.login_limiter = LoginRateLimiter()
        self.started_at = time.monotonic()
        self._lan_ip_lock = threading.Lock()
        self._lan_ip_override: str | None = None
        self._lan_ip_cache: str = get_lan_ip()
        self._lan_ip_ts: float = time.monotonic()
        self.quiet = quiet
        super().__init__(server_address, LedgerRequestHandler)

    def get_current_lan_ip(self, force: bool = False) -> str:
        """Return LAN IP with a 10-second TTL cache so Wi-Fi IP changes refresh automatically."""
        with self._lan_ip_lock:
            if self._lan_ip_override is not None:
                return self._lan_ip_override
            now = time.monotonic()
            if force or (now - self._lan_ip_ts) >= 10.0:
                self._lan_ip_cache = get_lan_ip()
                self._lan_ip_ts = now
            return self._lan_ip_cache

    @property
    def lan_ip(self) -> str:
        return self.get_current_lan_ip()

    @lan_ip.setter
    def lan_ip(self, value: str | None) -> None:
        with self._lan_ip_lock:
            self._lan_ip_override = value

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Silently suppress benign client disconnect/reset errors (e.g. Safari keep-alive drops)."""
        exc = sys.exc_info()[1]
        if isinstance(
            exc,
            (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError, socket.timeout),
        ):
            return
        super().handle_error(request, client_address)

    def shutdown(self) -> None:
        self.broker.close_all()
        super().shutdown()

    def server_close(self) -> None:
        self.broker.close_all()
        super().server_close()


def _parse_optional_int(params: dict[str, list[str]], key: str) -> int | None:
    vals = params.get(key)
    if not vals or not vals[0].strip():
        return None
    try:
        return int(vals[0].strip())
    except ValueError:
        return None


def _parse_optional_str(params: dict[str, list[str]], key: str) -> str | None:
    vals = params.get(key)
    if not vals:
        return None
    val = vals[0].strip()
    return val if val else None


class LedgerRequestHandler(BaseHTTPRequestHandler):
    """HTTP/1.1 request handler for REST API, SSE stream, and PWA static files."""

    protocol_version = "HTTP/1.1"
    server: LedgerHTTPServer  # type: ignore[assignment]

    def setup(self) -> None:
        super().setup()
        if hasattr(self.connection, "settimeout"):
            self.connection.settimeout(30.0)

    def handle(self) -> None:
        try:
            super().handle()
        except (
            ConnectionResetError,
            BrokenPipeError,
            ConnectionAbortedError,
            TimeoutError,
            socket.timeout,
            OSError,
        ):
            self.close_connection = True

    def finish(self) -> None:
        try:
            super().finish()
        except (
            ConnectionResetError,
            BrokenPipeError,
            ConnectionAbortedError,
            TimeoutError,
            socket.timeout,
            OSError,
        ):
            pass

    def _get_server_lan_ip(self) -> str:
        fn = getattr(self.server, "get_current_lan_ip", None)
        if callable(fn):
            return str(fn())
        return str(getattr(self.server, "lan_ip", "127.0.0.1"))

    def _get_client_ip(self) -> str:
        fwd_for = (self.headers.get("X-Forwarded-For") or "").strip()
        if fwd_for:
            first = fwd_for.split(",", 1)[0].strip()
            if first:
                return first
        return str(self.client_address[0]) if self.client_address else "127.0.0.1"

    def _is_https_request(self) -> bool:
        fwd_proto = (self.headers.get("X-Forwarded-Proto") or "").split(",", 1)[0].strip().lower()
        if fwd_proto == "https":
            return True
        for env_key in ("PUBLIC_BASE_URL", "RENDER_EXTERNAL_URL"):
            val = (os.environ.get(env_key) or "").strip().lower()
            if val.startswith("https://"):
                return True
        return False

    def _get_public_base_url(self) -> tuple[str, bool]:
        """Detect public HTTPS/cloud URL via env vars or reverse-proxy headers, falling back to LAN IP."""
        for env_key in ("PUBLIC_BASE_URL", "RENDER_EXTERNAL_URL"):
            env_url = (os.environ.get(env_key) or "").strip().rstrip("/")
            if env_url:
                return env_url, True

        fwd_proto = (self.headers.get("X-Forwarded-Proto") or "").split(",", 1)[0].strip().lower()
        fwd_host = (self.headers.get("X-Forwarded-Host") or "").split(",", 1)[0].strip()
        host_header = fwd_host or (self.headers.get("Host") or "").strip()

        if host_header and (fwd_proto == "https" or _is_public_host(host_header)):
            proto = fwd_proto if fwd_proto in ("http", "https") else "https"
            return f"{proto}://{host_header}", True

        port = self.server.server_address[1]
        lan_ip = self._get_server_lan_ip()
        webhook_netloc = f"{lan_ip}:{port}"
        if lan_ip == "127.0.0.1" and host_header:
            parsed_host = urllib.parse.urlsplit(f"http://{host_header}")
            req_host = (parsed_host.hostname or "").strip().lower()
            if req_host and req_host not in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
                webhook_netloc = host_header if parsed_host.port else f"{req_host}:{port}"

        is_cloud_env = bool(
            os.environ.get("RENDER") or (os.environ.get("APP_ENV") or "").strip().lower() == "cloud"
        )
        return f"http://{webhook_netloc}", is_cloud_env

    def _build_session_cookie_header(self, token: str | None, max_age: int) -> str:
        val = token if token is not None else ""
        parts = [
            f"{SESSION_COOKIE_NAME}={val}",
            "Path=/",
            "HttpOnly",
            "SameSite=Lax",
            f"Max-Age={max_age}",
        ]
        if self._is_https_request():
            parts.append("Secure")
        return "; ".join(parts)

    def _is_authenticated(self) -> bool:
        if not self.server.db.is_pin_enabled():
            return True
        cookie_hdr = self.headers.get("Cookie") or ""
        if not cookie_hdr:
            return False
        jar = SimpleCookie()
        try:
            jar.load(cookie_hdr)
        except Exception:
            return False
        morsel = jar.get(SESSION_COOKIE_NAME)
        if not morsel or not morsel.value:
            return False
        return _verify_session_token(morsel.value, self.server.db.get_session_secret())

    def _require_auth(self, method: str, path: str) -> bool:
        """Enforce PIN auth gate on all protected /api/* routes."""
        if not path.startswith("/api/"):
            return True
        m = method.upper()
        if m in ("GET", "HEAD") and path in ("/api/health", "/api/auth/status"):
            return True
        if m == "POST" and path in ("/api/auth/login", "/api/auth/logout", "/api/sms"):
            return True
        if self._is_authenticated():
            return True
        self._send_json(
            HTTPStatus.UNAUTHORIZED,
            {
                "ok": False,
                "auth_required": True,
                "error": "PIN 잠금을 해제해 주세요.",
            },
        )
        return False

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if not self.server.quiet:
            super().log_message(format, *args)

    # ------------------------------------------------------------------
    # Response helpers
    # ------------------------------------------------------------------
    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Access-Control-Allow-Origin", "*")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _read_body_bytes(self, max_bytes: int = 2 * 1024 * 1024) -> bytes:
        length_header = self.headers.get("Content-Length")
        if not length_header:
            return b""
        try:
            length = int(length_header)
        except ValueError:
            return b""
        if length <= 0:
            return b""
        if length > max_bytes:
            raise ValueError("요청 본문이 너무 큽니다.")
        return self.rfile.read(length)

    def _read_json_body(self, max_bytes: int = 2 * 1024 * 1024) -> dict[str, Any]:
        raw = self._read_body_bytes(max_bytes=max_bytes)
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"유효하지 않은 JSON 형식입니다: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("JSON 객체 형식이 필요합니다.")
        return data

    def _extract_sms_payload(self, query_params: dict[str, list[str]]) -> tuple[str, str, str | None]:
        """Extract (text, sender, received_at) from JSON, form-urlencoded, or text/plain."""
        raw = self._read_body_bytes()
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        body_str = raw.decode("utf-8", errors="replace")

        text = ""
        sender = self.headers.get("X-SMS-Sender", "") or (_parse_optional_str(query_params, "sender") or "")
        received_at = _parse_optional_str(query_params, "received_at")

        if content_type == "application/json":
            if body_str.strip():
                try:
                    data = json.loads(body_str)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"유효하지 않은 JSON 본문입니다: {exc}") from exc
                if isinstance(data, dict):
                    for key in ("text", "message", "body", "sms"):
                        val = data.get(key)
                        if isinstance(val, str) and val.strip():
                            text = val
                            break
                    if not text:
                        # Fall back to empty string even if key existed as empty
                        for key in ("text", "message", "body", "sms"):
                            if key in data and data[key] is not None:
                                text = str(data[key])
                                break
                    if data.get("sender") is not None:
                        sender = str(data["sender"])
                    if data.get("received_at") is not None:
                        received_at = str(data["received_at"])
                elif isinstance(data, str):
                    text = data
        elif content_type == "application/x-www-form-urlencoded":
            form = urllib.parse.parse_qs(body_str, keep_blank_values=True)
            for key in ("text", "message", "body", "sms"):
                vals = form.get(key)
                if vals and vals[0].strip():
                    text = vals[0]
                    break
            if form.get("sender"):
                sender = form["sender"][0]
            if form.get("received_at"):
                received_at = form["received_at"][0]
        else:
            # text/plain or unspecified: accept raw SMS body directly, or JSON dict if sent without JSON header.
            stripped = body_str.strip()
            if stripped.startswith("{") and stripped.endswith("}"):
                try:
                    data = json.loads(stripped)
                    if isinstance(data, dict) and any(k in data for k in ("text", "message", "body", "sms")):
                        for key in ("text", "message", "body", "sms"):
                            val = data.get(key)
                            if isinstance(val, str) and val.strip():
                                text = val
                                break
                        if data.get("sender") is not None:
                            sender = str(data["sender"])
                        if data.get("received_at") is not None:
                            received_at = str(data["received_at"])
                    else:
                        text = body_str
                except json.JSONDecodeError:
                    text = body_str
            else:
                text = body_str

        return text, sender, received_at

    # ------------------------------------------------------------------
    # HTTP Methods
    # ------------------------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key, Authorization")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query)

        if path == "/api/health":
            self._handle_health()
            return

        if path == "/api/auth/status":
            self._handle_auth_status()
            return

        if not self._require_auth("GET", path):
            return

        if path == "/api/meta":
            self._handle_meta()
            return

        if path == "/api/events":
            self._handle_sse()
            return

        if path == "/api/transactions":
            self._handle_list_transactions(params)
            return

        if path.startswith("/api/transactions/"):
            tx_id = self._parse_tx_id(path)
            if tx_id is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "유효하지 않은 거래 ID입니다."})
                return
            tx = self.server.db.get_transaction(tx_id)
            if not tx:
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "거래 내역을 찾을 수 없습니다."})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "transaction": tx})
            return

        if path == "/api/analytics/summary":
            self._handle_analytics_summary(params)
            return

        if path == "/api/tax/summary":
            self._handle_tax_summary(params)
            return

        if path == "/api/tax/policies":
            self._handle_list_tax_policies()
            return

        if path.startswith("/api/tax/policy/"):
            tax_year = self._parse_tax_policy_year(path)
            if tax_year is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "유효하지 않은 정책 연도입니다."})
                return
            policy = self.server.policy_store.get_policy(tax_year)
            self._send_json(HTTPStatus.OK, {"ok": True, "policy": policy})
            return

        if path == "/api/settings":
            self._send_json(HTTPStatus.OK, self.server.db.get_settings())
            return

        if path.startswith("/api/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "존재하지 않는 API 경로입니다."})
            return

        self._serve_static(path)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query)

        try:
            if path == "/api/auth/login":
                self._handle_auth_login()
                return

            if path == "/api/auth/logout":
                self._handle_auth_logout()
                return

            if path == "/api/sms":
                self._handle_sms_webhook(params)
                return

            if not self._require_auth("POST", path):
                return

            if path == "/api/auth/pin":
                self._handle_auth_pin()
                return

            if path == "/api/sms/preview":
                self._handle_sms_preview(params)
                return

            if path == "/api/sms/ocr":
                self._handle_sms_ocr(params)
                return

            if path == "/api/sms/parse-multi":
                self._handle_sms_parse_multi()
                return

            if path == "/api/transactions":
                self._handle_create_transaction()
                return

            if path == "/api/demo/load":
                self._handle_demo_load()
                return

            if path == "/api/demo/clear":
                self._handle_demo_clear(params)
                return

            if path == "/api/sync/batch":
                self._handle_sync_batch()
                return

            if path == "/api/tax/simulate":
                self._handle_tax_simulate()
                return

            if path == "/api/tax/policy/sync":
                self._handle_sync_tax_policy()
                return

            if path.startswith("/api/tax/policy/") and path.endswith("/reset"):
                tax_year = self._parse_tax_policy_reset_year(path)
                if tax_year is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "유효하지 않은 정책 연도입니다."})
                    return
                self._handle_reset_tax_policy(tax_year)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "존재하지 않는 API 경로입니다."})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        except Exception as exc:  # pragma: no cover
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": f"서버 오류: {exc}"})

    def do_PATCH(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        if not self._require_auth("PATCH", path):
            return

        try:
            if path == "/api/settings":
                self._handle_update_settings()
                return

            if path.startswith("/api/tax/policy/"):
                tax_year = self._parse_tax_policy_year(path)
                if tax_year is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "유효하지 않은 정책 연도입니다."})
                    return
                self._handle_update_tax_policy(tax_year)
                return

            if path.startswith("/api/transactions/"):
                tx_id = self._parse_tx_id(path)
                if tx_id is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "유효하지 않은 거래 ID입니다."})
                    return
                self._handle_update_transaction(tx_id)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "존재하지 않는 API 경로입니다."})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        except Exception as exc:  # pragma: no cover
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": f"서버 오류: {exc}"})

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        if not self._require_auth("DELETE", path):
            return

        if path.startswith("/api/transactions/"):
            tx_id = self._parse_tx_id(path)
            if tx_id is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "유효하지 않은 거래 ID입니다."})
                return
            deleted = self.server.db.delete_transaction(tx_id)
            if not deleted:
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "삭제할 거래 내역을 찾을 수 없습니다."})
                return
            self.server.broker.broadcast("transaction_deleted", {"deleted_id": tx_id})
            self._send_json(HTTPStatus.OK, {"ok": True, "deleted_id": tx_id})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "존재하지 않는 API 경로입니다."})

    # ------------------------------------------------------------------
    # Route Handlers
    # ------------------------------------------------------------------
    @staticmethod
    def _parse_tx_id(path: str) -> int | None:
        parts = path.strip("/").split("/")
        if len(parts) != 3:
            return None
        try:
            return int(parts[2])
        except ValueError:
            return None

    @staticmethod
    def _parse_tax_policy_year(path: str) -> int | None:
        parts = path.strip("/").split("/")
        if len(parts) != 4 or parts[:3] != ["api", "tax", "policy"]:
            return None
        try:
            year = int(parts[3])
            return year if 2000 <= year <= 2100 else None
        except ValueError:
            return None

    @staticmethod
    def _parse_tax_policy_reset_year(path: str) -> int | None:
        parts = path.strip("/").split("/")
        if len(parts) != 5 or parts[:3] != ["api", "tax", "policy"] or parts[4] != "reset":
            return None
        try:
            year = int(parts[3])
            return year if 2000 <= year <= 2100 else None
        except ValueError:
            return None

    def _handle_health(self) -> None:
        started_at = getattr(self.server, "started_at", None)
        uptime_sec = int(max(0.0, time.monotonic() - started_at)) if started_at is not None else 0
        lan_ip = self._get_server_lan_ip()
        port = self.server.server_address[1]
        _, is_cloud = self._get_public_base_url()
        storage_backend = getattr(self.server.db, "storage_backend", "sqlite")
        persistent_db = storage_backend == "postgresql" or not is_cloud
        self._send_json(
            HTTPStatus.OK,
            {
                "status": "ok",
                "version": __version__,
                "uptime_sec": uptime_sec,
                "lan_ip": lan_ip,
                "port": port,
                "pid": os.getpid(),
                "storage_backend": storage_backend,
                "persistent_db": persistent_db,
                "timestamp": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            },
        )

    def _handle_auth_status(self) -> None:
        pin_enabled = self.server.db.is_pin_enabled()
        pin_length = self.server.db.get_pin_length()
        authenticated = self._is_authenticated()
        _, is_cloud = self._get_public_base_url()
        self._send_json(
            HTTPStatus.OK,
            {
                "pin_enabled": pin_enabled,
                "pin_length": pin_length,
                "authenticated": authenticated,
                "is_cloud": is_cloud,
            },
        )

    def _handle_auth_login(self) -> None:
        limiter = getattr(self.server, "login_limiter", None)
        client_ip = self._get_client_ip()
        if limiter is not None:
            retry_after = limiter.check_locked(client_ip)
            if retry_after > 0:
                self._send_json(
                    HTTPStatus.TOO_MANY_REQUESTS,
                    {
                        "ok": False,
                        "error": f"비밀번호를 5회 틀렸습니다. {retry_after}초 후 다시 시도하세요.",
                        "retry_after": retry_after,
                    },
                )
                return

        if not self.server.db.is_pin_enabled():
            self._send_json(HTTPStatus.OK, {"ok": True, "authenticated": True})
            return

        body = self._read_json_body()
        pin = str(body.get("pin") or "").strip()
        if not self.server.db.verify_pin(pin):
            if limiter is not None:
                lock_sec = limiter.record_failure(client_ip)
                if lock_sec > 0:
                    self._send_json(
                        HTTPStatus.TOO_MANY_REQUESTS,
                        {
                            "ok": False,
                            "error": f"비밀번호를 5회 틀렸습니다. {lock_sec}초 후 다시 시도하세요.",
                            "retry_after": lock_sec,
                        },
                    )
                    return
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"ok": False, "error": "PIN 비밀번호가 올바르지 않습니다."},
            )
            return

        if limiter is not None:
            limiter.reset(client_ip)

        token = _create_session_token(self.server.db.get_session_secret())
        cookie = self._build_session_cookie_header(token, SESSION_TTL_SECONDS)
        self._send_json(
            HTTPStatus.OK,
            {"ok": True, "authenticated": True},
            extra_headers={"Set-Cookie": cookie},
        )

    def _handle_auth_logout(self) -> None:
        cookie = self._build_session_cookie_header(None, 0)
        self._send_json(
            HTTPStatus.OK,
            {"ok": True},
            extra_headers={"Set-Cookie": cookie},
        )

    def _handle_auth_pin(self) -> None:
        body = self._read_json_body()
        if self.server.db.is_pin_enabled():
            current_pin = str(body.get("current_pin") or "").strip()
            if not self.server.db.verify_pin(current_pin):
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"ok": False, "error": "현재 PIN 비밀번호가 올바르지 않습니다."},
                )
                return

        if bool(body.get("disable")):
            self.server.db.disable_pin()
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "pin_enabled": False, "pin_length": 4},
            )
            return

        new_pin = str(body.get("new_pin") or "").strip()
        self.server.db.set_pin(new_pin)
        token = _create_session_token(self.server.db.get_session_secret())
        cookie = self._build_session_cookie_header(token, SESSION_TTL_SECONDS)
        self._send_json(
            HTTPStatus.OK,
            {"ok": True, "pin_enabled": True, "pin_length": len(new_pin)},
            extra_headers={"Set-Cookie": cookie},
        )

    def _handle_meta(self) -> None:
        settings = self.server.db.get_settings()
        stats = self.server.db.get_meta_stats()
        base_url, is_cloud = self._get_public_base_url()
        webhook_url_local = f"{base_url}/api/sms"
        gemini_key = self.server.db.get_gemini_api_key()
        ocr_caps = get_ocr_capabilities(self.server.db.db_path.parent, gemini_api_key=gemini_key)
        storage_backend = getattr(self.server.db, "storage_backend", "sqlite")
        persistent_db = storage_backend == "postgresql" or not is_cloud
        self._send_json(
            HTTPStatus.OK,
            {
                "categories": list(CATEGORIES),
                "card_companies": list(CARD_COMPANIES),
                "available_years": stats["available_years"],
                "public_base_url": base_url,
                "is_cloud": is_cloud,
                "storage_backend": storage_backend,
                "persistent_db": persistent_db,
                "webhook_url_local": webhook_url_local,
                "webhook_token": settings["webhook_token"],
                "require_token": settings["require_token"],
                "monthly_budget": settings["monthly_budget"],
                "annual_salary": settings["annual_salary"],
                "children_count": settings["children_count"],
                "cash_receipt_extra": settings["cash_receipt_extra"],
                "policy_feed_url": settings["policy_feed_url"],
                "pin_enabled": settings["pin_enabled"],
                "pin_length": settings["pin_length"],
                "gemini_ocr_enabled": settings["gemini_ocr_enabled"],
                "ocr_available": ocr_caps["available"],
                "ocr_engine": ocr_caps["engine"],
                "demo_mode": stats["demo_mode"],
                "demo_count": stats["demo_count"],
                "total_count": stats["total_count"],
                "sample_sms": list(SAMPLE_SMS_LIST),
            },
        )

    def _verify_webhook_token(self, params: dict[str, list[str]]) -> bool:
        settings = self.server.db.get_settings()
        if not settings["require_token"]:
            return True
        expected = settings["webhook_token"]
        provided = self.headers.get("X-API-Key") or _parse_optional_str(params, "token")
        if not provided:
            auth = self.headers.get("Authorization", "")
            if auth.lower().startswith("bearer "):
                provided = auth[7:].strip()
        if not provided:
            return False
        return secrets.compare_digest(provided, expected)

    def _handle_sms_webhook(self, params: dict[str, list[str]]) -> None:
        if not self._verify_webhook_token(params):
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"ok": False, "error": "유효하지 않은 API 토큰입니다."},
            )
            return

        text, sender, received_at = self._extract_sms_payload(params)
        parsed = parse_card_sms(text, sender=sender, received_at=received_at)

        if not parsed.get("parsed"):
            self._send_json(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                {
                    "ok": False,
                    "error": parsed.get("error") or "카드 승인 문자를 인식하지 못했습니다.",
                    "parsed": parsed,
                },
            )
            return

        tx_data = {
            "card_company": parsed["card_company"],
            "card_last4": parsed.get("card_last4"),
            "amount": parsed["amount"],
            "raw_amount": parsed["raw_amount"],
            "currency": parsed.get("currency") or "KRW",
            "merchant": parsed["merchant"],
            "category": parsed["category"],
            "tx_type": parsed["tx_type"],
            "installment_months": parsed.get("installment_months", 0),
            "accumulated_amount": parsed.get("accumulated_amount"),
            "tx_datetime": parsed["tx_datetime"],
            "memo": str(parsed.get("memo") or ""),
            "raw_sms": parsed.get("raw_sms", text),
            "sender": parsed.get("sender", sender),
            "dedup_hash": parsed.get("dedup_hash"),
            "payment_method": parsed.get("payment_method", "credit"),
            "tax_special_type": parsed.get("tax_special_type", "none"),
            "is_demo": 0,
        }

        tx, is_duplicate = self.server.db.create_transaction(tx_data)
        if is_duplicate:
            self._send_json(
                HTTPStatus.OK,
                {"ok": True, "duplicate": True, "transaction": tx},
            )
            return

        self.server.broker.broadcast("transaction_created", {"transaction": tx})
        self._send_json(
            HTTPStatus.CREATED,
            {"ok": True, "duplicate": False, "transaction": tx},
        )

    def _handle_sms_preview(self, params: dict[str, list[str]]) -> None:
        text, sender, received_at = self._extract_sms_payload(params)
        parsed = parse_card_sms(text, sender=sender, received_at=received_at)
        self._send_json(
            HTTPStatus.OK,
            {"ok": bool(parsed.get("parsed")), "parsed": parsed},
        )

    @staticmethod
    def _decode_base64_image(raw_b64: str, fallback_mime: str = "") -> tuple[bytes, str]:
        text = str(raw_b64 or "").strip()
        mime = fallback_mime
        if text.startswith("data:") and "," in text:
            header, text = text.split(",", 1)
            if ";" in header:
                mime_part = header[5:].split(";", 1)[0].strip()
                if mime_part:
                    mime = mime_part
        if not text:
            raise ValueError("이미지 base64 데이터가 비어 있습니다.")
        try:
            decoded = base64.b64decode(text, validate=False)
        except Exception as exc:
            raise ValueError(f"유효하지 않은 base64 이미지 데이터입니다: {exc}") from exc
        if not decoded:
            raise ValueError("디코딩된 이미지 데이터가 비어 있습니다.")
        return decoded, mime

    def _extract_ocr_request(
        self,
        params: dict[str, list[str]],
    ) -> tuple[list[tuple[str, bytes, str]], bool, str | None, str, bool]:
        """Parse JSON base64 or multipart/form-data OCR upload (up to 20 MB, max 10 images)."""
        max_ocr_bytes = 20 * 1024 * 1024
        content_type_full = self.headers.get("Content-Type") or ""
        content_type = content_type_full.split(";", 1)[0].strip().lower()

        auto_save = True
        auto_save_q = _parse_optional_str(params, "auto_save")
        if auto_save_q is not None:
            auto_save = auto_save_q.lower() not in ("false", "0", "no")
        received_at = _parse_optional_str(params, "received_at")
        source_hint = (_parse_optional_str(params, "source_hint") or "").strip().lower()
        include_eeum_cash_opt: bool | None = None
        inc_q = _parse_optional_str(params, "include_eeum_cash")
        if inc_q is not None:
            include_eeum_cash_opt = inc_q.lower() in ("true", "1", "yes")

        images: list[tuple[str, bytes, str]] = []

        if content_type == "multipart/form-data":
            raw_body = self._read_body_bytes(max_bytes=max_ocr_bytes)
            mime_wire = (
                f"Content-Type: {content_type_full}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1")
                + raw_body
            )
            msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(mime_wire)
            if not msg.is_multipart():
                raise ValueError("유효하지 않은 multipart/form-data 요청입니다.")

            img_idx = 0
            for part in msg.iter_parts():
                name = (part.get_param("name", header="content-disposition") or "").strip().lower()
                filename = part.get_filename()
                part_ct = (part.get_content_type() or "").lower()
                payload = part.get_payload(decode=True) or b""

                if filename or part_ct.startswith("image/"):
                    if not payload:
                        continue
                    img_idx += 1
                    safe_name = filename or f"image_{img_idx}.png"
                    images.append((safe_name, payload, part_ct))
                elif name == "auto_save":
                    val = payload.decode("utf-8", errors="replace").strip().lower()
                    if val:
                        auto_save = val not in ("false", "0", "no")
                elif name == "received_at":
                    val = payload.decode("utf-8", errors="replace").strip()
                    if val:
                        received_at = val
                elif name == "source_hint":
                    val = payload.decode("utf-8", errors="replace").strip().lower()
                    if val:
                        source_hint = val
                elif name == "include_eeum_cash":
                    val = payload.decode("utf-8", errors="replace").strip().lower()
                    if val:
                        include_eeum_cash_opt = val in ("true", "1", "yes")
        else:
            body = self._read_json_body(max_bytes=max_ocr_bytes)
            if "auto_save" in body and body["auto_save"] is not None:
                val = body["auto_save"]
                if isinstance(val, str):
                    auto_save = val.strip().lower() not in ("false", "0", "no")
                else:
                    auto_save = bool(val)
            if body.get("received_at"):
                received_at = str(body["received_at"]).strip()
            if body.get("source_hint"):
                source_hint = str(body["source_hint"]).strip().lower()
            if "include_eeum_cash" in body and body["include_eeum_cash"] is not None:
                val = body["include_eeum_cash"]
                if isinstance(val, str):
                    include_eeum_cash_opt = val.strip().lower() in ("true", "1", "yes")
                else:
                    include_eeum_cash_opt = bool(val)

            raw_list = body.get("images")
            if isinstance(raw_list, list):
                for idx, item in enumerate(raw_list, start=1):
                    if not isinstance(item, dict):
                        raise ValueError(f"images[{idx - 1}]는 객체여야 합니다.")
                    b64_str = item.get("data_base64") or item.get("data") or item.get("base64")
                    if not b64_str:
                        raise ValueError(f"images[{idx - 1}]에 data_base64가 필요합니다.")
                    fname = str(item.get("filename") or f"image_{idx}.png")
                    mime = str(item.get("mime_type") or "")
                    img_bytes, resolved_mime = self._decode_base64_image(str(b64_str), mime)
                    images.append((fname, img_bytes, resolved_mime))
            elif body.get("data_base64") or body.get("data") or body.get("base64"):
                b64_str = body.get("data_base64") or body.get("data") or body.get("base64")
                fname = str(body.get("filename") or "image_1.png")
                mime = str(body.get("mime_type") or "")
                img_bytes, resolved_mime = self._decode_base64_image(str(b64_str), mime)
                images.append((fname, img_bytes, resolved_mime))

        if not images:
            raise ValueError("업로드할 이미지 파일이 없습니다.")
        if len(images) > 10:
            raise ValueError("한 번에 최대 10장의 이미지만 업로드할 수 있습니다.")

        include_eeum_cash = (
            include_eeum_cash_opt
            if include_eeum_cash_opt is not None
            else (source_hint == "incheon_eeum" and not auto_save)
        )
        return images, auto_save, received_at, source_hint, include_eeum_cash

    def _handle_sms_ocr(self, params: dict[str, list[str]]) -> None:
        images, auto_save, received_at, source_hint, include_eeum_cash = self._extract_ocr_request(params)
        data_dir = self.server.db.db_path.parent
        gemini_key = self.server.db.get_gemini_api_key()

        raw_texts: list[dict[str, Any]] = []
        result_items: list[dict[str, Any]] = []
        ocr_errors: list[str] = []
        ocr_warnings: list[str] = []
        engine_used = "none"
        created_count = 0
        duplicate_count = 0
        usage_count = 0
        cash_count = 0
        created_txs: list[dict[str, Any]] = []
        seen_hashes_preview: set[str] = set()

        for filename, img_bytes, mime_type in images:
            ocr_res = extract_transactions_from_image(
                img_bytes,
                filename=filename,
                mime_type=mime_type,
                received_at=received_at,
                data_dir=data_dir,
                gemini_api_key=gemini_key,
                source_hint=source_hint,
                include_eeum_cash=include_eeum_cash,
            )
            if ocr_res.get("warning"):
                ocr_warnings.append(str(ocr_res["warning"]))
            if not ocr_res.get("ok"):
                err_text = str(ocr_res.get("error") or "OCR 처리 실패")
                ocr_errors.append(f"{filename}: {err_text}")
                raw_texts.append({"filename": filename, "text": "", "count": 0, "error": err_text})
                continue

            if engine_used == "none" and ocr_res.get("engine"):
                engine_used = str(ocr_res["engine"])

            parsed_list = list(ocr_res.get("items") or [])
            raw_texts.append(
                {
                    "filename": filename,
                    "text": str(ocr_res.get("raw_text") or ""),
                    "count": len(parsed_list),
                }
            )

            for parsed in parsed_list:
                eeum_kind = str(parsed.get("eeum_kind") or "usage")
                if eeum_kind == "cash":
                    cash_count += 1
                else:
                    usage_count += 1

                if auto_save:
                    if eeum_kind == "cash":
                        result_items.append(
                            {
                                "filename": filename,
                                "status": "skipped_cash",
                                "eeum_kind": "cash",
                                "parsed": parsed,
                                "transaction": None,
                            }
                        )
                        continue
                    tx_data = {
                        "card_company": parsed["card_company"],
                        "card_last4": parsed.get("card_last4"),
                        "amount": parsed["amount"],
                        "raw_amount": parsed["raw_amount"],
                        "currency": parsed.get("currency") or "KRW",
                        "merchant": parsed["merchant"],
                        "category": parsed["category"],
                        "tx_type": parsed["tx_type"],
                        "installment_months": parsed.get("installment_months", 0),
                        "accumulated_amount": parsed.get("accumulated_amount"),
                        "tx_datetime": parsed["tx_datetime"],
                        "memo": str(parsed.get("memo") or ""),
                        "raw_sms": parsed.get("raw_sms", ""),
                        "sender": parsed.get("sender", ""),
                        "dedup_hash": parsed.get("dedup_hash"),
                        "payment_method": parsed.get("payment_method", "credit"),
                        "tax_special_type": parsed.get("tax_special_type", "none"),
                        "is_demo": 0,
                    }
                    tx, is_dup = self.server.db.create_transaction(tx_data)
                    if is_dup:
                        duplicate_count += 1
                        result_items.append(
                            {
                                "filename": filename,
                                "status": "duplicate",
                                "eeum_kind": eeum_kind,
                                "parsed": parsed,
                                "transaction": tx,
                            }
                        )
                    else:
                        created_count += 1
                        created_txs.append(tx)
                        result_items.append(
                            {
                                "filename": filename,
                                "status": "created",
                                "eeum_kind": eeum_kind,
                                "parsed": parsed,
                                "transaction": tx,
                            }
                        )
                else:
                    dhash = str(parsed.get("dedup_hash") or "")
                    existing = self.server.db.get_by_dedup_hash(dhash) if dhash else None
                    if existing is not None or (dhash and dhash in seen_hashes_preview):
                        duplicate_count += 1
                        result_items.append(
                            {
                                "filename": filename,
                                "status": "duplicate",
                                "eeum_kind": eeum_kind,
                                "parsed": parsed,
                                "transaction": existing,
                            }
                        )
                    else:
                        if dhash:
                            seen_hashes_preview.add(dhash)
                        result_items.append(
                            {
                                "filename": filename,
                                "status": "ready",
                                "eeum_kind": eeum_kind,
                                "parsed": parsed,
                                "transaction": None,
                            }
                        )

        combined_warning = " / ".join(dict.fromkeys(ocr_warnings)) if ocr_warnings else None

        if ocr_errors and len(ocr_errors) == len(images):
            self._send_json(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                {
                    "ok": False,
                    "engine": engine_used,
                    "auto_save": auto_save,
                    "image_count": len(images),
                    "detected_count": 0,
                    "usage_count": 0,
                    "cash_count": 0,
                    "created_count": 0,
                    "duplicate_count": 0,
                    "raw_texts": raw_texts,
                    "items": [],
                    "error": "; ".join(ocr_errors),
                    "warning": combined_warning,
                },
            )
            return

        if auto_save and created_count > 0:
            if created_count == 1:
                self.server.broker.broadcast("transaction_created", {"transaction": created_txs[0]})
            else:
                self.server.broker.broadcast(
                    "data_reset",
                    {"action": "ocr_upload", "created_count": created_count},
                )

        payload: dict[str, Any] = {
            "ok": True,
            "engine": engine_used,
            "auto_save": auto_save,
            "image_count": len(images),
            "detected_count": len(result_items),
            "usage_count": usage_count,
            "cash_count": cash_count,
            "created_count": created_count,
            "duplicate_count": duplicate_count,
            "raw_texts": raw_texts,
            "items": result_items,
            "warning": combined_warning,
        }
        if ocr_errors:
            payload["warnings"] = ocr_errors
        self._send_json(HTTPStatus.OK, payload)

    @staticmethod
    def _parse_delimited_fallback_lines(
        text: str,
        received_at: str | None = None,
    ) -> list[dict[str, Any]]:
        """Parse simple CSV/TSV/pipe/space-separated user-typed lines (e.g. '2026-12-31, 스타벅스, 6500, 신한카드')."""
        if not text or not text.strip():
            return []

        ref_dt = dt.datetime.now()
        if received_at:
            try:
                ref_dt = dt.datetime.fromisoformat(str(received_at).strip().replace(" ", "T").rstrip("Z"))
            except ValueError:
                pass

        issuer_keywords: list[tuple[str, str]] = [
            ("신한", "신한카드"),
            ("삼성", "삼성카드"),
            ("현대", "현대카드"),
            ("국민", "KB국민카드"),
            ("kb", "KB국민카드"),
            ("우리", "우리카드"),
            ("하나", "하나카드"),
            ("롯데", "롯데카드"),
            ("농협", "NH농협카드"),
            ("nh", "NH농협카드"),
            ("bc", "BC카드"),
            ("비씨", "BC카드"),
            ("카카오뱅크", "카카오뱅크"),
            ("카뱅", "카카오뱅크"),
            ("토스뱅크", "토스뱅크"),
            ("토스", "토스뱅크"),
            ("기업", "IBK기업은행"),
            ("ibk", "IBK기업은행"),
            ("씨티", "씨티카드"),
            ("인천e음", "인천e음"),
            ("인천이음", "인천e음"),
            ("이음카드", "인천e음"),
            ("코나카드", "인천e음"),
            ("코나아이", "인천e음"),
            ("e음카드", "인천e음"),
            ("현금영수증", "기타카드"),
        ]
        date_full_re = re.compile(r"^(\d{4})[-./](\d{1,2})[-./](\d{1,2})(?:[T\s]+(\d{1,2}):(\d{2}))?$")
        date_short_re = re.compile(r"^(\d{1,2})[/.](\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?$")
        time_only_re = re.compile(r"^(\d{1,2}):(\d{2})$")
        amt_re = re.compile(r"^([+-]?\d{1,3}(?:,\d{3})+|[+-]?\d{3,9})\s*원?$")
        inst_re = re.compile(r"^(\d{1,2})개월(?:할부)?$")
        header_words = {"날짜", "일자", "거래일", "date", "가맹점", "사용처", "merchant", "금액", "amount", "카드", "카드사"}

        def _detect_issuer_token(tok: str) -> str | None:
            low = tok.strip().lower()
            for kw, canonical in issuer_keywords:
                if kw in low:
                    return canonical
            return None

        results: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()

        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            # Skip non-spending prepaid top-up / reward-only lines (e.g. 인천e음 계좌 자동충전/충전완료)
            if any(
                kw in line
                for kw in (
                    "충전완료",
                    "자동충전",
                    "계좌충전",
                    "잔액충전",
                    "캐시백 적립",
                    "캐시백 지급",
                    "인센티브 지급",
                )
            ) and not any(pk in line for pk in ("결제", "승인")):
                continue

            # Determine delimiter (CSV / TSV / pipe / multi-space / space)
            if "\t" in line:
                parts = [p.strip() for p in line.split("\t") if p.strip()]
            elif "|" in line:
                parts = [p.strip() for p in line.split("|") if p.strip()]
            elif "," in line and not re.fullmatch(r".*\d,\d{3}.*", line.replace(", ", " ")):
                # Avoid splitting thousand-separator commas like '6,500'
                parts = [p.strip() for p in re.split(r",(?!\d{3}(?:\D|$))", line) if p.strip()]
            else:
                parts = [p.strip() for p in re.split(r"\s+", line) if p.strip()]

            if len(parts) < 2:
                continue
            if all(p.lower() in header_words for p in parts[:3]):
                continue

            tx_year, tx_month, tx_day = ref_dt.year, ref_dt.month, ref_dt.day
            tx_hour, tx_min = 12, 0
            has_date = False
            raw_amount: int | None = None
            is_cancel = any(k in line for k in ("취소", "승인취소", "결제취소", "환불"))
            card_company: str | None = None
            installment_months = 0
            merchant_parts: list[str] = []

            for tok in parts:
                m_full = date_full_re.match(tok)
                if m_full and not has_date:
                    y, mo, d = int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3))
                    if 1 <= mo <= 12 and 1 <= d <= 31:
                        tx_year, tx_month, tx_day = y, mo, d
                        if m_full.group(4) and m_full.group(5):
                            tx_hour, tx_min = int(m_full.group(4)), int(m_full.group(5))
                        has_date = True
                        continue

                m_short = date_short_re.match(tok)
                if m_short and not has_date:
                    mo, d = int(m_short.group(1)), int(m_short.group(2))
                    if 1 <= mo <= 12 and 1 <= d <= 31:
                        tx_month, tx_day = mo, d
                        if m_short.group(3) and m_short.group(4):
                            tx_hour, tx_min = int(m_short.group(3)), int(m_short.group(4))
                        has_date = True
                        continue

                m_time = time_only_re.match(tok)
                if m_time:
                    h, mi = int(m_time.group(1)), int(m_time.group(2))
                    if 0 <= h <= 23 and 0 <= mi <= 59:
                        tx_hour, tx_min = h, mi
                        continue

                m_inst = inst_re.match(tok)
                if m_inst:
                    installment_months = int(m_inst.group(1))
                    continue
                if tok in ("일시불", "승인", "결제", "신용", "체크", "체크카드", "신용카드", "현금영수증"):
                    continue

                m_amt = amt_re.match(tok)
                if m_amt and raw_amount is None:
                    num_str = m_amt.group(1).replace(",", "")
                    try:
                        num_val = int(num_str)
                    except ValueError:
                        num_val = 0
                    if abs(num_val) >= 100:
                        raw_amount = abs(num_val)
                        continue

                issuer = _detect_issuer_token(tok)
                if issuer and card_company is None and len(tok) <= 12:
                    card_company = issuer
                    continue

                merchant_parts.append(tok)

            merchant = " ".join(merchant_parts).strip()
            if not merchant or raw_amount is None:
                continue

            # Guard: require either a date, a card company, '원', or a comma in amount to avoid random chat sentences
            if not (has_date or card_company or "원" in line or re.search(r"\d,\d{3}", line)):
                continue

            resolved_card = card_company or "기타카드"
            tx_type = "cancel" if is_cancel else "approval"
            signed_amount = -raw_amount if is_cancel else raw_amount
            category = classify_category(merchant)
            payment_method = detect_payment_method(line, resolved_card)
            tax_special_type = classify_tax_special_type(merchant, category)
            try:
                tx_dt = dt.datetime(tx_year, tx_month, tx_day, tx_hour, tx_min, 0).strftime("%Y-%m-%dT%H:%M:%S")
            except ValueError:
                tx_dt = ref_dt.strftime("%Y-%m-%dT%H:%M:%S")

            norm_key = "|".join(
                [
                    resolved_card.lower(),
                    str(raw_amount),
                    tx_type,
                    " ".join(merchant.lower().split()),
                    tx_dt[:16],
                ]
            )
            dedup_hash = hashlib.sha256(norm_key.encode("utf-8")).hexdigest()
            if dedup_hash in seen_hashes:
                continue
            seen_hashes.add(dedup_hash)

            results.append(
                {
                    "parsed": True,
                    "card_company": resolved_card,
                    "card_last4": None,
                    "amount": signed_amount,
                    "raw_amount": raw_amount,
                    "currency": "KRW",
                    "merchant": merchant,
                    "category": category,
                    "tx_type": tx_type,
                    "installment_months": installment_months,
                    "accumulated_amount": None,
                    "tx_datetime": tx_dt,
                    "raw_sms": line,
                    "sender": "",
                    "dedup_hash": dedup_hash,
                    "confidence": 0.85,
                    "error": None,
                    "payment_method": payment_method,
                    "tax_special_type": tax_special_type,
                }
            )

        return results

    def _handle_sms_parse_multi(self) -> None:
        body = self._read_json_body()
        text = str(body.get("text") or "")
        auto_save = True
        if "auto_save" in body and body["auto_save"] is not None:
            val = body["auto_save"]
            if isinstance(val, str):
                auto_save = val.strip().lower() not in ("false", "0", "no")
            else:
                auto_save = bool(val)
        received_at = str(body["received_at"]).strip() if body.get("received_at") else None
        source_hint = str(body.get("source_hint") or "").strip().lower()
        include_eeum_cash_opt: bool | None = None
        if "include_eeum_cash" in body and body["include_eeum_cash"] is not None:
            val = body["include_eeum_cash"]
            if isinstance(val, str):
                include_eeum_cash_opt = val.strip().lower() in ("true", "1", "yes")
            else:
                include_eeum_cash_opt = bool(val)
        include_eeum_cash = (
            include_eeum_cash_opt
            if include_eeum_cash_opt is not None
            else (source_hint == "incheon_eeum" and not auto_save)
        )

        # Route explicit delimited rows (CSV/TSV/pipe without [Web발신]) directly to delimited parser
        # so OCR normalizers don't misinterpret '|' before digits as '1'.
        delim_lines: list[str] = []
        sms_lines: list[str] = []
        for raw_ln in text.splitlines():
            s = raw_ln.strip()
            is_delim = bool(
                s
                and "[Web발신]" not in s
                and "[WEB발신]" not in s
                and (
                    "\t" in s
                    or s.count("|") >= 2
                    or (len([p for p in re.split(r",(?!\d{3}(?:\D|$))", s) if p.strip()]) >= 3)
                )
            )
            if is_delim:
                delim_lines.append(raw_ln)
            else:
                sms_lines.append(raw_ln)

        parsed_list: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()
        is_eeum_hint = source_hint == "incheon_eeum"

        def _append_unique(items: list[dict[str, Any]]) -> None:
            for item in items:
                if "eeum_kind" not in item or item["eeum_kind"] not in ("usage", "cash"):
                    item["eeum_kind"] = "usage"
                if is_eeum_hint:
                    item["card_company"] = "인천e음"
                    item["payment_method"] = "debit"
                    norm_key = "|".join(
                        [
                            "인천e음",
                            str(item.get("raw_amount") or 0),
                            str(item.get("tx_type") or "approval"),
                            " ".join(str(item.get("merchant") or "").lower().split()),
                            str(item.get("tx_datetime") or "")[:16],
                        ]
                    )
                    item["dedup_hash"] = hashlib.sha256(norm_key.encode("utf-8")).hexdigest()
                h = str(item.get("dedup_hash") or "")
                dup_in_list = any(
                    p.get("raw_amount") == item.get("raw_amount")
                    and str(p.get("merchant") or "").strip().lower() == str(item.get("merchant") or "").strip().lower()
                    and str(p.get("tx_datetime") or "")[:10] == str(item.get("tx_datetime") or "")[:10]
                    and str(p.get("eeum_kind") or "usage") == str(item.get("eeum_kind") or "usage")
                    for p in parsed_list
                )
                if dup_in_list or (h and h in seen_hashes):
                    continue
                if h:
                    seen_hashes.add(h)
                parsed_list.append(item)

        if delim_lines:
            _append_unique(self._parse_delimited_fallback_lines("\n".join(delim_lines), received_at=received_at))
        if sms_lines:
            sms_blob = "\n".join(sms_lines)
            if is_eeum_hint and sms_blob.strip() and "인천e음" not in sms_blob[:80] and "인천이음" not in sms_blob[:80]:
                sms_blob = f"인천e음 이용내역\n{sms_blob}"
            try:
                primary = list(
                    parse_multi_card_sms(
                        sms_blob,
                        received_at=received_at,
                        include_eeum_cash=include_eeum_cash,
                    )
                )
            except TypeError:
                primary = list(parse_multi_card_sms(sms_blob, received_at=received_at))
            _append_unique(primary)
            if not primary:
                _append_unique(self._parse_delimited_fallback_lines("\n".join(sms_lines), received_at=received_at))
        result_items: list[dict[str, Any]] = []
        created_count = 0
        duplicate_count = 0
        usage_count = 0
        cash_count = 0
        created_txs: list[dict[str, Any]] = []
        seen_hashes_preview: set[str] = set()

        for parsed in parsed_list:
            eeum_kind = str(parsed.get("eeum_kind") or "usage")
            if eeum_kind == "cash":
                cash_count += 1
            else:
                usage_count += 1

            if auto_save:
                if eeum_kind == "cash":
                    result_items.append(
                        {
                            "filename": "text",
                            "status": "skipped_cash",
                            "eeum_kind": "cash",
                            "parsed": parsed,
                            "transaction": None,
                        }
                    )
                    continue
                tx_data = {
                    "card_company": parsed["card_company"],
                    "card_last4": parsed.get("card_last4"),
                    "amount": parsed["amount"],
                    "raw_amount": parsed["raw_amount"],
                    "currency": parsed.get("currency") or "KRW",
                    "merchant": parsed["merchant"],
                    "category": parsed["category"],
                    "tx_type": parsed["tx_type"],
                    "installment_months": parsed.get("installment_months", 0),
                    "accumulated_amount": parsed.get("accumulated_amount"),
                    "tx_datetime": parsed["tx_datetime"],
                    "memo": str(parsed.get("memo") or ""),
                    "raw_sms": parsed.get("raw_sms", ""),
                    "sender": parsed.get("sender", ""),
                    "dedup_hash": parsed.get("dedup_hash"),
                    "payment_method": parsed.get("payment_method", "credit"),
                    "tax_special_type": parsed.get("tax_special_type", "none"),
                    "is_demo": 0,
                }
                tx, is_dup = self.server.db.create_transaction(tx_data)
                if is_dup:
                    duplicate_count += 1
                    result_items.append(
                        {
                            "filename": "text",
                            "status": "duplicate",
                            "eeum_kind": eeum_kind,
                            "parsed": parsed,
                            "transaction": tx,
                        }
                    )
                else:
                    created_count += 1
                    created_txs.append(tx)
                    result_items.append(
                        {
                            "filename": "text",
                            "status": "created",
                            "eeum_kind": eeum_kind,
                            "parsed": parsed,
                            "transaction": tx,
                        }
                    )
            else:
                dhash = str(parsed.get("dedup_hash") or "")
                existing = self.server.db.get_by_dedup_hash(dhash) if dhash else None
                if existing is not None or (dhash and dhash in seen_hashes_preview):
                    duplicate_count += 1
                    result_items.append(
                        {
                            "filename": "text",
                            "status": "duplicate",
                            "eeum_kind": eeum_kind,
                            "parsed": parsed,
                            "transaction": existing,
                        }
                    )
                else:
                    if dhash:
                        seen_hashes_preview.add(dhash)
                    result_items.append(
                        {
                            "filename": "text",
                            "status": "ready",
                            "eeum_kind": eeum_kind,
                            "parsed": parsed,
                            "transaction": None,
                        }
                    )

        if auto_save and created_count > 0:
            if created_count == 1:
                self.server.broker.broadcast("transaction_created", {"transaction": created_txs[0]})
            else:
                self.server.broker.broadcast(
                    "data_reset",
                    {"action": "ocr_reparse", "created_count": created_count},
                )

        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "auto_save": auto_save,
                "detected_count": len(result_items),
                "usage_count": usage_count,
                "cash_count": cash_count,
                "created_count": created_count,
                "duplicate_count": duplicate_count,
                "items": result_items,
            },
        )

    def _handle_list_transactions(self, params: dict[str, list[str]]) -> None:
        year = _parse_optional_int(params, "year")
        month = _parse_optional_int(params, "month")
        quarter = _parse_optional_int(params, "quarter")
        date_from = (
            _parse_optional_str(params, "date_from")
            or _parse_optional_str(params, "start_date")
            or _parse_optional_str(params, "from")
        )
        date_to = (
            _parse_optional_str(params, "date_to")
            or _parse_optional_str(params, "end_date")
            or _parse_optional_str(params, "to")
        )
        card = _parse_optional_str(params, "card")
        category = _parse_optional_str(params, "category")
        payment_method = _parse_optional_str(params, "payment_method")
        q = _parse_optional_str(params, "q")
        limit = _parse_optional_int(params, "limit")
        offset = _parse_optional_int(params, "offset")

        result = self.server.db.list_transactions(
            year=year,
            month=month,
            quarter=quarter,
            date_from=date_from,
            date_to=date_to,
            card=card,
            category=category,
            payment_method=payment_method,
            q=q,
            limit=limit if limit is not None else 100,
            offset=offset if offset is not None else 0,
        )
        self._send_json(HTTPStatus.OK, result)

    def _handle_create_transaction(self) -> None:
        body = self._read_json_body()
        merchant = str(body.get("merchant") or "").strip()
        if not merchant:
            raise ValueError("가맹점명(merchant)은 필수입니다.")
        if body.get("amount") is None and body.get("raw_amount") is None:
            raise ValueError("금액(amount)은 필수입니다.")

        category = str(body.get("category") or "").strip()
        if not category:
            category = classify_category(merchant)

        card_company = body.get("card_company") or "기타"
        payment_method = body.get("payment_method")
        if not payment_method:
            payment_method = detect_payment_method(
                str(body.get("raw_sms") or body.get("memo") or ""),
                str(card_company),
            )
        tax_special_type = body.get("tax_special_type")
        if not tax_special_type:
            tax_special_type = classify_tax_special_type(merchant, category)

        tx_data = {
            "card_company": card_company,
            "card_last4": body.get("card_last4"),
            "amount": body.get("amount"),
            "raw_amount": body.get("raw_amount"),
            "currency": body.get("currency") or "KRW",
            "merchant": merchant,
            "category": category,
            "tx_type": body.get("tx_type"),
            "installment_months": body.get("installment_months", 0),
            "accumulated_amount": body.get("accumulated_amount"),
            "tx_datetime": body.get("tx_datetime"),
            "memo": body.get("memo", ""),
            "raw_sms": body.get("raw_sms", ""),
            "sender": body.get("sender", ""),
            "payment_method": payment_method,
            "tax_special_type": tax_special_type,
            "dedup_hash": None,
            "is_demo": 0,
        }
        tx, _ = self.server.db.create_transaction(tx_data)
        self.server.broker.broadcast("transaction_created", {"transaction": tx})
        self._send_json(HTTPStatus.CREATED, {"ok": True, "transaction": tx})

    def _handle_update_transaction(self, tx_id: int) -> None:
        body = self._read_json_body()
        updated = self.server.db.update_transaction(tx_id, body)
        if not updated:
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "거래 내역을 찾을 수 없습니다."})
            return
        self.server.broker.broadcast("transaction_updated", {"transaction": updated})
        self._send_json(HTTPStatus.OK, {"ok": True, "transaction": updated})

    def _handle_analytics_summary(self, params: dict[str, list[str]]) -> None:
        year = _parse_optional_int(params, "year")
        month = _parse_optional_int(params, "month")
        quarter = _parse_optional_int(params, "quarter")
        card = _parse_optional_str(params, "card")
        summary = compute_analytics_summary(
            self.server.db,
            year=year,
            month=month,
            quarter=quarter,
            card=card,
        )
        self._send_json(HTTPStatus.OK, summary)

    def _handle_tax_summary(self, params: dict[str, list[str]]) -> None:
        settings = self.server.db.get_settings()
        year = _parse_optional_int(params, "year")
        if year is None:
            year = dt.date.today().year
        salary = _parse_optional_int(params, "salary")
        if salary is None:
            salary = int(settings["annual_salary"])
        children = _parse_optional_int(params, "children")
        if children is None:
            children = int(settings["children_count"])
        cash_receipt = _parse_optional_int(params, "cash_receipt")
        if cash_receipt is None:
            cash_receipt = int(settings["cash_receipt_extra"])

        policy = self.server.policy_store.get_policy(year)
        transactions = self.server.db.fetch_transactions_for_years([year])
        summary = compute_tax_summary(
            year=year,
            transactions=transactions,
            salary=salary,
            children_count=children,
            cash_receipt_extra=cash_receipt,
            policy=policy,
        )
        self._send_json(HTTPStatus.OK, summary)

    def _handle_tax_simulate(self) -> None:
        body = self._read_json_body()
        settings = self.server.db.get_settings()
        today = dt.date.today()

        year_raw = body.get("year")
        year = int(year_raw) if year_raw not in (None, "") else (today.year + 1)

        salary_raw = body.get("annual_salary")
        if salary_raw in (None, ""):
            salary_raw = body.get("salary")
        salary = max(0, int(round(float(salary_raw)))) if salary_raw not in (None, "") else int(settings["annual_salary"])

        children_raw = body.get("children_count")
        if children_raw in (None, ""):
            children_raw = body.get("children")
        children = max(0, int(round(float(children_raw)))) if children_raw not in (None, "") else int(settings["children_count"])

        def _resolve_spend(key: str) -> int:
            ann = body.get(f"{key}_annual")
            if ann not in (None, ""):
                return max(0, int(round(float(ann))))
            mon = body.get(f"{key}_monthly")
            if mon not in (None, ""):
                return max(0, int(round(float(mon) * 12)))
            return 0

        credit_annual = _resolve_spend("credit")
        debit_annual = _resolve_spend("debit")
        cash_receipt_annual = _resolve_spend("cash_receipt")
        transit_annual = _resolve_spend("transit")
        culture_annual = _resolve_spend("culture")
        market_annual = _resolve_spend("market")

        policy = self.server.policy_store.get_policy(year)
        result = simulate_tax_deduction(
            year=year,
            salary=salary,
            children_count=children,
            credit_annual=credit_annual,
            debit_annual=debit_annual,
            cash_receipt_annual=cash_receipt_annual,
            transit_annual=transit_annual,
            culture_annual=culture_annual,
            market_annual=market_annual,
            policy=policy,
        )

        compare_year_raw = body.get("compare_year")
        compare_year = int(compare_year_raw) if compare_year_raw not in (None, "") else (year - 1)
        compare_policy = self.server.policy_store.get_policy(compare_year)

        same_spend_prev = simulate_tax_deduction(
            year=compare_year,
            salary=salary,
            children_count=children,
            credit_annual=credit_annual,
            debit_annual=debit_annual,
            cash_receipt_annual=cash_receipt_annual,
            transit_annual=transit_annual,
            culture_annual=culture_annual,
            market_annual=market_annual,
            policy=compare_policy,
        )
        same_spend_prev_refund = int(same_spend_prev["refund"]["estimated_refund"])

        # Detect human-friendly policy differences between year and compare_year
        diff_notes: list[str] = []
        cur_rates = policy["rates"]
        prev_rates = compare_policy["rates"]
        rate_labels = {
            "credit": "신용카드",
            "debit": "체크카드",
            "cash_receipt": "현금영수증",
            "transit": "대중교통",
            "culture": "도서·영화·체육",
            "market": "전통시장",
        }
        for rk, rlabel in rate_labels.items():
            cur_r = float(cur_rates.get(rk, 0))
            prev_r = float(prev_rates.get(rk, 0))
            if abs(cur_r - prev_r) > 1e-6:
                diff_notes.append(
                    f"{year}년 {rlabel} 공제율 {round(prev_r * 100, 1):g}% → {round(cur_r * 100, 1):g}%"
                )

        if diff_notes:
            policy_diff_note = (
                f"{compare_year}년 대비 변경: " + ", ".join(diff_notes)
                + " (세법 개정 시 '정책 변경 반영'에서 바로 수정 가능)"
            )
        else:
            policy_diff_note = ""

        # Actual previous year transactions for 1-tap "올해 패턴 불러오기"
        prev_txs = self.server.db.fetch_transactions_for_years([compare_year])
        extra_cash_setting = int(settings["cash_receipt_extra"])
        actual_prev_summary = compute_tax_summary(
            year=compare_year,
            transactions=prev_txs,
            salary=salary,
            children_count=children,
            cash_receipt_extra=extra_cash_setting,
            policy=compare_policy,
        )

        months_div = max(1, today.month) if compare_year == today.year else 12
        prev_buckets = {
            "credit": 0,
            "debit": 0,
            "cash_receipt": extra_cash_setting,
            "transit": 0,
            "culture": 0,
            "market": 0,
        }
        for tx in prev_txs:
            amt = int(tx.get("amount") or 0)
            pm = str(tx.get("payment_method") or "credit").strip().lower()
            sp = str(tx.get("tax_special_type") or "none").strip().lower()
            if sp in ("transit", "culture", "market"):
                prev_buckets[sp] += amt
            elif pm in ("credit", "debit", "cash_receipt"):
                prev_buckets[pm] += amt
            else:
                prev_buckets["credit"] += amt

        actual_prev_monthly_avg = {
            k: max(0, int(round(max(0, v) / months_div))) for k, v in prev_buckets.items()
        }

        if policy_diff_note:
            result["simulation"]["policy_changes_note"] = policy_diff_note

        result["comparison"] = {
            "compare_year": compare_year,
            "compare_policy_transit_rate": float(compare_policy["rates"]["transit"]),
            "policy_diff_note": policy_diff_note,
            "same_spend_prev_year_refund": same_spend_prev_refund,
            "refund_diff_vs_prev_policy": int(result["refund"]["estimated_refund"]) - same_spend_prev_refund,
            "actual_prev_year_summary_refund": int(actual_prev_summary["refund"]["estimated_refund"]),
            "actual_prev_year_monthly_avg": actual_prev_monthly_avg,
        }

        self._send_json(HTTPStatus.OK, result)

    def _handle_list_tax_policies(self) -> None:
        settings = self.server.db.get_settings()
        self._send_json(
            HTTPStatus.OK,
            {
                "policies": self.server.policy_store.list_policies(),
                "policy_feed_url": settings["policy_feed_url"],
                "available_years": self.server.policy_store.available_years(),
            },
        )

    def _handle_update_tax_policy(self, year: int) -> None:
        body = self._read_json_body()
        policy = self.server.policy_store.update_policy(year, body)
        self.server.broker.broadcast(
            "tax_policy_updated",
            {"year": year, "version": policy["version"], "policy": policy},
        )
        self._send_json(HTTPStatus.OK, {"ok": True, "policy": policy})

    def _handle_reset_tax_policy(self, year: int) -> None:
        policy = self.server.policy_store.reset_policy(year)
        self.server.broker.broadcast(
            "tax_policy_updated",
            {"year": year, "version": policy["version"], "reset": True, "policy": policy},
        )
        self._send_json(HTTPStatus.OK, {"ok": True, "policy": policy})

    def _handle_sync_tax_policy(self) -> None:
        body = self._read_json_body()
        url = str(body.get("url") or "").strip() or None
        policy_payload = body.get("policy")
        if policy_payload is None and isinstance(body.get("policies"), dict):
            policy_payload = {"policies": body["policies"]}
        if policy_payload is None and url is None:
            # Allow raw multi-year dict or fall back to saved feed URL
            if any(str(k).isdigit() for k in body.keys()) or "year" in body:
                policy_payload = body
            else:
                saved_url = self.server.db.get_settings().get("policy_feed_url", "").strip()
                url = saved_url or None

        result = self.server.policy_store.sync_policy(url=url, policy_payload=policy_payload)
        if url:
            self.server.db.update_settings({"policy_feed_url": url})
        self.server.broker.broadcast(
            "tax_policy_updated",
            {
                "updated_years": result["updated_years"],
                "diffs": result["diffs"],
            },
        )
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "updated_years": result["updated_years"],
                "diffs": result["diffs"],
                "policies": result["policies"],
            },
        )

    def _handle_update_settings(self) -> None:
        body = self._read_json_body()
        updated = self.server.db.update_settings(body)
        self.server.broker.broadcast("settings_updated", {"settings": updated})
        self._send_json(HTTPStatus.OK, {"ok": True, **updated})

    def _handle_demo_load(self) -> None:
        count = self.server.db.seed_demo_data()
        self.server.broker.broadcast("data_reset", {"action": "demo_loaded", "count": count})
        self._send_json(HTTPStatus.OK, {"ok": True, "inserted": count, "demo_mode": True})

    def _handle_demo_clear(self, params: dict[str, list[str]]) -> None:
        all_param = (_parse_optional_str(params, "all") or "").lower()
        clear_all = all_param in ("true", "1", "yes")
        if not clear_all:
            raw = self._read_body_bytes()
            if raw.strip():
                try:
                    data = json.loads(raw.decode("utf-8"))
                    if isinstance(data, dict) and bool(data.get("all")):
                        clear_all = True
                except (UnicodeDecodeError, json.JSONDecodeError):
                    pass

        deleted = self.server.db.clear_demo_data(clear_all=clear_all)
        self.server.broker.broadcast(
            "data_reset",
            {"action": "cleared", "all": clear_all, "deleted": deleted},
        )
        self._send_json(
            HTTPStatus.OK,
            {"ok": True, "deleted": deleted, "all": clear_all, "demo_mode": False},
        )

    def _handle_sync_batch(self) -> None:
        body = self._read_json_body()
        operations = body.get("operations")
        if not isinstance(operations, list):
            raise ValueError("operations는 배열이어야 합니다.")

        results: list[dict[str, Any]] = []
        applied_count = 0
        policy_updated_years: list[int] = []

        for idx, item in enumerate(operations):
            if not isinstance(item, dict):
                results.append(
                    {
                        "client_id": f"idx-{idx}",
                        "ok": False,
                        "status": "error",
                        "transaction": None,
                        "error": "유효하지 않은 작업 객체입니다.",
                    }
                )
                continue

            client_id = str(item.get("client_id") or f"op-{idx}")
            op = str(item.get("op") or "").strip().lower()
            payload = item.get("payload")
            if not isinstance(payload, dict):
                payload = {}

            try:
                if op == "create_tx":
                    merchant = str(payload.get("merchant") or "").strip()
                    if not merchant:
                        raise ValueError("가맹점명(merchant)은 필수입니다.")
                    if payload.get("amount") is None and payload.get("raw_amount") is None:
                        raise ValueError("금액(amount)은 필수입니다.")
                    category = str(payload.get("category") or "").strip() or classify_category(merchant)
                    card_company = payload.get("card_company") or "기타"
                    payment_method = payload.get("payment_method") or detect_payment_method(
                        str(payload.get("raw_sms") or payload.get("memo") or ""),
                        str(card_company),
                    )
                    tax_special_type = payload.get("tax_special_type") or classify_tax_special_type(
                        merchant, category
                    )
                    dedup_hash = payload.get("dedup_hash")
                    if not dedup_hash and item.get("client_id"):
                        dedup_hash = hashlib.sha256(f"client:{client_id}".encode("utf-8")).hexdigest()
                    tx_data = {
                        "card_company": card_company,
                        "card_last4": payload.get("card_last4"),
                        "amount": payload.get("amount"),
                        "raw_amount": payload.get("raw_amount"),
                        "currency": payload.get("currency") or "KRW",
                        "merchant": merchant,
                        "category": category,
                        "tx_type": payload.get("tx_type"),
                        "installment_months": payload.get("installment_months", 0),
                        "accumulated_amount": payload.get("accumulated_amount"),
                        "tx_datetime": payload.get("tx_datetime"),
                        "memo": payload.get("memo", ""),
                        "raw_sms": payload.get("raw_sms", ""),
                        "sender": payload.get("sender", ""),
                        "payment_method": payment_method,
                        "tax_special_type": tax_special_type,
                        "dedup_hash": dedup_hash,
                        "is_demo": 0,
                    }
                    tx, is_dup = self.server.db.create_transaction(tx_data)
                    if is_dup:
                        results.append(
                            {
                                "client_id": client_id,
                                "ok": True,
                                "status": "duplicate",
                                "transaction": tx,
                                "error": None,
                            }
                        )
                    else:
                        applied_count += 1
                        results.append(
                            {
                                "client_id": client_id,
                                "ok": True,
                                "status": "applied",
                                "transaction": tx,
                                "error": None,
                            }
                        )

                elif op == "update_tx":
                    tx_id_raw = payload.get("id") if payload.get("id") is not None else item.get("id")
                    if tx_id_raw is None:
                        raise ValueError("수정할 거래 ID가 필요합니다.")
                    tx_id = int(tx_id_raw)
                    updated = self.server.db.update_transaction(tx_id, payload)
                    if not updated:
                        results.append(
                            {
                                "client_id": client_id,
                                "ok": False,
                                "status": "error",
                                "transaction": None,
                                "error": "거래 내역을 찾을 수 없습니다.",
                            }
                        )
                    else:
                        applied_count += 1
                        results.append(
                            {
                                "client_id": client_id,
                                "ok": True,
                                "status": "applied",
                                "transaction": updated,
                                "error": None,
                            }
                        )

                elif op == "delete_tx":
                    tx_id_raw = payload.get("id") if payload.get("id") is not None else item.get("id")
                    if tx_id_raw is None:
                        raise ValueError("삭제할 거래 ID가 필요합니다.")
                    tx_id = int(tx_id_raw)
                    deleted = self.server.db.delete_transaction(tx_id)
                    if deleted:
                        applied_count += 1
                        results.append(
                            {
                                "client_id": client_id,
                                "ok": True,
                                "status": "applied",
                                "transaction": None,
                                "error": None,
                            }
                        )
                    else:
                        # Already deleted -> idempotent duplicate
                        results.append(
                            {
                                "client_id": client_id,
                                "ok": True,
                                "status": "duplicate",
                                "transaction": None,
                                "error": None,
                            }
                        )

                elif op == "sms":
                    text = ""
                    for key in ("text", "message", "body", "sms"):
                        val = payload.get(key)
                        if isinstance(val, str) and val.strip():
                            text = val
                            break
                    sender = str(payload.get("sender") or "")
                    received_at = payload.get("received_at")
                    parsed = parse_card_sms(
                        text,
                        sender=sender,
                        received_at=str(received_at) if received_at is not None else None,
                    )
                    if not parsed.get("parsed"):
                        results.append(
                            {
                                "client_id": client_id,
                                "ok": False,
                                "status": "error",
                                "transaction": None,
                                "error": parsed.get("error") or "카드 승인 문자를 인식하지 못했습니다.",
                            }
                        )
                    else:
                        tx_data = {
                            "card_company": parsed["card_company"],
                            "card_last4": parsed.get("card_last4"),
                            "amount": parsed["amount"],
                            "raw_amount": parsed["raw_amount"],
                            "currency": parsed.get("currency") or "KRW",
                            "merchant": parsed["merchant"],
                            "category": parsed["category"],
                            "tx_type": parsed["tx_type"],
                            "installment_months": parsed.get("installment_months", 0),
                            "accumulated_amount": parsed.get("accumulated_amount"),
                            "tx_datetime": parsed["tx_datetime"],
                            "memo": str(parsed.get("memo") or ""),
                            "raw_sms": parsed.get("raw_sms", text),
                            "sender": parsed.get("sender", sender),
                            "dedup_hash": parsed.get("dedup_hash"),
                            "payment_method": parsed.get("payment_method", "credit"),
                            "tax_special_type": parsed.get("tax_special_type", "none"),
                            "is_demo": 0,
                        }
                        tx, is_dup = self.server.db.create_transaction(tx_data)
                        if is_dup:
                            results.append(
                                {
                                    "client_id": client_id,
                                    "ok": True,
                                    "status": "duplicate",
                                    "transaction": tx,
                                    "error": None,
                                }
                            )
                        else:
                            applied_count += 1
                            results.append(
                                {
                                    "client_id": client_id,
                                    "ok": True,
                                    "status": "applied",
                                    "transaction": tx,
                                    "error": None,
                                }
                            )

                elif op == "update_settings":
                    self.server.db.update_settings(payload)
                    applied_count += 1
                    results.append(
                        {
                            "client_id": client_id,
                            "ok": True,
                            "status": "applied",
                            "transaction": None,
                            "error": None,
                        }
                    )

                elif op == "update_policy":
                    year_raw = payload.get("year") if payload.get("year") is not None else item.get("year")
                    if year_raw is None:
                        raise ValueError("정책 연도(year)가 필요합니다.")
                    pol_year = int(year_raw)
                    self.server.policy_store.update_policy(pol_year, payload)
                    policy_updated_years.append(pol_year)
                    applied_count += 1
                    results.append(
                        {
                            "client_id": client_id,
                            "ok": True,
                            "status": "applied",
                            "transaction": None,
                            "error": None,
                        }
                    )

                else:
                    results.append(
                        {
                            "client_id": client_id,
                            "ok": False,
                            "status": "error",
                            "transaction": None,
                            "error": f"지원하지 않는 작업 유형입니다: {op}",
                        }
                    )
            except ValueError as exc:
                results.append(
                    {
                        "client_id": client_id,
                        "ok": False,
                        "status": "error",
                        "transaction": None,
                        "error": str(exc),
                    }
                )

        if applied_count > 0:
            self.server.broker.broadcast(
                "data_reset",
                {"action": "batch_sync", "applied_count": applied_count},
            )
            if policy_updated_years:
                self.server.broker.broadcast(
                    "tax_policy_updated",
                    {"updated_years": sorted(set(policy_updated_years))},
                )

        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "results": results,
                "applied_count": applied_count,
            },
        )

    def _handle_sse(self) -> None:
        self.close_connection = True
        if hasattr(self.connection, "settimeout"):
            self.connection.settimeout(None)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        if self.command == "HEAD":
            return

        q = self.server.broker.subscribe()
        try:
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()

            while True:
                try:
                    item = q.get(timeout=15.0)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue

                if item is None:
                    break

                event_type, payload = item
                frame = f"event: {event_type}\ndata: {payload}\n\n".encode("utf-8")
                self.wfile.write(frame)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.server.broker.unsubscribe(q)

    # ------------------------------------------------------------------
    # Static file serving
    # ------------------------------------------------------------------
    def _serve_static(self, req_path: str) -> None:
        clean_path = urllib.parse.unquote(req_path)
        if clean_path in ("", "/"):
            rel_path = "index.html"
        else:
            rel_path = clean_path.lstrip("/")

        static_root = self.server.static_dir
        target = (static_root / rel_path).resolve()

        try:
            target.relative_to(static_root)
        except ValueError:
            self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "접근이 거부되었습니다."})
            return

        if target.is_dir():
            target = (target / "index.html").resolve()

        if not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "파일을 찾을 수 없습니다."})
            return

        ext = target.suffix.lower()
        mime_type = STATIC_MIME_TYPES.get(ext)
        if not mime_type:
            guessed, _ = mimetypes.guess_type(str(target))
            mime_type = guessed or "application/octet-stream"

        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime_type)
        self.send_header("Content-Length", str(len(data)))
        if target.name == "sw.js":
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Service-Worker-Allowed", "/")
        else:
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


def create_server(
    host: str = "0.0.0.0",
    port: int = 8080,
    db_path: str | Path = "data/ledger.db",
    static_dir: Path | str = DEFAULT_STATIC_DIR,
    auto_seed: bool = True,
    quiet: bool = False,
    database_url: str | None = None,
) -> LedgerHTTPServer:
    """Create and configure a LedgerHTTPServer instance."""
    db = Database(db_path=db_path, auto_seed=auto_seed, database_url=database_url)
    return LedgerHTTPServer((host, port), db=db, static_dir=static_dir, quiet=quiet)
