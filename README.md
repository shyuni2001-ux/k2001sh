# 💳 카드한눈 — 아이폰 카드 승인 문자 실시간 가계부 PWA

외부 라이브러리 설치 없이 **Python 3.11 표준 라이브러리**와 **SQLite**만으로 동작하는 아이폰 카드 가계부 PWA입니다.
카드 승인 문자가 아이폰에 도착하면 **iOS 단축어 자동화**를 통해 즉시 반영되며, **월간 · 분기 · 연간** 지출 비교, **쉬운 연말정산 소득공제 & 차기년도 시뮬레이터**, **앱 PIN 잠금 보안**, **오프라인 단독 실행 & 자동 동기화**를 지원합니다.

---

## 1. GitHub → Render 3분 클라우드 24시간 HTTPS 배포 가이드 (추천)

Mac이 꺼져 있어도 아이폰 5G/LTE에서 24시간 안전하게 접속하고, 카드 승인 문자를 언제 어디서나 자동 수신할 수 있습니다.

1. **GitHub에 저장소 올리기**
   - `.gitignore`가 개인 DB(`data/*.db*`)와 로그(`data/*.log`)를 자동으로 제외합니다.
   - GitHub에 새 **Private(비공개)** 저장소를 만들고 이 폴더를 푸시합니다.
