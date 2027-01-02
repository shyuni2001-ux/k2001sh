"""Dual SQLite + PostgreSQL database layer and Korean card spending demo data seeder."""

from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import hmac
import json
import os
import random
import secrets
import sqlite3
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Callable, TypeVar

from backend.sms_parser import classify_tax_special_type, detect_payment_method

T = TypeVar("T")

DEFAULT_MONTHLY_BUDGET = 2_000_000
DEFAULT_ANNUAL_SALARY = 60_000_000
DEFAULT_CHILDREN_COUNT = 0
DEFAULT_CASH_RECEIPT_EXTRA = 0

VALID_PAYMENT_METHODS = ("credit", "debit", "cash_receipt")
VALID_TAX_SPECIAL_TYPES = ("none", "transit", "culture", "market")

QUARTER_MONTHS: dict[int, tuple[str, str, str]] = {
    1: ("01", "02", "03"),
    2: ("04", "05", "06"),
    3: ("07", "08", "09"),
    4: ("10", "11", "12"),
}

ALLOWED_UPDATE_FIELDS = {
    "merchant",
    "category",
    "amount",
    "card_company",
    "installment_months",
    "tx_datetime",
    "memo",
    "tx_type",
    "card_last4",
    "payment_method",
    "tax_special_type",
}

# Realistic Korean merchant catalog for demo data generation (10-category consensus schema).
# Format: (merchant, category, min_amount, max_amount, weight, installment_ok)
DEMO_MERCHANTS: list[tuple[str, str, int, int, int, bool]] = [
    # 식비 (외식·배달·카페·장보기/마트/편의점)
    ("배달의민족", "식비", 16000, 38000, 14, False),
    ("쿠팡이츠", "식비", 15000, 35000, 10, False),
    ("요기요", "식비", 14000, 32000, 5, False),
    ("교촌치킨", "식비", 21000, 29000, 5, False),
    ("명륜진사갈비", "식비", 36000, 78000, 4, False),
    ("김밥천국", "식비", 7500, 15000, 8, False),
    ("맥도날드", "식비", 8500, 18000, 7, False),
    ("본죽", "식비", 11000, 22000, 5, False),
    ("미분당", "식비", 10500, 23000, 6, False),
    ("온정돈까스", "식비", 11000, 24000, 5, False),
    ("아웃백스테이크하우스", "식비", 65000, 135000, 2, False),
    ("스타벅스", "식비", 4700, 14500, 16, False),
    ("투썸플레이스", "식비", 5500, 16000, 9, False),
    ("메가MGC커피", "식비", 2500, 7500, 12, False),
    ("이디야커피", "식비", 3800, 9500, 7, False),
    ("파리바게뜨", "식비", 6500, 22000, 8, False),
    ("배스킨라빈스", "식비", 8900, 24000, 4, False),
    ("폴바셋", "식비", 5800, 13500, 5, False),
    ("GS25", "식비", 3200, 14500, 15, False),
    ("CU", "식비", 3000, 13500, 14, False),
    ("세븐일레븐", "식비", 2800, 11500, 8, False),
    ("이마트", "식비", 42000, 138000, 7, False),
    ("마켓컬리", "식비", 35000, 82000, 6, False),
    ("홈플러스", "식비", 38000, 112000, 4, False),
    ("광장시장", "식비", 15000, 48000, 4, False),
    ("망원시장", "식비", 12000, 42000, 3, False),
    # 주거/통신
    ("아파트관리비", "주거/통신", 120000, 185000, 2, False),
    ("SK텔레콤", "주거/통신", 59000, 79000, 3, False),
    ("쿠쿠홈시스", "주거/통신", 29000, 45000, 2, False),
    # 구독
    ("넷플릭스", "구독", 13500, 17000, 3, False),
    ("유튜브프리미엄", "구독", 14900, 14900, 3, False),
    ("쿠팡와우", "구독", 7890, 7890, 2, False),
    ("스포티파이", "구독", 10900, 10900, 2, False),
    # 교통/차량
    ("카카오T", "교통/차량", 6800, 26000, 11, False),
    ("티머니", "교통/차량", 45000, 68000, 5, False),
    ("GS칼텍스", "교통/차량", 50000, 85000, 6, False),
    ("SK에너지", "교통/차량", 50000, 80000, 5, False),
    ("코레일", "교통/차량", 23000, 62000, 4, False),
    ("하이패스", "교통/차량", 12000, 35000, 3, False),
    # 쇼핑/생활
    ("쿠팡", "쇼핑/생활", 18000, 125000, 13, True),
    ("네이버페이", "쇼핑/생활", 15000, 98000, 11, True),
    ("올리브영", "쇼핑/생활", 14000, 58000, 9, False),
    ("다이소", "쇼핑/생활", 4000, 19000, 8, False),
    ("무신사", "쇼핑/생활", 39000, 185000, 6, True),
    ("오늘의집", "쇼핑/생활", 29000, 165000, 4, True),
    ("유니클로", "쇼핑/생활", 29900, 119000, 4, False),
    ("SSG닷컴", "쇼핑/생활", 35000, 115000, 4, True),
    ("애플스토어", "쇼핑/생활", 129000, 390000, 1, True),
    ("세탁특공대", "쇼핑/생활", 14000, 38000, 3, False),
    # 의료/건강
    ("연세내과의원", "의료/건강", 8500, 42000, 4, False),
    ("온누리약국", "의료/건강", 5000, 28000, 5, False),
    ("서울치과의원", "의료/건강", 25000, 145000, 2, True),
    ("스포애니헬스", "의료/건강", 65000, 120000, 2, True),
    # 여가/여행
    ("CGV", "여가/여행", 15000, 38000, 5, False),
    ("롯데시네마", "여가/여행", 14000, 34000, 3, False),
    ("교보문고", "여가/여행", 14500, 48000, 5, False),
    ("예스24", "여가/여행", 16000, 52000, 3, False),
    ("인터파크티켓", "여가/여행", 45000, 155000, 2, True),
    ("야놀자", "여가/여행", 75000, 240000, 2, True),
    ("여기어때", "여가/여행", 68000, 210000, 2, True),
    ("대한항공", "여가/여행", 115000, 360000, 1, True),
    ("신라스테이", "여가/여행", 135000, 260000, 1, True),
    # 보험/금융
    ("KB손해보험", "보험/금융", 45000, 95000, 2, False),
    ("교원라이프", "보험/금융", 29900, 59800, 2, False),
    # 경조사/선물
    ("카카오선물하기", "경조사/선물", 15000, 65000, 4, False),
    ("꽃물상", "경조사/선물", 28000, 68000, 2, False),
    # 기타
    ("이니시스", "기타", 12000, 45000, 2, False),
]

DEMO_CARDS: list[tuple[str, str, int]] = [
    ("신한카드", "1234", 26),
    ("삼성카드", "5678", 21),
    ("현대카드", "9012", 18),
    ("KB국민카드", "3456", 13),
    ("카카오뱅크", "7890", 9),
    ("우리카드", "2345", 6),
    ("하나카드", "6789", 4),
    ("토스뱅크", "4321", 3),
]

