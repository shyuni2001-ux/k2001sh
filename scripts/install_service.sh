#!/usr/bin/env bash
set -euo pipefail

LABEL="com.cardglance.server"
PORT="${PORT:-8080}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
DATA_DIR="$REPO_DIR/data"
LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
PLIST_PATH="$LAUNCH_AGENTS_DIR/${LABEL}.plist"
LOG_OUT="$DATA_DIR/server.log"
LOG_ERR="$DATA_DIR/server.err.log"

# Detect Python 3 binary (prefer >= 3.11)
PYTHON_BIN=""
for candidate in "$(command -v python3 2>/dev/null || true)" \
  "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3" \
  "/opt/homebrew/bin/python3" \
  "/usr/local/bin/python3" \
  "/usr/bin/python3"; do
  if [[ -n "$candidate" && -x "$candidate" ]]; then
    if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      PYTHON_BIN="$candidate"
      break
    fi
    if [[ -z "$PYTHON_BIN" ]]; then
      PYTHON_BIN="$candidate"
    fi
  fi
done

if [[ -z "$PYTHON_BIN" ]]; then
  echo "❌ python3 실행 파일을 찾을 수 없습니다. Python 3.11 이상을 설치해 주세요." >&2
  exit 1
fi

mkdir -p "$DATA_DIR" "$LAUNCH_AGENTS_DIR"

# XML-escape helper for paths
xml_escape() {
  printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'
}

ESC_PYTHON="$(xml_escape "$PYTHON_BIN")"
ESC_RUN_PY="$(xml_escape "$REPO_DIR/run.py")"
ESC_REPO_DIR="$(xml_escape "$REPO_DIR")"
ESC_LOG_OUT="$(xml_escape "$LOG_OUT")"
ESC_LOG_ERR="$(xml_escape "$LOG_ERR")"

cat > "$PLIST_PATH" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${ESC_PYTHON}</string>
    <string>${ESC_RUN_PY}</string>
    <string>--host</string>
    <string>0.0.0.0</string>
    <string>--port</string>
    <string>${PORT}</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${ESC_REPO_DIR}</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PYTHONUNBUFFERED</key>
    <string>1</string>
    <key>LANG</key>
    <string>ko_KR.UTF-8</string>
  </dict>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ThrottleInterval</key>
  <integer>3</integer>
  <key>StandardOutPath</key>
  <string>${ESC_LOG_OUT}</string>
  <key>StandardErrorPath</key>
  <string>${ESC_LOG_ERR}</string>
</dict>
</plist>
EOF

UID_NUM="$(id -u)"

# Unload any previous service instance cleanly and wait briefly for launchd teardown
/bin/launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || \
  /bin/launchctl unload "$PLIST_PATH" 2>/dev/null || true
sleep 1

# Bootstrap new LaunchAgent (with fallback to kickstart / legacy load -w)
if ! /bin/launchctl bootstrap "gui/${UID_NUM}" "$PLIST_PATH" 2>/dev/null; then
  sleep 1
  /bin/launchctl bootstrap "gui/${UID_NUM}" "$PLIST_PATH" 2>/dev/null || \
    /bin/launchctl kickstart -k "gui/${UID_NUM}/${LABEL}" 2>/dev/null || \
    /bin/launchctl load -w "$PLIST_PATH"
fi

sleep 2

# Detect current Mac Wi-Fi LAN IP
LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
if [[ -z "$LAN_IP" ]]; then
  LAN_IP="$("$PYTHON_BIN" -c 'import sys; sys.path.insert(0, sys.argv[1]); from backend.server import get_lan_ip; print(get_lan_ip())' "$REPO_DIR" 2>/dev/null || echo "127.0.0.1")"
fi

echo "============================================================"
echo "  🛡️ 카드한눈 macOS 상시 실행 서비스 등록 완료 (${LABEL})"
echo "============================================================"
echo "  • Python 실행 경로 : ${PYTHON_BIN}"
echo "  • Plist 파일       : ${PLIST_PATH}"
echo "  • Mac 접속 URL     : http://127.0.0.1:${PORT}"
echo "  • 아이폰 Wi-Fi URL : http://${LAN_IP}:${PORT}"
echo "  • 단축어 웹훅 URL  : http://${LAN_IP}:${PORT}/api/sms"
echo "  • 표준 로그        : ${LOG_OUT}"
echo "  • 오류 로그        : ${LOG_ERR}"
echo "------------------------------------------------------------"

if HEALTH_JSON="$(curl -fsS --max-time 3 "http://127.0.0.1:${PORT}/api/health" 2>/dev/null)"; then
  echo "  ✅ 헬스체크 통과: ${HEALTH_JSON}"
else
  echo "  ⚠️  http://127.0.0.1:${PORT}/api/health 응답 확인 실패."
  echo "     잠시 후 ./scripts/status_service.sh 로 상태 및 로그를 확인해 주세요."
fi
echo "============================================================"
