#!/usr/bin/env bash
set -euo pipefail

LABEL="com.cardglance.server"
PORT="${PORT:-8080}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PLIST_PATH="$HOME/Library/LaunchAgents/${LABEL}.plist"
LOG_OUT="$REPO_DIR/data/server.log"
LOG_ERR="$REPO_DIR/data/server.err.log"

LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "127.0.0.1")"

echo "============================================================"
echo "  📊 카드한눈 상시 실행 서비스 상태 (${LABEL})"
echo "============================================================"

if [[ -f "$PLIST_PATH" ]]; then
  echo "  • Plist 등록 상태  : 등록됨 (${PLIST_PATH})"
else
  echo "  • Plist 등록 상태  : 미등록 (./scripts/install_service.sh 실행 필요)"
fi

if /bin/launchctl list "$LABEL" >/dev/null 2>&1; then
  SERVICE_PID="$(/bin/launchctl list "$LABEL" 2>/dev/null | awk -F'= ' '/"PID"/ {gsub(/[^0-9]/, "", $2); print $2}' || true)"
  echo "  • launchd 상태     : 로드됨 (PID: ${SERVICE_PID:-대기/확인불가})"
else
  echo "  • launchd 상태     : 미실행"
fi

if HEALTH_JSON="$(curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/api/health" 2>/dev/null)"; then
  echo "  • HTTP 헬스체크    : ✅ 정상 (${HEALTH_JSON})"
else
  echo "  • HTTP 헬스체크    : ❌ 응답 없음 (http://127.0.0.1:${PORT}/api/health)"
fi

echo "  • 현재 Mac Wi-Fi IP: ${LAN_IP}"
echo "  • 아이폰 접속 URL  : http://${LAN_IP}:${PORT}"
echo "  • 단축어 웹훅 URL  : http://${LAN_IP}:${PORT}/api/sms"
echo "------------------------------------------------------------"

if [[ -f "$LOG_OUT" ]]; then
  echo "  📄 최근 표준 로그 (${LOG_OUT}):"
  tail -n 10 "$LOG_OUT" | sed 's/^/    /'
else
  echo "  📄 표준 로그 파일 없음: ${LOG_OUT}"
fi

if [[ -f "$LOG_ERR" && -s "$LOG_ERR" ]]; then
  echo "------------------------------------------------------------"
  echo "  ⚠️  최근 오류 로그 (${LOG_ERR}):"
  tail -n 10 "$LOG_ERR" | sed 's/^/    /'
fi
echo "============================================================"