# Fixed recurring monthly subscriptions to make monthly patterns authentic.
RECURRING_SUBSCRIPTIONS: list[tuple[str, str, int, str, str, int]] = [
    ("SK텔레콤", "주거/통신", 68500, "신한카드", "1234", 5),
    ("넷플릭스", "구독", 13500, "현대카드", "9012", 11),
    ("유튜브프리미엄", "구독", 14900, "삼성카드", "5678", 16),
    ("쿠팡와우", "구독", 7890, "카카오뱅크", "7890", 21),
]


def normalize_database_url(url: str | None) -> str:
    """Normalize PostgreSQL URLs (postgres:// -> postgresql://, sslmode=require for remote hosts)."""
    clean = str(url or "").strip()
    if not clean:
        return ""
    if clean.startswith("postgres://"):
        clean = "postgresql://" + clean[len("postgres://") :]

    parsed = urllib.parse.urlsplit(clean)
    if parsed.scheme.lower() not in ("postgresql", "postgres"):
        return clean

    hostname = (parsed.hostname or "").strip().lower()
    query_items = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    has_sslmode = any(k.lower() == "sslmode" for k, _ in query_items)
    if hostname and hostname not in ("localhost", "127.0.0.1", "::1") and not has_sslmode:
        query_items.append(("sslmode", "require"))
        new_query = urllib.parse.urlencode(query_items)
        clean = urllib.parse.urlunsplit(
            (parsed.scheme, parsed.netloc, parsed.path, new_query, parsed.fragment)
        )
    return clean


def normalize_iso_datetime(value: str | None) -> str:
    """Normalize a datetime string to ISO YYYY-MM-DDTHH:MM:SS."""
    if not value or not str(value).strip():
        return dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    text = str(value).strip().replace(" ", "T")
    if text.endswith("Z"):
        text = text[:-1]
    if "+" in text[10:]:
        text = text.split("+", 1)[0]
    if len(text) == 10:
        text = f"{text}T00:00:00"
    elif len(text) == 16:
        text = f"{text}:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
        return parsed.strftime("%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _row_get(row: Any, key: str, default: Any = None) -> Any:
    if isinstance(row, dict):
        return row.get(key, default)
    try:
        return row[key]
    except (KeyError, IndexError):
        return default


def _row_to_dict(row: Any) -> dict[str, Any]:
    return {
        "id": _row_get(row, "id"),
        "card_company": _row_get(row, "card_company"),
        "card_last4": _row_get(row, "card_last4"),
        "amount": _row_get(row, "amount"),
        "raw_amount": _row_get(row, "raw_amount"),
        "currency": _row_get(row, "currency"),
        "merchant": _row_get(row, "merchant"),
        "category": _row_get(row, "category"),
        "tx_type": _row_get(row, "tx_type"),
        "installment_months": _row_get(row, "installment_months"),
        "accumulated_amount": _row_get(row, "accumulated_amount"),
        "tx_datetime": _row_get(row, "tx_datetime"),
        "memo": _row_get(row, "memo"),
        "raw_sms": _row_get(row, "raw_sms"),
        "sender": _row_get(row, "sender"),
        "dedup_hash": _row_get(row, "dedup_hash"),
        "is_demo": bool(_row_get(row, "is_demo")),
        "created_at": _row_get(row, "created_at"),
        "payment_method": _row_get(row, "payment_method", "credit") or "credit",
        "tax_special_type": _row_get(row, "tax_special_type", "none") or "none",
    }


def _round_krw(value: int) -> int:
    if value < 10000:
        return max(1000, round(value / 100) * 100)
    return round(value / 500) * 500


def _is_pg_connection_error(exc: Exception) -> bool:
    name = exc.__class__.__name__
    if name in ("OperationalError", "InterfaceError", "ConnectionTimeout", "AdminShutdown", "CrashShutdown"):
        return True
    try:
        import psycopg  # type: ignore[import-not-found]

        return isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError))
    except ImportError:
        return False


def _is_integrity_error(exc: Exception) -> bool:
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    return exc.__class__.__name__ in ("IntegrityError", "UniqueViolation")


