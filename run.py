#!/usr/bin/env python3
"""CLI entry point for the iPhone Card Ledger PWA server (카드한눈)."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from pathlib import Path

from backend.server import create_server


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="카드한눈 — 아이폰 카드 승인 문자 실시간 가계부 PWA 서버",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("HOST", "0.0.0.0"),
        help="바인딩 호스트 주소 (기본값: HOST 환경변수 또는 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=_env_int("PORT", 8080),
        help="서버 포트 번호 (기본값: PORT 환경변수 또는 8080)",
    )
    parser.add_argument(
        "--db",
        default=os.environ.get("DB_PATH", "data/ledger.db"),
        help="SQLite 데이터베이스 파일 경로 (기본값: DB_PATH 환경변수 또는 data/ledger.db)",
    )
    parser.add_argument(
        "--no-seed",
        action="store_true",
        help="최초 실행 시 샘플 데모 데이터를 자동 생성하지 않습니다.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="HTTP 요청 로그 출력을 숨깁니다.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    db_path = Path(args.db)
    database_url = (os.environ.get("DATABASE_URL") or "").strip() or None
    server = create_server(
        host=args.host,
        port=args.port,
        db_path=db_path,
        auto_seed=not args.no_seed,
        quiet=args.quiet,
        database_url=database_url,
    )

    actual_port = server.server_address[1]
    lan_ip = server.get_current_lan_ip()
    settings = server.db.get_settings()
    stats = server.db.get_meta_stats()
    db_desc = (
        f"PostgreSQL 영구 DB (총 {stats['total_count']}건)"
        if server.db.storage_backend == "postgresql"
        else f"{db_path.resolve()} (SQLite, 총 {stats['total_count']}건)"
    )

    banner = f"""
============================================================
  💳 카드한눈 (iPhone Card Ledger PWA) 서버 실행 중
============================================================
  • 로컬 접속 (Mac)      : http://127.0.0.1:{actual_port}
  • 아이폰 접속 (Wi-Fi)  : http://{lan_ip}:{actual_port}
  • 단축어 웹훅 URL      : http://{lan_ip}:{actual_port}/api/sms
  • 보안 토큰 (X-API-Key): {settings['webhook_token']} (인증 {'ON' if settings['require_token'] else 'OFF'})
  • 데이터베이스         : {db_desc}
  • 프로세스 PID         : {os.getpid()}
------------------------------------------------------------
  💡 아이폰 Safari에서 위 Wi-Fi 주소로 접속 후
     [공유 → 홈 화면에 추가]로 앱처럼 사용하세요.
  🛡️ Mac 상시 실행 등록: ./scripts/install_service.sh
  🛑 종료하려면 Ctrl+C를 누르세요.
============================================================
""".strip("\n")
    print(banner, flush=True)

    # Ignore SIGHUP so closing a terminal session never terminates the server.
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, signal.SIG_IGN)

    def _handle_sigterm(signum: int, frame: object) -> None:
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, _handle_sigterm)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n서버를 안전하게 종료합니다...", flush=True)
    finally:
        server.server_close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