2. **Render Blueprint 연결**
   - [Render](https://render.com) 로그인 → **New + → Blueprint** 클릭 → GitHub 저장소 선택
   - 저장소의 `render.yaml`과 `Dockerfile`이 자동 인식되어 다음 항목이 한 번에 구성됩니다:
     - **HTTPS 전용 도메인**: `https://<앱이름>.onrender.com`
     - **영구 디스크 (`/var/data/ledger.db`)**: 서버 재시작·재배포 시에도 가계부 데이터 영구 보관
     - **웹훅 보안 토큰 자동 생성**: `REQUIRE_TOKEN=true`, `WEBHOOK_TOKEN` 자동 발급
3. *(선택)* **배포 즉시 PIN 잠금 켜기**
   - Render 서비스 → **Environment**에서 `APP_PIN` 환경변수에 4~6자리 숫자(예: `1234`)를 넣거나, 배포 후 앱의 **[연동] → [앱 보안 (PIN 잠금)]**에서 바로 설정할 수 있습니다.
4. **아이폰에 앱 추가 & 단축어 연동**
   - 아이폰 **Safari**에서 `https://<앱이름>.onrender.com` 접속 → **공유(□↑) → 홈 화면에 추가**
   - 앱의 **[연동]** 탭에서 자동 감지된 `https://<앱이름>.onrender.com/api/sms` 주소와 `X-API-Key` 토큰을 복사해 iOS 단축어에 붙여넣으면 완료!

> **무료 플랜($0)으로 영구 저장 + 무중단 운영하기 (Neon / Supabase + Keep-Alive)**:
> 1. [Neon](https://neon.tech) 또는 [Supabase](https://supabase.com)에서 무료 PostgreSQL 데이터베이스를 생성하고 연결 문자열(`postgresql://...`)을 복사합니다.
> 2. Render 서비스 → **Environment**에 `DATABASE_URL` 환경변수로 붙여넣고 저장하면 거래 내역, PIN 설정, 연말정산 세법 정책 수정사항이 모두 PostgreSQL에 영구 보관됩니다 (`postgres://` 자동 변환 및 원격 `sslmode=require` 자동 적용).
> 3. 포함된 `.github/workflows/keep-alive.yml`이 10분마다 `/api/health`를 호출해 Render 무료 인스턴스가 절전되지 않도록 유지합니다. (기본 URL이 다른 경우 GitHub 저장소 **Settings → Secrets and variables → Actions → Variables**에 `APP_HEALTH_URL`을 등록하세요.)

---

## 2. 앱 보안 (PIN 잠금) 설정 안내

외부 HTTPS 환경에서 내 금융 내역을 나만 볼 수 있도록 **4~6자리 PIN 잠금**을 지원합니다.

- **설정/변경/해제**: 앱 하단 **[연동] → [앱 보안 (PIN 잠금)]**에서 4~6자리 숫자 PIN을 설정할 수 있습니다.
- **세션 보호**: PBKDF2-HMAC-SHA256(120,000회) 해시 + `HttpOnly` 서명 쿠키(30일 유지, HTTPS 환경에서는 `Secure` 자동 적용)로 보호됩니다.
- **무차별 대입 차단**: PIN을 5회 연속 틀리면 해당 IP가 60초간 자동 차단(`429`)됩니다.
- **단축어 웹훅 독립 유지**: PIN 잠금이 켜져 있어도 iOS 단축어의 `POST /api/sms` 웹훅은 별도의 `X-API-Key` 토큰 인증으로 정상 수신됩니다.

---

## 3. Mac에서 상시 실행하기 (로컬 Wi-Fi 전용)

클라우드 없이 집 Wi-Fi에서만 사용하려면 macOS `launchd` 서비스로 등록해 재부팅 후에도 자동 실행되게 할 수 있습니다.

```bash
./scripts/install_service.sh
```

관리 명령어:
```bash
# 실행 상태, 헬스체크, 현재 아이폰 Wi-Fi 접속 주소 및 최근 로그 확인
./scripts/status_service.sh

# 상시 실행 서비스 중지 및 해제 (data/ledger.db 데이터는 보존됨)
./scripts/uninstall_service.sh
```

> 일회성 실행: `python3 run.py` (`--host`, `--port`, `--db`, 또는 `HOST`/`PORT`/`DB_PATH` 환경변수 지원)

---

## 4. 아이폰 단축어(Shortcuts) 카드 문자 자동 수신 설정 (1분)

1. 아이폰 **단축어** 앱 → 하단 **자동화** 탭 → **+** → **메시지** 선택
2. **메시지 포함 내용**에 `원` 또는 `승인` 입력 → **즉시 실행** 선택 → **다음** → **새로운 빈 자동화**
3. **동작 추가** → **URL의 콘텐츠 가져오기** 선택 후 아래 값 입력:
   - **URL**: `https://<앱이름>.onrender.com/api/sms` *(로컬 Mac 사용 시 `http://<Mac-LAN-IP>:8080/api/sms`)*
   - **방법**: `POST`
   - **요청 본문**: `JSON` → 새 텍스트 필드: 키 `text`, 값 **단축어 입력**
   - **헤더**: 키 `X-API-Key`, 값 **[연동] 탭의 보안 토큰**
4. **완료**를 누르면 설정 끝!

---

## 5. 사진(스크린샷) 다건 자동 업로드 (OCR)

문자 테스트 탭 상단에서 카드 승인 문자 캡처 또는 카드사 이용내역 스크린샷(1건~여러 건 포함, 최대 10장 동시 선택)을 올리면 자동으로 텍스트를 인식해 등록합니다.

- **로컬 Mac**: macOS 내장 **Apple Vision** (`backend/mac_ocr.swift` 자동 컴파일, 한국어 고정밀 인식)
- **Render Linux Docker**: `Dockerfile`에 내장된 **Tesseract (`kor+eng`) + Pillow 다크모드 자동 반전/업스케일링**으로 512MB 무료 플랜에서도 안정 동작
- *(선택)* `GEMINI_API_KEY` 환경변수를 설정하면 **Gemini Vision (`gemini-2.5-flash`)** 1순위 인식 후 로컬 엔진으로 자동 폴백합니다.

---

## 6. 오프라인 단독 실행 & 자동 동기화

비행기 모드나 네트워크 음영 지역에서도 앱이 멈추지 않고 로컬 엔진(`오프라인 실행 중`)으로 전환됩니다.
오프라인 상태에서 입력한 거래 내역과 문자는 기기에 임시 보관되었다가 온라인 복귀 시 `POST /api/sync/batch`로 자동 동기화됩니다.