class Database:
    """Thread-safe dual SQLite / PostgreSQL database wrapper for the Card Ledger."""

    def __init__(
        self,
        db_path: str | Path = "data/ledger.db",
        auto_seed: bool = True,
        database_url: str | None = None,
    ) -> None:
        self.db_path = Path(db_path)

        # Resolve PostgreSQL URL: explicit database_url always wins; if omitted and db_path is the
        # default ("data/ledger.db"), fall back to DATABASE_URL env var. Custom test db_paths stay SQLite.
        if database_url is not None:
            resolved_url = normalize_database_url(database_url)
        elif str(db_path) == "data/ledger.db":
            resolved_url = normalize_database_url(os.environ.get("DATABASE_URL", ""))
        else:
            resolved_url = ""

        self.database_url = resolved_url
        self.storage_backend = "postgresql" if self.database_url else "sqlite"

        if self.storage_backend == "sqlite":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            try:
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

        self._lock = threading.RLock()
        self._pg_conn: Any = None
        self._init_db(auto_seed=auto_seed)

    def _sql(self, query: str) -> str:
        """Convert standard '?' placeholders to '%s' when targeting PostgreSQL."""
        if self.storage_backend == "postgresql":
            return query.replace("?", "%s")
        return query

    def _connect_sqlite(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _connect_postgres(self) -> Any:
        import psycopg  # type: ignore[import-not-found]
        from psycopg.rows import dict_row  # type: ignore[import-not-found]

        return psycopg.connect(
            self.database_url,
            row_factory=dict_row,
            connect_timeout=10,
            keepalives=1,
            keepalives_idle=30,
            keepalives_interval=10,
            keepalives_count=3,
        )

    def _close_pg_conn_locked(self) -> None:
        if self._pg_conn is not None:
            try:
                self._pg_conn.close()
            except Exception:
                pass
            self._pg_conn = None

    def _run_db(self, fn: Callable[[Any], T], write: bool = False) -> T:
        """Execute a database operation with thread safety and PostgreSQL auto-reconnect."""
        if self.storage_backend == "sqlite":
            if write:
                with self._lock:
                    conn = self._connect_sqlite()
                    try:
                        return fn(conn)
                    finally:
                        conn.close()
            conn = self._connect_sqlite()
            try:
                return fn(conn)
            finally:
                conn.close()

        # PostgreSQL path with automatic reconnect-and-retry on dropped serverless connections
        with self._lock:
            for attempt in range(2):
                if self._pg_conn is None or getattr(self._pg_conn, "closed", False):
                    self._pg_conn = self._connect_postgres()
                try:
                    result = fn(self._pg_conn)
                    # Always close any open read/write transaction so connections are NEVER left
                    # 'idle in transaction' holding locks across zero-downtime deploys!
                    try:
                        if self._pg_conn is not None and not getattr(self._pg_conn, "closed", False):
                            self._pg_conn.commit()
                    except AttributeError:
                        pass
                    return result
                except Exception as exc:
                    if attempt == 0 and _is_pg_connection_error(exc):
                        self._close_pg_conn_locked()
                        continue
                    try:
                        if self._pg_conn is not None and not getattr(self._pg_conn, "closed", False):
                            self._pg_conn.rollback()
                    except Exception:
                        self._close_pg_conn_locked()
                    raise
            raise RuntimeError("PostgreSQL 연결 재시도에 실패했습니다.")  # pragma: no cover

    def close(self) -> None:
        with self._lock:
            self._close_pg_conn_locked()

    def _init_db(self, auto_seed: bool) -> None:
        def _setup(conn: Any) -> bool:
            schema_ready = False
            if self.storage_backend == "sqlite":
                existing = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('transactions', 'settings')"
                ).fetchone()
                is_brand_new = existing is None
                id_col = "INTEGER PRIMARY KEY AUTOINCREMENT"
            else:
                # Lightweight lock-free probe: if all tables & migrated columns already exist,
                # skip ALL DDL so Render zero-downtime deploys acquire zero DDL locks!
                has_settings = False
                has_transactions = False
                has_tax_cols = False
                has_tax_policies = False

                try:
                    conn.execute("SELECT 1 FROM settings LIMIT 1").fetchone()
                    has_settings = True
                except Exception:
                    conn.rollback()

                try:
                    conn.execute("SELECT 1 FROM transactions LIMIT 1").fetchone()
                    has_transactions = True
                except Exception:
                    conn.rollback()

                if has_transactions:
                    try:
                        conn.execute("SELECT payment_method, tax_special_type FROM transactions LIMIT 1").fetchone()
                        has_tax_cols = True
                    except Exception:
                        conn.rollback()

                try:
                    conn.execute("SELECT 1 FROM tax_policies LIMIT 1").fetchone()
                    has_tax_policies = True
                except Exception:
                    conn.rollback()

                is_brand_new = not (has_settings or has_transactions)
                schema_ready = has_settings and has_transactions and has_tax_cols and has_tax_policies
                id_col = "SERIAL PRIMARY KEY"

            migrated_tax_cols = False
            if not schema_ready:
                if self.storage_backend == "postgresql":
                    # Bound any DDL lock wait so startup can never hang indefinitely
                    try:
                        conn.execute("SET LOCAL lock_timeout = '5s'")
                    except Exception:
                        conn.rollback()

                conn.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS transactions (
                        id {id_col},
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
                        created_at TEXT NOT NULL,
                        payment_method TEXT NOT NULL DEFAULT 'credit',
                        tax_special_type TEXT NOT NULL DEFAULT 'none'
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_tx_datetime ON transactions(tx_datetime DESC, id DESC)"
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_card ON transactions(card_company)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_category ON transactions(category)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_tx_is_demo ON transactions(is_demo)")

                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS settings (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS tax_policies (
                        year INTEGER PRIMARY KEY,
                        payload TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )

                # Non-destructive migration ONLY when columns are genuinely missing
                if self.storage_backend == "sqlite":
                    col_rows = conn.execute("PRAGMA table_info(transactions)").fetchall()
                    existing_cols = {_row_get(r, "name") for r in col_rows}
                    if "payment_method" not in existing_cols:
                        conn.execute(
                            "ALTER TABLE transactions ADD COLUMN payment_method TEXT NOT NULL DEFAULT 'credit'"
                        )
                        migrated_tax_cols = True
                    if "tax_special_type" not in existing_cols:
                        conn.execute(
                            "ALTER TABLE transactions ADD COLUMN tax_special_type TEXT NOT NULL DEFAULT 'none'"
                        )
                        migrated_tax_cols = True
                else:
                    pg_existing_cols: set[str] | None = None
                    try:
                        col_rows = conn.execute(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_schema = 'public' AND table_name = 'transactions'"
                        ).fetchall()
                        if col_rows:
                            pg_existing_cols = {str(_row_get(r, "column_name") or "") for r in col_rows}
                    except Exception:
                        conn.rollback()

                    if pg_existing_cols is not None:
                        if "payment_method" not in pg_existing_cols:
                            conn.execute(
                                "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS payment_method TEXT NOT NULL DEFAULT 'credit'"
                            )
                            migrated_tax_cols = True
                        if "tax_special_type" not in pg_existing_cols:
                            conn.execute(
                                "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS tax_special_type TEXT NOT NULL DEFAULT 'none'"
                            )
                            migrated_tax_cols = True
                    else:
                        # Fallback for minimal mock adapters without information_schema
                        try:
                            conn.execute("SELECT payment_method, tax_special_type FROM transactions LIMIT 1").fetchone()
                        except Exception:
                            conn.rollback()
                            for col_sql in (
                                "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS payment_method TEXT NOT NULL DEFAULT 'credit'",
                                "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS tax_special_type TEXT NOT NULL DEFAULT 'none'",
                            ):
                                try:
                                    conn.execute(col_sql)
                                    migrated_tax_cols = True
                                except Exception:
                                    conn.rollback()

                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_tx_payment_method ON transactions(payment_method)"
                )

            # Backfill existing demo rows if migrated or all demo rows still have default credit/none
            if not is_brand_new and (migrated_tax_cols or not schema_ready):
                demo_stats = conn.execute(
                    "SELECT COUNT(*) AS cnt, "
                    "SUM(CASE WHEN payment_method != 'credit' OR tax_special_type != 'none' THEN 1 ELSE 0 END) AS enriched "
                    "FROM transactions WHERE is_demo = 1"
                ).fetchone()
                if (
                    demo_stats
                    and int(_row_get(demo_stats, "cnt") or 0) > 0
                    and (migrated_tax_cols or int(_row_get(demo_stats, "enriched") or 0) == 0)
                ):
                    self._backfill_demo_tax_fields_locked(conn)

            env_webhook_token = (os.environ.get("WEBHOOK_TOKEN") or "").strip()
            env_require_token = (os.environ.get("REQUIRE_TOKEN") or "").strip().lower()
            is_cloud_env = bool(
                os.environ.get("RENDER")
                or os.environ.get("RENDER_EXTERNAL_URL")
                or (os.environ.get("APP_ENV") or "").strip().lower() == "cloud"
            )
            default_webhook_token = (
                env_webhook_token if (is_brand_new and env_webhook_token) else secrets.token_urlsafe(16)
            )
            default_require_token = (
                "true"
                if (
                    is_brand_new
                    and (
                        env_require_token in ("true", "1", "yes")
                        or (env_require_token == "" and is_cloud_env)
                    )
                )
                else "false"
            )

            defaults = {
                "webhook_token": default_webhook_token,
                "require_token": default_require_token,
                "monthly_budget": str(DEFAULT_MONTHLY_BUDGET),
                "annual_salary": str(DEFAULT_ANNUAL_SALARY),
                "children_count": str(DEFAULT_CHILDREN_COUNT),
                "cash_receipt_extra": str(DEFAULT_CASH_RECEIPT_EXTRA),
                "policy_feed_url": "",
                "pin_hash": "",
                "pin_salt": "",
                "pin_length": "4",
                "session_secret": secrets.token_hex(32),
                "gemini_api_key": "",
            }

            existing_keys: set[str] = set()
            if not is_brand_new:
                key_rows = conn.execute("SELECT key FROM settings").fetchall()
                existing_keys = {str(_row_get(r, "key") or "") for r in key_rows}

            missing_defaults = [(k, v) for k, v in defaults.items() if k not in existing_keys]
            if missing_defaults:
                ins_sql = self._sql("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO NOTHING")
                for key, value in missing_defaults:
                    conn.execute(ins_sql, (key, value))
            conn.commit()
            return is_brand_new

        is_brand_new = self._run_db(_setup, write=True)

        # Bootstrap PIN from APP_PIN env var if set and DB has no PIN yet
        env_app_pin = (os.environ.get("APP_PIN") or "").strip()
        if env_app_pin and not self.is_pin_enabled():
            try:
                self.set_pin(env_app_pin)
            except ValueError:
                pass

        if is_brand_new and auto_seed:
            self.seed_demo_data()

    def _backfill_demo_tax_fields_locked(self, conn: Any) -> None:
        """Deterministically backfill payment_method and tax_special_type on legacy demo rows."""
        rows = conn.execute(
            "SELECT id, card_company, merchant, category, raw_sms, payment_method, tax_special_type "
            "FROM transactions WHERE is_demo = 1 ORDER BY id ASC"
        ).fetchall()
        updates: list[tuple[str, str, int]] = []
        for idx, r in enumerate(rows):
            card = str(_row_get(r, "card_company") or "")
            merch = str(_row_get(r, "merchant") or "")
            cat = str(_row_get(r, "category") or "")
            pm = str(_row_get(r, "payment_method") or "credit")
            sp = str(_row_get(r, "tax_special_type") or "none")

            if pm == "credit":
                if card in ("카카오뱅크", "토스뱅크"):
                    pm = "debit"
                else:
                    bucket = idx % 20
                    if bucket == 19:
                        pm = "cash_receipt"
                    elif bucket in (2, 6, 11, 15):
                        pm = "debit"
                    else:
                        pm = "credit"

            if sp == "none":
                sp = classify_tax_special_type(merch, cat)

            updates.append((pm, sp, int(_row_get(r, "id"))))

        if updates:
            upd_sql = self._sql(
                "UPDATE transactions SET payment_method = ?, tax_special_type = ? WHERE id = ?"
            )
            if self.storage_backend == "sqlite":
                conn.executemany(upd_sql, updates)
            else:
                with conn.cursor() as cur:
                    cur.executemany(upd_sql, updates)

    def _upsert_setting_locked(self, conn: Any, key: str, value: str) -> None:
        conn.execute(
            self._sql(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"
            ),
            (key, value),
        )

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------
    def get_settings(self) -> dict[str, Any]:
        def _op(conn: Any) -> dict[str, Any]:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            raw = {str(_row_get(row, "key")): str(_row_get(row, "value")) for row in rows}
            token = raw.get("webhook_token") or secrets.token_urlsafe(16)
            require_token = str(raw.get("require_token", "false")).lower() in ("true", "1", "yes")
            try:
                monthly_budget = max(0, int(raw.get("monthly_budget", DEFAULT_MONTHLY_BUDGET)))
            except (TypeError, ValueError):
                monthly_budget = DEFAULT_MONTHLY_BUDGET
            try:
                annual_salary = max(0, int(raw.get("annual_salary", DEFAULT_ANNUAL_SALARY)))
            except (TypeError, ValueError):
                annual_salary = DEFAULT_ANNUAL_SALARY
            try:
                children_count = max(0, int(raw.get("children_count", DEFAULT_CHILDREN_COUNT)))
            except (TypeError, ValueError):
                children_count = DEFAULT_CHILDREN_COUNT
            try:
                cash_receipt_extra = max(0, int(raw.get("cash_receipt_extra", DEFAULT_CASH_RECEIPT_EXTRA)))
            except (TypeError, ValueError):
                cash_receipt_extra = DEFAULT_CASH_RECEIPT_EXTRA
            policy_feed_url = str(raw.get("policy_feed_url", "") or "").strip()
            pin_enabled = bool((raw.get("pin_hash") or "").strip())
            try:
                pin_length = int(raw.get("pin_length", 4))
                if pin_length < 4 or pin_length > 6:
                    pin_length = 4
            except (TypeError, ValueError):
                pin_length = 4
            # NEVER expose pin_hash, pin_salt, session_secret, or gemini_api_key!
            gemini_ocr_enabled = bool(
                (raw.get("gemini_api_key") or "").strip()
                or (os.environ.get("GEMINI_API_KEY") or "").strip()
            )
            return {
                "webhook_token": token,
                "require_token": require_token,
                "monthly_budget": monthly_budget,
                "annual_salary": annual_salary,
                "children_count": children_count,
                "cash_receipt_extra": cash_receipt_extra,
                "policy_feed_url": policy_feed_url,
                "pin_enabled": pin_enabled,
                "pin_length": pin_length,
                "gemini_ocr_enabled": gemini_ocr_enabled,
            }

        return self._run_db(_op, write=False)

    def get_gemini_api_key(self) -> str:
        """Return DB-configured Gemini API key if set, otherwise GEMINI_API_KEY env var."""
        def _op(conn: Any) -> str:
            row = conn.execute(
                self._sql("SELECT value FROM settings WHERE key = ?"), ("gemini_api_key",)
            ).fetchone()
            return str(_row_get(row, "value") or "").strip() if row else ""

        db_key = self._run_db(_op, write=False)
        if db_key:
            return db_key
        return (os.environ.get("GEMINI_API_KEY") or "").strip()

    # ------------------------------------------------------------------
    # PIN Auth & Session Secret
    # ------------------------------------------------------------------
    def is_pin_enabled(self) -> bool:
        def _op(conn: Any) -> bool:
            row = conn.execute(self._sql("SELECT value FROM settings WHERE key = ?"), ("pin_hash",)).fetchone()
            return bool(row and str(_row_get(row, "value") or "").strip())

        return self._run_db(_op, write=False)

    def get_pin_length(self) -> int:
        def _op(conn: Any) -> int:
            row = conn.execute(self._sql("SELECT value FROM settings WHERE key = ?"), ("pin_length",)).fetchone()
            if not row:
                return 4
            try:
                val = int(_row_get(row, "value"))
                return val if 4 <= val <= 6 else 4
            except (TypeError, ValueError):
                return 4

        return self._run_db(_op, write=False)

    def set_pin(self, pin: str) -> None:
        clean = str(pin or "").strip()
        if not (4 <= len(clean) <= 6 and clean.isascii() and clean.isdigit()):
            raise ValueError("PIN은 4~6자리 숫자여야 합니다.")
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", clean.encode("utf-8"), salt, 120_000).hex()

        def _op(conn: Any) -> None:
            self._upsert_setting_locked(conn, "pin_hash", digest)
            self._upsert_setting_locked(conn, "pin_salt", salt.hex())
            self._upsert_setting_locked(conn, "pin_length", str(len(clean)))
            conn.commit()

        self._run_db(_op, write=True)

    def disable_pin(self) -> None:
        def _op(conn: Any) -> None:
            self._upsert_setting_locked(conn, "pin_hash", "")
            self._upsert_setting_locked(conn, "pin_salt", "")
            self._upsert_setting_locked(conn, "pin_length", "4")
            conn.commit()

        self._run_db(_op, write=True)

    def verify_pin(self, pin: str) -> bool:
        if not isinstance(pin, str) or not pin:
            return False

        def _op(conn: Any) -> dict[str, str]:
            rows = conn.execute(
                "SELECT key, value FROM settings WHERE key IN ('pin_hash', 'pin_salt')"
            ).fetchall()
            return {str(_row_get(r, "key")): str(_row_get(r, "value") or "") for r in rows}

        data = self._run_db(_op, write=False)
        pin_hash = data.get("pin_hash", "").strip()
        pin_salt = data.get("pin_salt", "").strip()
        if not pin_hash or not pin_salt:
            return False
        try:
            salt_bytes = bytes.fromhex(pin_salt)
        except ValueError:
            return False
        candidate = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt_bytes, 120_000).hex()
        return hmac.compare_digest(candidate, pin_hash)

    def get_session_secret(self) -> str:
        def _op(conn: Any) -> str:
            row = conn.execute(
                self._sql("SELECT value FROM settings WHERE key = ?"), ("session_secret",)
            ).fetchone()
            if row and str(_row_get(row, "value") or "").strip():
                return str(_row_get(row, "value")).strip()
            secret = secrets.token_hex(32)
            self._upsert_setting_locked(conn, "session_secret", secret)
            conn.commit()
            return secret

        return self._run_db(_op, write=True)

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        def _op(conn: Any) -> None:
            if updates.get("regenerate_token"):
                self._upsert_setting_locked(conn, "webhook_token", secrets.token_urlsafe(16))
            elif "webhook_token" in updates and updates["webhook_token"] is not None:
                token = str(updates["webhook_token"]).strip()
                if token:
                    self._upsert_setting_locked(conn, "webhook_token", token)

            if "require_token" in updates and updates["require_token"] is not None:
                val = updates["require_token"]
                if isinstance(val, str):
                    bool_val = val.strip().lower() in ("true", "1", "yes")
                else:
                    bool_val = bool(val)
                self._upsert_setting_locked(conn, "require_token", "true" if bool_val else "false")

            if "monthly_budget" in updates and updates["monthly_budget"] not in (None, ""):
                budget = max(0, int(round(float(updates["monthly_budget"]))))
                self._upsert_setting_locked(conn, "monthly_budget", str(budget))

            if "annual_salary" in updates and updates["annual_salary"] not in (None, ""):
                salary = max(0, int(round(float(updates["annual_salary"]))))
                self._upsert_setting_locked(conn, "annual_salary", str(salary))

            if "children_count" in updates and updates["children_count"] not in (None, ""):
                children = max(0, int(round(float(updates["children_count"]))))
                self._upsert_setting_locked(conn, "children_count", str(children))

            if "cash_receipt_extra" in updates and updates["cash_receipt_extra"] not in (None, ""):
                cash_extra = max(0, int(round(float(updates["cash_receipt_extra"]))))
                self._upsert_setting_locked(conn, "cash_receipt_extra", str(cash_extra))

            if "policy_feed_url" in updates and updates["policy_feed_url"] is not None:
                feed_url = str(updates["policy_feed_url"]).strip()
                self._upsert_setting_locked(conn, "policy_feed_url", feed_url)

            if "gemini_api_key" in updates and updates["gemini_api_key"] is not None:
                gkey = str(updates["gemini_api_key"]).strip()
                self._upsert_setting_locked(conn, "gemini_api_key", gkey)

            conn.commit()

        self._run_db(_op, write=True)
        return self.get_settings()

    # ------------------------------------------------------------------
    # Tax Policy Overrides (Persistent across Render container restarts)
    # ------------------------------------------------------------------
    def get_all_tax_policy_overrides(self) -> dict[int, dict[str, Any]]:
        def _op(conn: Any) -> dict[int, dict[str, Any]]:
            rows = conn.execute("SELECT year, payload FROM tax_policies ORDER BY year ASC").fetchall()
            out: dict[int, dict[str, Any]] = {}
            for r in rows:
                try:
                    year = int(_row_get(r, "year"))
                    pol = json.loads(str(_row_get(r, "payload") or "{}"))
                    if isinstance(pol, dict):
                        out[year] = pol
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
            return out

        return self._run_db(_op, write=False)

    def save_tax_policy_override(self, year: int, policy: dict[str, Any]) -> None:
        now_iso = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        payload_str = json.dumps(policy, ensure_ascii=False)

        def _op(conn: Any) -> None:
            conn.execute(
                self._sql(
                    "INSERT INTO tax_policies (year, payload, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT (year) DO UPDATE SET payload = EXCLUDED.payload, updated_at = EXCLUDED.updated_at"
                ),
                (int(year), payload_str, now_iso),
            )
            conn.commit()

        self._run_db(_op, write=True)

    def delete_tax_policy_override(self, year: int) -> None:
        def _op(conn: Any) -> None:
            conn.execute(self._sql("DELETE FROM tax_policies WHERE year = ?"), (int(year),))
            conn.commit()

        self._run_db(_op, write=True)

    # ------------------------------------------------------------------
    # Metadata & Counts
    # ------------------------------------------------------------------
    def get_meta_stats(self) -> dict[str, Any]:
        def _op(conn: Any) -> dict[str, Any]:
            year_rows = conn.execute(
                "SELECT DISTINCT CAST(substr(tx_datetime, 1, 4) AS INTEGER) AS y "
                "FROM transactions WHERE length(tx_datetime) >= 4 ORDER BY y DESC"
            ).fetchall()
            available_years = [int(_row_get(r, "y")) for r in year_rows if _row_get(r, "y") is not None]
            current_year = dt.date.today().year
            if current_year not in available_years:
                available_years.append(current_year)
                available_years.sort(reverse=True)

            counts = conn.execute(
                "SELECT COUNT(*) AS total_count, "
                "COALESCE(SUM(CASE WHEN is_demo = 1 THEN 1 ELSE 0 END), 0) AS demo_count "
                "FROM transactions"
            ).fetchone()
            total_count = int(_row_get(counts, "total_count") or 0)
            demo_count = int(_row_get(counts, "demo_count") or 0)
            return {
                "available_years": available_years,
                "demo_count": demo_count,
                "total_count": total_count,
                "demo_mode": demo_count > 0,
            }

        return self._run_db(_op, write=False)

    # ------------------------------------------------------------------
    # Transactions CRUD
    # ------------------------------------------------------------------
    def get_transaction(self, tx_id: int) -> dict[str, Any] | None:
        def _op(conn: Any) -> dict[str, Any] | None:
            row = conn.execute(self._sql("SELECT * FROM transactions WHERE id = ?"), (tx_id,)).fetchone()
            return _row_to_dict(row) if row else None

        return self._run_db(_op, write=False)

    def get_by_dedup_hash(self, dedup_hash: str) -> dict[str, Any] | None:
        if not dedup_hash:
            return None

        def _op(conn: Any) -> dict[str, Any] | None:
            row = conn.execute(
                self._sql("SELECT * FROM transactions WHERE dedup_hash = ?"),
                (dedup_hash,),
            ).fetchone()
            return _row_to_dict(row) if row else None

        return self._run_db(_op, write=False)

    find_by_dedup_hash = get_by_dedup_hash

    def create_transaction(self, data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Insert a transaction. Returns (transaction_dict, is_duplicate)."""
        dedup_hash = data.get("dedup_hash")
        if dedup_hash is not None:
            dedup_hash = str(dedup_hash).strip() or None

        raw_amt_input = data.get("raw_amount")
        amt_input = data.get("amount")
        tx_type = str(data.get("tx_type") or "").strip().lower()

        if amt_input is None and raw_amt_input is None:
            raise ValueError("금액(amount)은 필수입니다.")

        if amt_input is not None:
            amt_val = int(round(float(amt_input)))
        else:
            amt_val = int(round(float(raw_amt_input)))

        if tx_type not in ("approval", "cancel"):
            tx_type = "cancel" if amt_val < 0 else "approval"

        raw_amount = abs(int(round(float(raw_amt_input)))) if raw_amt_input is not None else abs(amt_val)
        signed_amount = -raw_amount if tx_type == "cancel" else raw_amount

        card_company = str(data.get("card_company") or "기타").strip() or "기타"
        card_last4 = data.get("card_last4")
        if card_last4 is not None:
            card_last4 = str(card_last4).strip() or None
        currency = str(data.get("currency") or "KRW").strip().upper() or "KRW"
        merchant = str(data.get("merchant") or "").strip()
        if not merchant:
            raise ValueError("가맹점명(merchant)은 필수입니다.")
        category = str(data.get("category") or "기타").strip() or "기타"
        installment_months = max(0, int(data.get("installment_months") or 0))
        accumulated_amount = data.get("accumulated_amount")
        if accumulated_amount is not None and accumulated_amount != "":
            accumulated_amount = int(round(float(accumulated_amount)))
        else:
            accumulated_amount = None
        tx_datetime = normalize_iso_datetime(data.get("tx_datetime"))
        memo = str(data.get("memo") or "")
        raw_sms = str(data.get("raw_sms") or "")
        sender = str(data.get("sender") or "")
        is_demo = 1 if data.get("is_demo") else 0
        created_at = normalize_iso_datetime(data.get("created_at"))

        pm_raw = str(data.get("payment_method") or "").strip().lower()
        if pm_raw in VALID_PAYMENT_METHODS:
            payment_method = pm_raw
        else:
            payment_method = detect_payment_method(raw_sms or memo, card_company)

        sp_raw = str(data.get("tax_special_type") or "").strip().lower()
        if sp_raw in VALID_TAX_SPECIAL_TYPES:
            tax_special_type = sp_raw
        else:
            tax_special_type = classify_tax_special_type(merchant, category)

        params = (
            card_company,
            card_last4,
            signed_amount,
            raw_amount,
            currency,
            merchant,
            category,
            tx_type,
            installment_months,
            accumulated_amount,
            tx_datetime,
            memo,
            raw_sms,
            sender,
            dedup_hash,
            is_demo,
            created_at,
            payment_method,
            tax_special_type,
        )

        def _op(conn: Any) -> tuple[dict[str, Any], bool]:
            if dedup_hash:
                existing = conn.execute(
                    self._sql("SELECT * FROM transactions WHERE dedup_hash = ?"),
                    (dedup_hash,),
                ).fetchone()
                if existing:
                    return _row_to_dict(existing), True

            base_insert = (
                "INSERT INTO transactions ("
                "card_company, card_last4, amount, raw_amount, currency, "
                "merchant, category, tx_type, installment_months, "
                "accumulated_amount, tx_datetime, memo, raw_sms, sender, "
                "dedup_hash, is_demo, created_at, payment_method, tax_special_type"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            )
            try:
                if self.storage_backend == "postgresql":
                    cur = conn.execute(self._sql(base_insert + " RETURNING id"), params)
                    id_row = cur.fetchone()
                    new_id = int(_row_get(id_row, "id") if isinstance(id_row, dict) else id_row[0])
                else:
                    cur = conn.execute(base_insert, params)
                    new_id = int(cur.lastrowid)
                conn.commit()
                row = conn.execute(
                    self._sql("SELECT * FROM transactions WHERE id = ?"),
                    (new_id,),
                ).fetchone()
                return _row_to_dict(row), False
            except Exception as exc:
                if _is_integrity_error(exc) and dedup_hash:
                    conn.rollback()
                    existing = conn.execute(
                        self._sql("SELECT * FROM transactions WHERE dedup_hash = ?"),
                        (dedup_hash,),
                    ).fetchone()
                    if existing:
                        return _row_to_dict(existing), True
                raise

        return self._run_db(_op, write=True)

    insert_transaction = create_transaction

    def update_transaction(self, tx_id: int, updates: dict[str, Any]) -> dict[str, Any] | None:
        def _op(conn: Any) -> dict[str, Any] | None:
            existing_row = conn.execute(
                self._sql("SELECT * FROM transactions WHERE id = ?"),
                (tx_id,),
            ).fetchone()
            if not existing_row:
                return None
            existing = _row_to_dict(existing_row)

            filtered = {k: v for k, v in updates.items() if k in ALLOWED_UPDATE_FIELDS}
            if not filtered:
                return existing

            new_fields: dict[str, Any] = {}

            if "merchant" in filtered:
                merchant = str(filtered["merchant"] or "").strip()
                if not merchant:
                    raise ValueError("가맹점명은 비어 있을 수 없습니다.")
                new_fields["merchant"] = merchant

            if "category" in filtered:
                cat = str(filtered["category"] or "").strip()
                if cat:
                    new_fields["category"] = cat

            if "card_company" in filtered:
                card = str(filtered["card_company"] or "").strip()
                if card:
                    new_fields["card_company"] = card

            if "card_last4" in filtered:
                val = filtered["card_last4"]
                new_fields["card_last4"] = str(val).strip() if val else None

            if "installment_months" in filtered and filtered["installment_months"] is not None:
                new_fields["installment_months"] = max(0, int(filtered["installment_months"] or 0))

            if "tx_datetime" in filtered and filtered["tx_datetime"]:
                new_fields["tx_datetime"] = normalize_iso_datetime(str(filtered["tx_datetime"]))

            if "memo" in filtered and filtered["memo"] is not None:
                new_fields["memo"] = str(filtered["memo"])

            if "payment_method" in filtered and filtered["payment_method"] is not None:
                pm = str(filtered["payment_method"]).strip().lower()
                if pm not in VALID_PAYMENT_METHODS:
                    raise ValueError(f"유효하지 않은 결제수단입니다: {pm}")
                new_fields["payment_method"] = pm

            if "tax_special_type" in filtered and filtered["tax_special_type"] is not None:
                sp = str(filtered["tax_special_type"]).strip().lower()
                if sp not in VALID_TAX_SPECIAL_TYPES:
                    raise ValueError(f"유효하지 않은 소득공제 특수유형입니다: {sp}")
                new_fields["tax_special_type"] = sp

            # Keep tx_type, amount, and raw_amount strictly consistent.
            has_type = "tx_type" in filtered and filtered["tx_type"] in ("approval", "cancel")
            has_amount = "amount" in filtered and filtered["amount"] is not None

            if has_type or has_amount:
                if has_type:
                    tx_type = str(filtered["tx_type"])
                else:
                    amt_num = int(round(float(filtered["amount"])))
                    if amt_num < 0:
                        tx_type = "cancel"
                    else:
                        tx_type = existing["tx_type"]

                if has_amount:
                    raw_amount = abs(int(round(float(filtered["amount"]))))
                else:
                    raw_amount = abs(int(existing["raw_amount"]))

                signed_amount = -raw_amount if tx_type == "cancel" else raw_amount
                new_fields["tx_type"] = tx_type
                new_fields["raw_amount"] = raw_amount
                new_fields["amount"] = signed_amount

            if not new_fields:
                return existing

            set_clause = ", ".join(f"{col} = ?" for col in new_fields)
            params = list(new_fields.values()) + [tx_id]
            conn.execute(self._sql(f"UPDATE transactions SET {set_clause} WHERE id = ?"), params)
            conn.commit()

            updated_row = conn.execute(
                self._sql("SELECT * FROM transactions WHERE id = ?"),
                (tx_id,),
            ).fetchone()
            return _row_to_dict(updated_row) if updated_row else None

        return self._run_db(_op, write=True)

    def delete_transaction(self, tx_id: int) -> bool:
        def _op(conn: Any) -> bool:
            cur = conn.execute(self._sql("DELETE FROM transactions WHERE id = ?"), (tx_id,))
            conn.commit()
            return (cur.rowcount or 0) > 0

        return self._run_db(_op, write=True)

    def list_transactions(
        self,
        year: int | None = None,
        month: int | None = None,
        quarter: int | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        card: str | None = None,
        category: str | None = None,
        payment_method: str | None = None,
        q: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        clauses: list[str] = []
        params: list[Any] = []

        if date_from:
            df = date_from.strip()[:10]
            if len(df) == 10:
                clauses.append("substr(tx_datetime, 1, 10) >= ?")
                params.append(df)

        if date_to:
            dt_str = date_to.strip()[:10]
            if len(dt_str) == 10:
                clauses.append("substr(tx_datetime, 1, 10) <= ?")
                params.append(dt_str)

        if year is not None:
            clauses.append("substr(tx_datetime, 1, 4) = ?")
            params.append(f"{year:04d}")

        if month is not None:
            clauses.append("substr(tx_datetime, 6, 2) = ?")
            params.append(f"{month:02d}")
        elif quarter is not None and quarter in QUARTER_MONTHS:
            months = QUARTER_MONTHS[quarter]
            clauses.append("substr(tx_datetime, 6, 2) IN (?, ?, ?)")
            params.extend(months)

        if card:
            clauses.append("card_company = ?")
            params.append(card)

        if category:
            clauses.append("category = ?")
            params.append(category)

        if payment_method:
            pm = payment_method.strip().lower()
            if pm in VALID_PAYMENT_METHODS:
                clauses.append("payment_method = ?")
                params.append(pm)

        if q:
            like = f"%{q}%"
            clauses.append(
                "(LOWER(merchant) LIKE LOWER(?) OR LOWER(card_company) LIKE LOWER(?) "
                "OR LOWER(category) LIKE LOWER(?) OR LOWER(memo) LIKE LOWER(?) "
                "OR LOWER(raw_sms) LIKE LOWER(?))"
            )
            params.extend([like, like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        safe_limit = max(1, min(1000, int(limit)))
        safe_offset = max(0, int(offset))

        def _op(conn: Any) -> dict[str, Any]:
            agg = conn.execute(
                self._sql(
                    f"SELECT COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS total_amt "
                    f"FROM transactions {where_sql}"
                ),
                params,
            ).fetchone()
            total = int(_row_get(agg, "cnt") or 0)
            sum_amount = int(_row_get(agg, "total_amt") or 0)

            rows = conn.execute(
                self._sql(
                    f"SELECT * FROM transactions {where_sql} "
                    f"ORDER BY tx_datetime DESC, id DESC LIMIT ? OFFSET ?"
                ),
                [*params, safe_limit, safe_offset],
            ).fetchall()
            items = [_row_to_dict(r) for r in rows]
            return {
                "items": items,
                "total": total,
                "sum_amount": sum_amount,
            }

        return self._run_db(_op, write=False)

    def fetch_transactions_for_years(self, years: list[int] | None = None) -> list[dict[str, Any]]:
        """Fetch transactions efficiently for analytics and tax calculations."""

        def _op(conn: Any) -> list[dict[str, Any]]:
            if years:
                placeholders = ", ".join("?" for _ in years)
                year_strs = [f"{y:04d}" for y in years]
                rows = conn.execute(
                    self._sql(
                        f"SELECT id, card_company, amount, raw_amount, merchant, category, "
                        f"tx_type, tx_datetime, payment_method, tax_special_type FROM transactions "
                        f"WHERE substr(tx_datetime, 1, 4) IN ({placeholders})"
                    ),
                    year_strs,
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, card_company, amount, raw_amount, merchant, category, "
                    "tx_type, tx_datetime, payment_method, tax_special_type FROM transactions"
                ).fetchall()
            return [dict(r) for r in rows]

        return self._run_db(_op, write=False)

    # ------------------------------------------------------------------
    # Demo Data Seeding & Reset
    # ------------------------------------------------------------------
    def seed_demo_data(self) -> int:
        """Seed ~3 years (2024~2026) of realistic Korean card transactions marked is_demo=1."""
        rng = random.Random(20261230)
        today = dt.date.today()

        merchants = DEMO_MERCHANTS
        merchant_weights = [m[4] for m in merchants]
        cards = DEMO_CARDS
        card_weights = [c[2] for c in cards]

        month_seasonality = {
            1: 1.06,
            2: 0.90,
            3: 0.96,
            4: 0.98,
            5: 1.12,
            6: 0.97,
            7: 1.08,
            8: 1.11,
            9: 1.09,
            10: 1.01,
            11: 1.05,
            12: 1.16,
        }
        year_scale = {
            2024: 0.91,
            2025: 0.97,
            2026: 1.03,
        }

        now_iso = dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        records: list[tuple[Any, ...]] = []
        seq = 0

        for year in (2024, 2025, 2026):
            max_month = today.month if year == today.year else 12
            if year > today.year:
                continue

            for month in range(1, max_month + 1):
                days_in_month = calendar.monthrange(year, month)[1]
                max_day = (
                    min(days_in_month, today.day)
                    if (year == today.year and month == today.month)
                    else days_in_month
                )

                # 1) Recurring fixed subscriptions
                for merch, cat, amt, card_name, last4, bill_day in RECURRING_SUBSCRIPTIONS:
                    if bill_day > max_day:
                        continue
                    seq += 1
                    tx_dt = f"{year:04d}-{month:02d}-{bill_day:02d}T09:{(seq % 50):02d}:00"
                    dedup = hashlib.sha256(f"demo:{seq}:{tx_dt}:{merch}:{amt}".encode()).hexdigest()
                    pm = "debit" if card_name in ("카카오뱅크", "토스뱅크") else "credit"
                    sp = classify_tax_special_type(merch, cat)
                    raw_sms = (
                        f"[Web발신] {card_name}({last4}) 승인 {amt:,}원 일시불 "
                        f"{month:02d}/{bill_day:02d} 09:{(seq % 50):02d} {merch}"
                    )
                    records.append(
                        (
                            card_name,
                            last4,
                            amt,
                            amt,
                            "KRW",
                            merch,
                            cat,
                            "approval",
                            0,
                            None,
                            tx_dt,
                            "정기결제",
                            raw_sms,
                            "1544-7200",
                            dedup,
                            1,
                            now_iso,
                            pm,
                            sp,
                        )
                    )

                # 2) Variable realistic transactions for the month
                base_tx_count = 22 if year == 2024 else (28 if year == 2025 else 32)
                season_mult = month_seasonality[month] * year_scale[year]
                tx_count = max(14, int(round(base_tx_count * season_mult + rng.randint(-3, 3))))
                if max_day < days_in_month:
                    tx_count = max(6, int(round(tx_count * (max_day / days_in_month))))

                month_approvals: list[tuple[str, str, int, str, str, int, str, str, str]] = []

                for _ in range(tx_count):
                    seq += 1
                    merch, cat, lo, hi, _, inst_ok = rng.choices(merchants, weights=merchant_weights, k=1)[0]
                    card_name, last4, _ = rng.choices(cards, weights=card_weights, k=1)[0]

                    raw_val = int(rng.uniform(lo, hi) * season_mult)
                    amt = _round_krw(raw_val)
                    inst = 0
                    if inst_ok and amt >= 100000 and rng.random() < 0.35:
                        inst = rng.choice([2, 3, 6])

                    if inst > 0:
                        pm = "credit"
                    elif card_name in ("카카오뱅크", "토스뱅크"):
                        pm = "debit"
                    else:
                        roll = rng.random()
                        if roll < 0.055:
                            pm = "cash_receipt"
                        elif roll < 0.27:
                            pm = "debit"
                        else:
                            pm = "credit"

                    sp = classify_tax_special_type(merch, cat)

                    day = rng.randint(1, max_day)
                    hour = rng.randint(8, 22)
                    minute = rng.randint(0, 59)
                    second = rng.randint(0, 59)
                    tx_dt = f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}"
                    dedup = hashlib.sha256(f"demo:{seq}:{tx_dt}:{card_name}:{merch}:{amt}".encode()).hexdigest()
                    inst_str = f"{inst}개월" if inst > 0 else "일시불"
                    if pm == "cash_receipt":
                        raw_sms = (
                            f"[Web발신] 현금영수증 승인 {amt:,}원 "
                            f"{month:02d}/{day:02d} {hour:02d}:{minute:02d} {merch}"
                        )
                    elif pm == "debit":
                        raw_sms = (
                            f"[Web발신] {card_name} 체크({last4}) 승인 {amt:,}원 "
                            f"{month:02d}/{day:02d} {hour:02d}:{minute:02d} {merch}"
                        )
                    else:
                        raw_sms = (
                            f"[Web발신] {card_name}({last4}) 승인 {amt:,}원 {inst_str} "
                            f"{month:02d}/{day:02d} {hour:02d}:{minute:02d} {merch}"
                        )
                    records.append(
                        (
                            card_name,
                            last4,
                            amt,
                            amt,
                            "KRW",
                            merch,
                            cat,
                            "approval",
                            inst,
                            None,
                            tx_dt,
                            "",
                            raw_sms,
                            "",
                            dedup,
                            1,
                            now_iso,
                            pm,
                            sp,
                        )
                    )
                    if cat in ("쇼핑/생활", "식비", "여가/여행") and amt >= 18000:
                        month_approvals.append((card_name, last4, amt, merch, cat, day, tx_dt, pm, sp))

                # 3) Occasional realistic cancellation
                should_cancel = (year == today.year and month == today.month) or (rng.random() < 0.55)
                if should_cancel and month_approvals:
                    seq += 1
                    card_name, last4, amt, merch, cat, orig_day, _, pm, sp = rng.choice(month_approvals)
                    cancel_day = min(max_day, orig_day + rng.randint(0, 2))
                    cancel_hour = rng.randint(10, 21)
                    cancel_min = rng.randint(0, 59)
                    tx_dt = f"{year:04d}-{month:02d}-{cancel_day:02d}T{cancel_hour:02d}:{cancel_min:02d}:00"
                    dedup = hashlib.sha256(f"demo:cancel:{seq}:{tx_dt}:{merch}:{amt}".encode()).hexdigest()
                    raw_sms = (
                        f"[Web발신] {card_name}({last4}) 승인취소 -{amt:,}원 "
                        f"{month:02d}/{cancel_day:02d} {cancel_hour:02d}:{cancel_min:02d} {merch}"
                    )
                    records.append(
                        (
                            card_name,
                            last4,
                            -amt,
                            amt,
                            "KRW",
                            merch,
                            cat,
                            "cancel",
                            0,
                            None,
                            tx_dt,
                            "결제 취소",
                            raw_sms,
                            "",
                            dedup,
                            1,
                            now_iso,
                            pm,
                            sp,
                        )
                    )

        insert_sql = self._sql(
            """
            INSERT INTO transactions (
                card_company, card_last4, amount, raw_amount, currency,
                merchant, category, tx_type, installment_months,
                accumulated_amount, tx_datetime, memo, raw_sms, sender,
                dedup_hash, is_demo, created_at,
                payment_method, tax_special_type
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
        )

        def _op(conn: Any) -> int:
            conn.execute("DELETE FROM transactions WHERE is_demo = 1")
            if self.storage_backend == "sqlite":
                conn.executemany(insert_sql, records)
            else:
                with conn.cursor() as cur:
                    cur.executemany(insert_sql, records)
            conn.commit()
            return len(records)

        return self._run_db(_op, write=True)

    def clear_demo_data(self, clear_all: bool = False) -> int:
        def _op(conn: Any) -> int:
            if clear_all:
                cur = conn.execute("DELETE FROM transactions")
            else:
                cur = conn.execute("DELETE FROM transactions WHERE is_demo = 1")
            conn.commit()
            return int(cur.rowcount or 0)

        return self._run_db(_op, write=True)
