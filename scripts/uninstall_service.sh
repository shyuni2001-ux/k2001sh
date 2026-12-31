#!/usr/bin/env bash
set -euo pipefail

LABEL="com.cardglance.server"
PLIST_PATH="$HOME/Library/LaunchAgents/${LABEL}.plist"
UID_NUM="$(id -u)"

echo "🛑 카드한눈 macOS 상시 실행 서비스(${LABEL})를 중지 및 해제합니다..."

/bin/launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
if [[ -f "$PLIST_PATH" ]]; then
  /bin/launchctl unload "$PLIST_PATH" 2>/dev/null || true
  rm -f "$PLIST_PATH"
  echo "✅ 제거 완료: ${PLIST_PATH}"
else
  echo "ℹ️  등록된 plist 파일이 없습니다: ${PLIST_PATH}"
fi

echo "✅ 상시 실행 서비스가 해제되었습니다. (데이터베이스 data/ledger.db는 보존됩니다.)"
