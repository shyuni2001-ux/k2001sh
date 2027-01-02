/* ==========================================================================
   카드한눈 (Card Glance) — Mobile-First iPhone PWA Controller
   ========================================================================== */

(function () {
  "use strict";

  const C = window.CardCharts;
  const Offline = window.OfflineEngine;

  // Korean Card Issuer Branding
  const CARD_BRANDS = {
    신한카드: { color: "#0046FF", text: "#FFFFFF", short: "신한" },
    삼성카드: { color: "#1428A0", text: "#FFFFFF", short: "삼성" },
    현대카드: { color: "#1F2937", text: "#FFFFFF", short: "현대" },
    KB국민카드: { color: "#FFBC00", text: "#191F28", short: "KB" },
    우리카드: { color: "#0067AC", text: "#FFFFFF", short: "우리" },
    하나카드: { color: "#009490", text: "#FFFFFF", short: "하나" },
    롯데카드: { color: "#E61E2B", text: "#FFFFFF", short: "롯데" },
    NH농협카드: { color: "#00A651", text: "#FFFFFF", short: "NH" },
    BC카드: { color: "#D91C2B", text: "#FFFFFF", short: "BC" },
    카카오뱅크: { color: "#FEE500", text: "#191F28", short: "카뱅" },
    토스뱅크: { color: "#0064FF", text: "#FFFFFF", short: "토스" },
    IBK기업은행: { color: "#0052A5", text: "#FFFFFF", short: "IBK" },
    씨티카드: { color: "#003B70", text: "#FFFFFF", short: "씨티" },
    인천e음: { color: "#0EA5E9", text: "#FFFFFF", short: "e음" }
  };

  const CATEGORY_COLORS = {
    식비: "#F97316",
    "주거/통신": "#3B82F6",
    구독: "#8B5CF6",
    "교통/차량": "#06B6D4",
    "쇼핑/생활": "#EC4899",
    "의료/건강": "#10B981",
    "여가/여행": "#F59E0B",
    "보험/금융": "#6366F1",
    "경조사/선물": "#E11D48",
    기타: "#64748B"
  };

  const CATEGORY_DESCRIPTIONS = {
    식비: "장보기(식재료·마트·편의점), 외식, 배달/포장, 카페/간식",
    "주거/통신": "월세/대출이자, 관리비, 공과금(전기·가스·수도), 인터넷/휴대폰, 가전렌탈/주거시공",
    구독: "OTT(유튜브·디즈니+ 등), 멤버십(쿠팡와우·스마일클럽), 클라우드/AI/SW, 음원",
    "교통/차량": "대중교통, 택시/모빌리티, 주유, 주차/통행료(공영주차·공항주차 포함), 차량정비/세차/자동차보험",
    "쇼핑/생활": "생필품(다이소·세탁·택배/박스·펫용품/미용), 온라인몰, 의류/잡화, 화장품/미용, 가전/가구/기기수리",
    "의료/건강": "병원/의원/치과/약국, 동물병원, 영양제/건강식품, 헬스/필라테스, 건강검진",
    "여가/여행": "문화생활(영화·도서·공연), 취미/게임/레저, 여행/항공/숙박/여권, 테마파크/모임",
    "보험/금융": "월납 건강·실손·손해보험, 상조, 카드 부가서비스/금융수수료",
    "경조사/선물": "경조사비(축의금·부조금), 선물/상품권/꽃, 세금/법원·행정수수료, 명절/기념일(가족·리마인드웨딩 촬영)",
    기타: "업종 미특정 범용 PG/VAN/키오스크/가승인 및 확인 불가 가맹점"
  };

  const DEFAULT_CATEGORIES = Object.keys(CATEGORY_COLORS);
  const DEFAULT_CARDS = Object.keys(CARD_BRANDS);
  const WEEKDAYS_KO = ["일", "월", "화", "수", "목", "금", "토"];

  const PAYMENT_METHOD_META = {
    credit: { short: "신용", full: "신용카드", cls: "method-credit" },
    debit: { short: "체크", full: "체크카드", cls: "method-debit" },
    cash_receipt: { short: "현금", full: "현금영수증", cls: "method-cash" }
  };

  const TAX_SPECIAL_LABELS = {
    none: "일반",
    transit: "대중교통",
    culture: "문화·체육",
    market: "전통시장"
  };

  const now = new Date();
  const state = {
    tab: "dashboard",
    mode: "monthly", // monthly | quarterly | yearly
    year: now.getFullYear(),
    month: now.getMonth() + 1,
    quarter: Math.floor(now.getMonth() / 3) + 1,
    meta: null,
    summary: null,
    recentTx: [],
    txFilters: {
      periodMode: "month", // month | range | all
      year: now.getFullYear(),
      month: now.getMonth() + 1,
      dateFrom: `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-01`,
      dateTo: `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`,
      card: "",
      category: "",
      paymentMethod: "",
      q: "",
      limit: 60,
      offset: 0
    },
    eeumDash: {
      mode: "monthly", // monthly | quarterly | yearly
      year: now.getFullYear(),
      month: now.getMonth() + 1,
      quarter: Math.floor(now.getMonth() / 3) + 1,
      summary: null,
      recentTx: [],
      donutCtrl: null
    },
    txList: [],
    txTotal: 0,
    txSum: 0,
    tax: {
      viewMode: "actual", // actual | simulate
      year: now.getFullYear(),
      simYear: now.getFullYear() + 1,
      salary: 60000000,
      children: 0,
      cashReceiptExtra: 0,
      policyFeedUrl: "",
      availableYears: [2024, 2025, 2026, 2027],
      summary: null,
      settingsLoaded: false,
      debounceTimer: null,
      sim: {
        salary: 60000000,
        children: 0,
        creditMonthly: 1200000,
        debitMonthly: 800000,
        transitMonthly: 60000,
        marketMonthly: 50000,
        cultureMonthly: 50000,
        result: null,
        debounceTimer: null,
        goldenNotice: ""
      }
    },
    selectedSampleIdx: -1,
    lastParsedPreview: null,
    regSource: "card", // card | eeum
    simSubTab: "bulk", // ocr | bulk | single
    bulk: {
      items: [],
      photoBusy: false
    },
    eeum: {
      items: [],
      uploads: [],
      kindFilter: "usage", // all | usage | cash
      engine: "OCR",
      warning: "",
      ocrBusy: false,
      nextUploadId: 1
    },
    ocr: {
      busy: false,
      uploads: [],
      engine: "OCR",
      warning: "",
      nextUploadId: 1
    },
    isOffline: false,
    sseState: "connecting",
    isSyncing: false,
    auth: {
      pinEnabled: false,
      pinLength: 4,
      authenticated: true,
      isCloud: false,
      locked: false,
      enteredPin: "",
      submitting: false,
      lockoutTimer: null,
      lockoutUntil: 0,
      modalMode: "setup" // setup | change | disable
    },
    eventSource: null,
    sseRetryTimer: null,
    healthProbeTimer: null,
    snapshotTimer: null,
    toastTimer: null,
    previewTimer: null,
    searchTimer: null,
    refreshTimer: null,
    confirmCallback: null,
    donutCtrl: null
  };

  /* ================= DOM HELPERS ================= */
  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function getCardBrand(cardName) {
    if (CARD_BRANDS[cardName]) return CARD_BRANDS[cardName];
    const clean = String(cardName || "카드").replace(/카드$/, "");
    return {
      color: "#64748B",
      text: "#FFFFFF",
      short: clean.slice(0, 2) || "카드"
    };
  }

  function getCategoryColor(cat) {
    return CATEGORY_COLORS[cat] || "#64748B";
  }

  function pad2(n) {
    return String(n).padStart(2, "0");
  }

  function formatDateHeader(isoDate) {
    // isoDate: YYYY-MM-DD
    const parts = String(isoDate).split("-").map(Number);
    if (parts.length < 3 || parts.some(Number.isNaN)) return isoDate;
    const d = new Date(parts[0], parts[1] - 1, parts[2]);
    const wd = WEEKDAYS_KO[d.getDay()] || "";
    const yearPrefix = parts[0] !== now.getFullYear() ? `${parts[0]}년 ` : "";
    return `${yearPrefix}${parts[1]}월 ${parts[2]}일 (${wd})`;
  }

  function formatTimeShort(isoDatetime) {
    if (!isoDatetime) return "";
    const s = String(isoDatetime);
    const tIdx = s.indexOf("T");
    if (tIdx >= 0) return s.slice(tIdx + 1, tIdx + 6);
    const spIdx = s.indexOf(" ");
    if (spIdx >= 0) return s.slice(spIdx + 1, spIdx + 6);
    return "";
  }

  function toDatetimeLocalValue(iso) {
    if (!iso) {
      const d = new Date();
      return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
    }
    return String(iso).replace(" ", "T").slice(0, 16);
  }

  function getPeriodLabel() {
    if (state.mode === "monthly") return `${state.year}년 ${state.month}월`;
    if (state.mode === "quarterly") return `${state.year}년 ${state.quarter}분기`;
    return `${state.year}년`;
  }

  function isCurrentPeriod() {
    const curY = now.getFullYear();
    const curM = now.getMonth() + 1;
    const curQ = Math.floor(now.getMonth() / 3) + 1;
    if (state.mode === "monthly") return state.year === curY && state.month === curM;
    if (state.mode === "quarterly") return state.year === curY && state.quarter === curQ;
    return state.year === curY;
  }

  /* ================= TOAST ================= */
  function showToast(message, isError = false) {
    const toast = $("live-toast");
    const txt = $("live-toast-text");
    if (!toast || !txt) return;
    txt.textContent = message;
    toast.classList.toggle("error", Boolean(isError));
    toast.classList.add("show");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => {
      toast.classList.remove("show");
    }, 3400);
  }

  /* ================= THEME ================= */
  function initTheme() {
    const saved = localStorage.getItem("card-glance-theme");
    const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(saved || (prefersDark ? "dark" : "light"), false);

    if (window.matchMedia) {
      window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => {
        if (!localStorage.getItem("card-glance-theme")) {
          applyTheme(e.matches ? "dark" : "light", false);
        }
      });
    }
  }

  function applyTheme(theme, persist = true) {
    document.documentElement.setAttribute("data-theme", theme);
    if (persist) localStorage.setItem("card-glance-theme", theme);
    const isDark = theme === "dark";
    $("theme-icon-sun").classList.toggle("hidden", !isDark);
    $("theme-icon-moon").classList.toggle("hidden", isDark);
  }

  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    applyTheme(cur === "dark" ? "light" : "dark", true);
  }

  /* ================= RESILIENT API CLIENT & OFFLINE SYNC ================= */
  async function apiFetch(url, options = {}) {
    const skipWhenOffline = options.skipWhenOffline !== false;
    const timeoutMs = options.timeoutMs || 4000;

    if (skipWhenOffline && state.isOffline) {
      return { ok: false, status: 0, networkError: true, data: null };
    }
    if (typeof navigator !== "undefined" && navigator.onLine === false && skipWhenOffline) {
      enterOfflineMode();
      return { ok: false, status: 0, networkError: true, data: null };
    }

    const headers = Object.assign({ Accept: "application/json" }, options.headers || {});
    let body = options.body;
    if (body && typeof body === "object" && !(typeof FormData !== "undefined" && body instanceof FormData)) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    }

    const fetchOpts = {
      method: options.method || "GET",
      credentials: "same-origin",
      headers
    };
    if (body !== undefined) fetchOpts.body = body;

    let ctrl = null;
    let timer = null;
    if (typeof AbortController !== "undefined") {
      ctrl = new AbortController();
      fetchOpts.signal = ctrl.signal;
      timer = setTimeout(() => {
        try {
          ctrl.abort();
        } catch (_) {}
      }, timeoutMs);
    }

    try {
      const res = await fetch(url, fetchOpts);
      if (timer) clearTimeout(timer);
      let data = null;
      try {
        data = await res.json();
      } catch (_) {
        data = null;
      }
      if (res.status === 401 && data && data.auth_required) {
        lockApp(data.error || "");
        return { ok: false, status: 401, authRequired: true, networkError: false, data };
      }
      if (res.ok && state.isOffline && url !== "/api/health" && !url.startsWith("/api/auth/")) {
        onServerRecovered();
      }
      return { ok: res.ok, status: res.status, authRequired: false, networkError: false, data };
    } catch (_) {
      if (timer) clearTimeout(timer);
      enterOfflineMode();
      return { ok: false, status: 0, authRequired: false, networkError: true, data: null };
    }
  }

  /* ================= APP PIN LOCK & AUTH GATE ================= */
  function disconnectSSE() {
    clearTimeout(state.sseRetryTimer);
    if (state.eventSource) {
      try {
        state.eventSource.close();
      } catch (_) {}
      state.eventSource = null;
    }
  }

  function renderPinDots(shake = false) {
    const wrap = $("pin-dots");
    if (!wrap) return;
    const targetLen = Math.max(4, Math.min(6, Number(state.auth.pinLength || 4)));
    const curLen = state.auth.enteredPin.length;
    const totalDots = Math.max(targetLen, curLen);
    let html = "";
    for (let i = 0; i < totalDots; i++) {
      html += `<span class="pin-dot ${i < curLen ? "filled" : ""}"></span>`;
    }
    wrap.innerHTML = html;
    if (shake) {
      wrap.classList.remove("shake");
      void wrap.offsetWidth;
      wrap.classList.add("shake");
    }
    const okBtn = $("pin-key-submit");
    if (okBtn) {
      okBtn.disabled = state.auth.submitting || curLen < 4 || Date.now() < state.auth.lockoutUntil;
    }
  }

  function setPinLockError(msg) {
    const el = $("pin-lock-error");
    if (el) el.textContent = msg || "";
  }

  function startLockoutCountdown(retryAfterSec) {
    clearInterval(state.auth.lockoutTimer);
    const secs = Math.max(1, Math.ceil(Number(retryAfterSec) || 60));
    state.auth.lockoutUntil = Date.now() + secs * 1000;

    const tick = () => {
      const rem = Math.ceil((state.auth.lockoutUntil - Date.now()) / 1000);
      if (rem <= 0) {
        clearInterval(state.auth.lockoutTimer);
        state.auth.lockoutTimer = null;
        state.auth.lockoutUntil = 0;
        setPinLockError("");
        renderPinDots(false);
      } else {
        setPinLockError(`비밀번호를 5회 틀렸습니다. ${rem}초 후 다시 시도하세요.`);
        renderPinDots(false);
      }
    };
    tick();
    state.auth.lockoutTimer = setInterval(tick, 1000);
  }

  function lockApp(errorMsg = "") {
    disconnectSSE();
    clearTimeout(state.refreshTimer);
    clearTimeout(state.snapshotTimer);
    state.auth.locked = true;
    state.auth.authenticated = false;
    state.auth.pinEnabled = true;
    state.auth.enteredPin = "";
    state.auth.submitting = false;

    if (document.body) document.body.classList.add("app-locked");
    $("pin-lock-overlay").classList.remove("hidden");
    setPinLockError(errorMsg);
    renderPinDots(false);
  }

  async function unlockAppAndBootstrap() {
    clearInterval(state.auth.lockoutTimer);
    state.auth.lockoutTimer = null;
    state.auth.lockoutUntil = 0;
    state.auth.locked = false;
    state.auth.authenticated = true;
    state.auth.enteredPin = "";
    state.auth.submitting = false;

    if (document.body) document.body.classList.remove("app-locked");
    $("pin-lock-overlay").classList.add("hidden");
    setPinLockError("");

    connectSSE();
    await Promise.all([loadMeta(), loadDashboard()]);
    if (state.tab === "transactions") await loadTransactions(false);
    if (state.tab === "tax") await refreshActiveTaxView();
    if (!state.isOffline) {
      if (Offline && Offline.getOutbox().length > 0) {
        await attemptReconnectAndSync(false);
      } else {
        scheduleSnapshotBackup();
      }
    }
    updateConnectionStatusUI();
  }

  function handlePinDigit(digit) {
    if (!state.auth.locked || state.auth.submitting || Date.now() < state.auth.lockoutUntil) return;
    if (state.auth.enteredPin.length >= 6) return;
    state.auth.enteredPin += String(digit);
    setPinLockError("");
    renderPinDots(false);
    if (state.auth.enteredPin.length === Number(state.auth.pinLength || 4)) {
      submitPinLogin();
    }
  }

  function handlePinBackspace() {
    if (!state.auth.locked || state.auth.submitting) return;
    if (!state.auth.enteredPin.length) return;
    state.auth.enteredPin = state.auth.enteredPin.slice(0, -1);
    renderPinDots(false);
  }

  async function submitPinLogin() {
    if (!state.auth.locked || state.auth.submitting) return;
    if (Date.now() < state.auth.lockoutUntil) return;
    const pin = state.auth.enteredPin;
    if (pin.length < 4 || pin.length > 6) {
      setPinLockError("4~6자리 숫자를 입력해 주세요.");
      renderPinDots(true);
      return;
    }

    state.auth.submitting = true;
    renderPinDots(false);
    try {
      const res = await apiFetch("/api/auth/login", {
        method: "POST",
        skipWhenOffline: false,
        timeoutMs: 5000,
        body: { pin }
      });

      if (res.ok && res.data && res.data.ok) {
        await unlockAppAndBootstrap();
        showToast("잠금이 해제되었습니다.");
      } else if (res.status === 429) {
        state.auth.enteredPin = "";
        startLockoutCountdown((res.data && res.data.retry_after) || 60);
        renderPinDots(true);
      } else if (res.networkError) {
        state.auth.enteredPin = "";
        setPinLockError("서버에 연결할 수 없습니다. 네트워크를 확인해 주세요.");
        renderPinDots(true);
      } else {
        state.auth.enteredPin = "";
        setPinLockError((res.data && res.data.error) || "PIN 비밀번호가 일치하지 않습니다.");
        renderPinDots(true);
      }
    } finally {
      state.auth.submitting = false;
      if (state.auth.locked) renderPinDots(false);
    }
  }

  function renderDbStorageUI(meta) {
    const badge = $("db-storage-badge");
    const desc = $("db-storage-desc");
    if (!badge || !desc) return;
    const m = meta || state.meta || {};
    const backend = String(m.storage_backend || "sqlite").toLowerCase();
    const isCloud = m.is_cloud !== undefined ? Boolean(m.is_cloud) : Boolean(state.auth.isCloud);

    if (backend === "postgresql") {
      badge.textContent = "영구 클라우드 DB 연결됨 (PostgreSQL)";
      badge.className = "db-storage-badge permanent";
      desc.textContent = "서버가 재시작되어도 카드 내역·PIN·세법 정책이 영구 보관됩니다.";
    } else if (isCloud) {
      badge.textContent = "임시 파일 DB (재시작 시 초기화 주의)";
      badge.className = "db-storage-badge ephemeral";
      desc.textContent = "Render 환경변수에 무료 PostgreSQL DATABASE_URL을 연결하면 데이터가 영구 보관됩니다.";
    } else {
      badge.textContent = "로컬 SQLite DB (Mac 영구 저장)";
      badge.className = "db-storage-badge local";
      desc.textContent = "Mac 내부 data/ledger.db에 영구 저장됩니다.";
    }
  }

  function renderGeminiOcrUI(meta) {
    const m = meta || state.meta || {};
    const enabled = Boolean(m.gemini_ocr_enabled) || String(m.ocr_engine || "").toLowerCase().includes("gemini");
    const badge = $("gemini-status-badge");
    if (badge) {
      badge.textContent = enabled ? "AI 정밀 사진 인식 켜짐 ✨" : "기본 Tesseract OCR 사용 중";
      badge.className = "pin-status-badge " + (enabled ? "on" : "off");
    }
    const hint = $("ocr-ai-hint");
    if (hint) {
      hint.classList.toggle("hidden", enabled);
    }
  }

  async function handleGeminiKeySave() {
    const key = $("input-gemini-key").value.trim();
    if (!key) {
      showToast("Gemini API 키를 입력해 주세요.", true);
      return;
    }
    const btn = $("btn-gemini-save");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/settings", {
        method: "PATCH",
        skipWhenOffline: false,
        body: { gemini_api_key: key }
      });
      if (res.authRequired) return;
      if (res.ok) {
        $("input-gemini-key").value = "";
        showToast("✨ Gemini AI 사진 인식 키를 저장했어요!");
        await loadMeta();
      } else {
        showToast((res.data && res.data.error) || "API 키 저장에 실패했습니다.", true);
      }
    } finally {
      btn.disabled = false;
    }
  }

  async function handleGeminiKeyClear() {
    const btn = $("btn-gemini-clear");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/settings", {
        method: "PATCH",
        skipWhenOffline: false,
        body: { gemini_api_key: "" }
      });
      if (res.authRequired) return;
      if (res.ok) {
        $("input-gemini-key").value = "";
        showToast("Gemini API 키를 삭제하고 기본 OCR로 전환했어요.");
        await loadMeta();
      } else {
        showToast((res.data && res.data.error) || "API 키 삭제에 실패했습니다.", true);
      }
    } finally {
      btn.disabled = false;
    }
  }

  function renderPinSecurityUI() {
    const enabled = Boolean(state.auth.pinEnabled);
    const isCloud = Boolean(state.auth.isCloud);
    const badge = $("pin-status-badge");
    if (badge) {
      badge.textContent = enabled ? "켜짐 🔒" : "꺼짐";
      badge.className = "pin-status-badge " + (enabled ? "on" : "off");
    }
    const rec = $("pin-cloud-recommend");
    if (rec) rec.classList.toggle("hidden", !(isCloud && !enabled));
    const offWrap = $("pin-actions-off");
    const onWrap = $("pin-actions-on");
    if (offWrap) offWrap.classList.toggle("hidden", enabled);
    if (onWrap) onWrap.classList.toggle("hidden", !enabled);

    const cloudBadge = $("cloud-https-badge");
    if (cloudBadge) cloudBadge.classList.toggle("hidden", !isCloud);
  }

  function openPinSettingsModal(mode) {
    state.auth.modalMode = mode; // setup | change | disable
    $("pin-cur-input").value = "";
    $("pin-new-input").value = "";
    $("pin-confirm-input").value = "";
    $("pin-settings-error").classList.add("hidden");
    $("pin-settings-error").textContent = "";

    const isSetup = mode === "setup";
    const isDisable = mode === "disable";

    $("pin-settings-title").textContent = isSetup
      ? "PIN 잠금 설정"
      : isDisable
        ? "PIN 잠금 해제"
        : "PIN 비밀번호 변경";
    $("pin-settings-desc").textContent = isSetup
      ? "4~6자리 숫자로 앱 잠금 비밀번호를 설정합니다."
      : isDisable
        ? "현재 PIN을 입력하면 앱 잠금이 해제됩니다."
        : "현재 PIN과 새로 사용할 4~6자리 숫자를 입력해 주세요.";

    $("pin-cur-wrap").classList.toggle("hidden", isSetup);
    $("pin-new-wrap").classList.toggle("hidden", isDisable);
    $("pin-confirm-wrap").classList.toggle("hidden", isDisable);
    $("btn-pin-settings-submit").textContent = isSetup
      ? "PIN 설정하기"
      : isDisable
        ? "PIN 잠금 해제"
        : "PIN 변경 저장";

    $("pin-settings-modal").classList.remove("hidden");
  }

  async function handlePinSettingsSubmit(evt) {
    evt.preventDefault();
    const mode = state.auth.modalMode;
    const curPin = $("pin-cur-input").value.trim();
    const newPin = $("pin-new-input").value.trim();
    const confirmPin = $("pin-confirm-input").value.trim();
    const errEl = $("pin-settings-error");
    const showErr = (msg) => {
      errEl.textContent = msg;
      errEl.classList.remove("hidden");
    };
    errEl.classList.add("hidden");

    const isValidPin = (p) => /^\d{4,6}$/.test(p);

    const payload = {};
    if (mode !== "setup") {
      if (!isValidPin(curPin)) return showErr("현재 PIN(4~6자리 숫자)을 정확히 입력해 주세요.");
      payload.current_pin = curPin;
    }
    if (mode === "disable") {
      payload.disable = true;
    } else {
      if (!isValidPin(newPin)) return showErr("새 PIN은 4~6자리 숫자만 사용할 수 있어요.");
      if (newPin !== confirmPin) return showErr("새 PIN과 확인 PIN이 서로 다릅니다.");
      payload.new_pin = newPin;
    }

    const btn = $("btn-pin-settings-submit");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/auth/pin", {
        method: "POST",
        skipWhenOffline: false,
        body: payload
      });
      if (res.ok && res.data && res.data.ok) {
        state.auth.pinEnabled = Boolean(res.data.pin_enabled);
        if (res.data.pin_length) state.auth.pinLength = Number(res.data.pin_length);
        closeModal("pin-settings-modal");
        renderPinSecurityUI();
        showToast(
          mode === "disable"
            ? "PIN 잠금을 해제했어요."
            : mode === "change"
              ? "PIN 비밀번호를 변경했어요."
              : "🔒 PIN 잠금을 설정했어요."
        );
        await loadMeta();
      } else if (res.networkError) {
        showErr("오프라인 상태에서는 PIN 보안 설정을 변경할 수 없어요.");
      } else {
        showErr((res.data && res.data.error) || "PIN 설정 변경에 실패했습니다.");
      }
    } finally {
      btn.disabled = false;
    }
  }

  async function handlePinLockNow() {
    await apiFetch("/api/auth/logout", { method: "POST", skipWhenOffline: false });
    lockApp("");
  }

  function updateConnectionStatusUI() {
    const outboxCount = Offline ? Offline.getOutbox().length : 0;
    const pill = $("sse-pill");
    const label = $("sse-label");
    if (pill && label) {
      if (state.isOffline) {
        pill.className = "sse-pill offline";
        label.textContent = outboxCount > 0 ? `오프라인 · 대기 ${outboxCount}건` : "오프라인 실행 중";
      } else if (state.sseState === "connected") {
        pill.className = "sse-pill connected";
        label.textContent = outboxCount > 0 ? `동기화 대기 ${outboxCount}건` : "실시간 수신 중";
      } else if (state.sseState === "reconnecting") {
        pill.className = "sse-pill reconnecting";
        label.textContent = "재연결 중";
      } else {
        pill.className = "sse-pill connecting";
        label.textContent = "연결 중";
      }
    }

    const badge = $("conn-status-badge");
    const pend = $("conn-pending-count");
    const lastEl = $("conn-last-synced");
    if (badge) {
      badge.textContent = state.isOffline ? "● 오프라인 로컬 실행 중" : "● 온라인 서버 연결됨";
      badge.className = "conn-badge " + (state.isOffline ? "offline" : "online");
    }
    if (pend) {
      pend.textContent = `대기 ${outboxCount}건`;
      pend.className = "conn-pending tabular" + (outboxCount > 0 ? " has-pending" : "");
    }
    if (lastEl && Offline) {
      const ts = Offline.getLastSyncedAt();
      lastEl.textContent = ts
        ? `마지막 동기화: ${String(ts).replace("T", " ").slice(0, 16)}`
        : "마지막 동기화: 아직 기록 없음";
    }
  }

  function startHealthProbe() {
    if (state.healthProbeTimer) return;
    state.healthProbeTimer = setInterval(() => {
      if (state.isOffline) {
        attemptReconnectAndSync(false);
      } else {
        stopHealthProbe();
      }
    }, 15000);
  }

  function stopHealthProbe() {
    if (state.healthProbeTimer) {
      clearInterval(state.healthProbeTimer);
      state.healthProbeTimer = null;
    }
  }

  function enterOfflineMode() {
    const wasOffline = state.isOffline;
    state.isOffline = true;
    startHealthProbe();
    updateConnectionStatusUI();
    if (!wasOffline) {
      showToast("서버에 연결할 수 없어 오프라인 모드로 자동 전환했어요.");
    }
  }

  function onServerRecovered() {
    if (!state.isOffline) return;
    state.isOffline = false;
    stopHealthProbe();
    updateConnectionStatusUI();
    attemptReconnectAndSync(false);
  }

  async function syncFullSnapshotInBackground() {
    if (state.isOffline || state.auth.locked || !Offline) return;
    const [txRes, setRes, polRes, metaRes] = await Promise.all([
      apiFetch("/api/transactions?limit=2000&offset=0", { timeoutMs: 6000 }),
      apiFetch("/api/settings", { timeoutMs: 5000 }),
      apiFetch("/api/tax/policies", { timeoutMs: 5000 }),
      apiFetch("/api/meta", { timeoutMs: 5000 })
    ]);
    const patch = {};
    if (txRes.ok && txRes.data && Array.isArray(txRes.data.items)) {
      patch.transactions = txRes.data.items;
    }
    if (setRes.ok && setRes.data) {
      patch.settings = setRes.data;
    }
    if (polRes.ok && polRes.data && polRes.data.policies) {
      patch.tax_policies = polRes.data.policies;
    }
    if (metaRes.ok && metaRes.data) {
      patch.meta = {
        categories: metaRes.data.categories,
        card_companies: metaRes.data.card_companies,
        sample_sms: metaRes.data.sample_sms,
        webhook_url_local: metaRes.data.webhook_url_local,
        demo_mode: metaRes.data.demo_mode,
        storage_backend: metaRes.data.storage_backend,
        persistent_db: metaRes.data.persistent_db,
        is_cloud: metaRes.data.is_cloud
      };
    }
    if (Object.keys(patch).length > 0) {
      const d = new Date();
      patch.last_synced_at = `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
      Offline.saveSnapshot(patch);
      updateConnectionStatusUI();
    }
  }

  function scheduleSnapshotBackup() {
    if (state.isOffline || !Offline) return;
    clearTimeout(state.snapshotTimer);
    state.snapshotTimer = setTimeout(syncFullSnapshotInBackground, 1200);
  }

  async function attemptReconnectAndSync(manual = false) {
    if (state.isSyncing || state.auth.locked) return false;
    state.isSyncing = true;
    try {
      const health = await apiFetch("/api/health", { timeoutMs: 3500, skipWhenOffline: false });
      if (!health.ok) {
        enterOfflineMode();
        if (manual) showToast("서버에 연결할 수 없어 오프라인 모드로 계속 실행 중이에요.");
        return false;
      }

      const wasOffline = state.isOffline;
      state.isOffline = false;
      stopHealthProbe();

      let syncedCount = 0;
      if (Offline && Offline.getOutbox().length > 0) {
        const res = await Offline.flushOutbox((u, o) =>
          apiFetch(u, Object.assign({}, o, { skipWhenOffline: false, timeoutMs: 8000 }))
        );
        syncedCount = res.syncedCount || 0;
      }

      if (!state.eventSource) {
        connectSSE();
      }
      await syncFullSnapshotInBackground();
      await loadMeta();
      await loadDashboard();
      if (state.tab === "transactions") await loadTransactions(false);
      if (state.tab === "tax") await refreshActiveTaxView();
      updateConnectionStatusUI();

      if (syncedCount > 0) {
        showToast(`서버에 다시 연결되어 대기 중이던 ${syncedCount}건을 동기화했어요!`);
      } else if (wasOffline) {
        showToast("서버에 다시 연결되어 실시간 모드로 돌아왔어요.");
      } else if (manual) {
        showToast("서버 연결 및 동기화가 최신 상태예요.");
      }
      return true;
    } finally {
      state.isSyncing = false;
      updateConnectionStatusUI();
    }
  }

  /* ================= DATA LOADING ================= */
  async function loadMeta() {
    const res = await apiFetch("/api/meta");
    if (res.authRequired) return;
    if (res.ok && res.data) {
      state.meta = res.data;
      if (res.data.is_cloud !== undefined) state.auth.isCloud = Boolean(res.data.is_cloud);
      if (res.data.pin_enabled !== undefined) state.auth.pinEnabled = Boolean(res.data.pin_enabled);
      if (res.data.pin_length !== undefined) state.auth.pinLength = Number(res.data.pin_length) || 4;
      if (Offline) {
        Offline.saveSnapshot({
          meta: {
            categories: res.data.categories,
            card_companies: res.data.card_companies,
            sample_sms: res.data.sample_sms,
            webhook_url_local: res.data.webhook_url_local,
            demo_mode: res.data.demo_mode,
            storage_backend: res.data.storage_backend,
            persistent_db: res.data.persistent_db,
            is_cloud: res.data.is_cloud
          },
          settings: {
            webhook_token: res.data.webhook_token,
            require_token: res.data.require_token,
            monthly_budget: res.data.monthly_budget
          }
        });
      }
      renderMetaUI();
      return;
    }
    if (res.networkError && Offline) {
      state.meta = Offline.getMeta();
      renderMetaUI();
    }
  }

  async function loadDashboard() {
    const qs = new URLSearchParams({
      year: String(state.year),
      month: String(state.month),
      quarter: String(state.quarter)
    });
    const [sumRes, recRes] = await Promise.all([
      apiFetch(`/api/analytics/summary?${qs.toString()}`),
      apiFetch("/api/transactions?limit=5&offset=0")
    ]);
    if (sumRes.authRequired || recRes.authRequired) return;

    if (sumRes.ok && sumRes.data) {
      state.summary = sumRes.data;
    } else if (sumRes.networkError && Offline) {
      state.summary = Offline.computeAnalyticsSummary(state.year, state.month, state.quarter);
    }

    if (recRes.ok && recRes.data) {
      state.recentTx = recRes.data.items || [];
    } else if (recRes.networkError && Offline) {
      state.recentTx = Offline.listTransactions({ limit: 5, offset: 0 }).items;
    }
    renderDashboard();
  }

  function renderTxPeriodControlsUI() {
    const f = state.txFilters;
    document.querySelectorAll("#tx-period-modes .tx-pm-btn").forEach((btn) => {
      const active = btn.dataset.txPeriodMode === f.periodMode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    const mCtrl = $("tx-month-controls");
    const rCtrl = $("tx-range-controls");
    if (mCtrl) mCtrl.classList.toggle("hidden", f.periodMode !== "month");
    if (rCtrl) rCtrl.classList.toggle("hidden", f.periodMode !== "range");

    const ymStr = `${f.year}-${pad2(f.month)}`;
    const mInput = $("tx-month-input");
    if (mInput && mInput.value !== ymStr) mInput.value = ymStr;
    const isCurMonth = f.year === now.getFullYear() && f.month === now.getMonth() + 1;
    const todayChip = $("tx-month-today");
    if (todayChip) todayChip.classList.toggle("hidden", isCurMonth);

    const dfInput = $("tx-date-from");
    const dtInput = $("tx-date-to");
    if (dfInput && dfInput.value !== f.dateFrom) dfInput.value = f.dateFrom || "";
    if (dtInput && dtInput.value !== f.dateTo) dtInput.value = f.dateTo || "";
  }

  function stepTxMonth(delta) {
    let m = state.txFilters.month + delta;
    let y = state.txFilters.year;
    if (m < 1) {
      m = 12;
      y -= 1;
    } else if (m > 12) {
      m = 1;
      y += 1;
    }
    state.txFilters.year = y;
    state.txFilters.month = m;
    state.txFilters.periodMode = "month";
    loadTransactions(false);
  }

  function applyTxRangePreset(preset) {
    const end = new Date();
    const start = new Date(end.getTime());
    if (preset === "7d") {
      start.setDate(start.getDate() - 6);
    } else if (preset === "1m") {
      start.setMonth(start.getMonth() - 1);
      start.setDate(start.getDate() + 1);
    } else if (preset === "3m") {
      start.setMonth(start.getMonth() - 3);
      start.setDate(start.getDate() + 1);
    } else if (preset === "year") {
      start.setMonth(0, 1);
    }
    state.txFilters.periodMode = "range";
    state.txFilters.dateFrom = `${start.getFullYear()}-${pad2(start.getMonth() + 1)}-${pad2(start.getDate())}`;
    state.txFilters.dateTo = `${end.getFullYear()}-${pad2(end.getMonth() + 1)}-${pad2(end.getDate())}`;
    loadTransactions(false);
  }

  async function loadTransactions(append = false) {
    if (!append) state.txFilters.offset = 0;
    renderTxPeriodControlsUI();

    const params = new URLSearchParams();
    const filterObj = {
      limit: state.txFilters.limit,
      offset: state.txFilters.offset
    };
    if (state.txFilters.periodMode === "month") {
      params.set("year", String(state.txFilters.year));
      params.set("month", String(state.txFilters.month));
      filterObj.year = state.txFilters.year;
      filterObj.month = state.txFilters.month;
    } else if (state.txFilters.periodMode === "range") {
      if (state.txFilters.dateFrom) {
        params.set("date_from", state.txFilters.dateFrom);
        filterObj.date_from = state.txFilters.dateFrom;
      }
      if (state.txFilters.dateTo) {
        params.set("date_to", state.txFilters.dateTo);
        filterObj.date_to = state.txFilters.dateTo;
      }
    }
    if (state.txFilters.card) {
      params.set("card", state.txFilters.card);
      filterObj.card = state.txFilters.card;
    }
    if (state.txFilters.category) {
      params.set("category", state.txFilters.category);
      filterObj.category = state.txFilters.category;
    }
    if (state.txFilters.paymentMethod) {
      params.set("payment_method", state.txFilters.paymentMethod);
      filterObj.payment_method = state.txFilters.paymentMethod;
    }
    if (state.txFilters.q.trim()) {
      params.set("q", state.txFilters.q.trim());
      filterObj.q = state.txFilters.q.trim();
    }
    params.set("limit", String(state.txFilters.limit));
    params.set("offset", String(state.txFilters.offset));

    const res = await apiFetch(`/api/transactions?${params.toString()}`);
    if (res.authRequired) return;
    let data = res.ok ? res.data : null;
    if (!data && res.networkError && Offline) {
      data = Offline.listTransactions(filterObj);
    }
    if (!data) return;

    const items = data.items || [];
    state.txList = append ? state.txList.concat(items) : items;
    state.txTotal = Number(data.total || 0);
    state.txSum = Number(data.sum_amount || 0);

    renderTransactions();
  }

  function scheduleLiveRefresh() {
    if (state.auth.locked) return;
    clearTimeout(state.refreshTimer);
    state.refreshTimer = setTimeout(async () => {
      await loadMeta();
      await loadDashboard();
      if (state.tab === "transactions") {
        await loadTransactions(false);
      } else if (state.tab === "eeum") {
        await loadEeumSummary();
      } else if (state.tab === "tax") {
        await refreshActiveTaxView();
      }
      scheduleSnapshotBackup();
      updateConnectionStatusUI();
    }, 180);
  }

  /* ================= META & SETUP RENDERING ================= */
  function renderMetaUI() {
    const m = state.meta;
    if (!m) return;

    // Demo badge
    const demoBadge = $("demo-badge");
    demoBadge.classList.toggle("hidden", !m.demo_mode);

    // Populate filter & modal dropdowns (always ensure 인천e음 is selectable)
    const rawCards = m.card_companies && m.card_companies.length ? m.card_companies.slice() : DEFAULT_CARDS.slice();
    if (!rawCards.includes("인천e음")) {
      const etcIdx = rawCards.indexOf("기타카드");
      if (etcIdx >= 0) rawCards.splice(etcIdx, 0, "인천e음");
      else rawCards.push("인천e음");
    }
    const cards = rawCards;
    const cats = m.categories && m.categories.length ? m.categories : DEFAULT_CATEGORIES;

    populateSelect($("tx-filter-card"), cards, "전체 카드사", state.txFilters.card);
    populateSelect($("tx-filter-category"), cats, "전체 카테고리", state.txFilters.category);
    populateSelect($("tx-field-card"), cards, null, $("tx-field-card").value);
    populateSelect($("tx-field-category"), cats, null, $("tx-field-category").value);
    populateSelect($("eeum-manual-category"), cats, null, $("eeum-manual-category").value || cats[0]);

    // Setup tab fields
    const webhookUrl = m.webhook_url_local || `${window.location.origin}/api/sms`;
    $("webhook-url-display").textContent = webhookUrl;
    $("webhook-token-display").textContent = m.webhook_token || "";
    $("setting-require-token").checked = Boolean(m.require_token);
    if (document.activeElement !== $("setting-budget")) {
      $("setting-budget").value = m.monthly_budget ?? 2000000;
    }
    renderDbStorageUI(m);
    renderGeminiOcrUI(m);
    renderPinSecurityUI();

    const demoCount = Number(m.demo_count || 0);
    const totalCount = Number(m.total_count || 0);
    const realCount = Math.max(0, totalCount - demoCount);
    $("data-stats-text").textContent = `전체 ${totalCount.toLocaleString("ko-KR")}건 (실제 ${realCount.toLocaleString("ko-KR")}건 · 샘플 ${demoCount.toLocaleString("ko-KR")}건)`;

    // Render Sample SMS Chips
    renderSampleSmsChips(m.sample_sms || []);
  }

  function populateSelect(selectEl, items, emptyLabel, currentValue) {
    if (!selectEl) return;
    const prev = currentValue !== undefined ? currentValue : selectEl.value;
    let html = "";
    if (emptyLabel !== null) {
      html += `<option value="">${escapeHtml(emptyLabel)}</option>`;
    }
    items.forEach((item) => {
      html += `<option value="${escapeHtml(item)}">${escapeHtml(item)}</option>`;
    });
    selectEl.innerHTML = html;
    if (prev && (emptyLabel !== null ? items.includes(prev) || prev === "" : items.includes(prev))) {
      selectEl.value = prev;
    }
  }

  /* ================= DASHBOARD RENDERING ================= */
  function renderDashboard() {
    updatePeriodControlsUI();
    if (!state.summary) return;

    C.hideTooltip($("chart-tooltip"));

    const mode = state.mode;
    const data = state.summary[mode];
    if (!data) return;

    renderHeroCard(mode, data);
    renderCharts(mode, data);
    renderCardBreakdown(data.by_card || []);
    renderCategoryDonut(data.by_category || []);
    renderTopMerchants(data.top_merchants || []);
    renderRecentTransactions(state.recentTx || []);
  }

  function updatePeriodControlsUI() {
    const modeIdx = state.mode === "monthly" ? 0 : state.mode === "quarterly" ? 1 : 2;
    $("segment-indicator").style.transform = `translateX(${modeIdx * 100}%)`;
    document.querySelectorAll(".segment-btn[data-mode]").forEach((btn) => {
      const active = btn.dataset.mode === state.mode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    $("period-label").textContent = getPeriodLabel();
    const todayBtn = $("period-today-btn");
    todayBtn.classList.toggle("hidden", isCurrentPeriod());
    todayBtn.textContent = state.mode === "monthly" ? "이번달" : state.mode === "quarterly" ? "이번분기" : "올해";
  }

  function buildDeltaPill(label, diff, pct) {
    const d = Number(diff || 0);
    const hasPct = pct !== null && pct !== undefined && !Number.isNaN(Number(pct));
    if (d === 0 && !hasPct) {
      return `<span class="delta-pill tabular"><span class="delta-label">${escapeHtml(label)}</span> 변동 없음</span>`;
    }
    const dirClass = d > 0 ? "up" : d < 0 ? "down" : "";
    const arrow = d > 0 ? "▲" : d < 0 ? "▼" : "•";
    const absDiff = C.formatKRW(Math.abs(d));
    const pctStr = hasPct ? ` (${C.formatPct(pct)})` : "";
    return `<span class="delta-pill ${dirClass} tabular"><span class="delta-label">${escapeHtml(label)}</span> ${arrow} ${absDiff}${pctStr}</span>`;
  }

  function buildCompactPctPill(label, diff, pct) {
    const d = Number(diff || 0);
    const hasPct = pct !== null && pct !== undefined && !Number.isNaN(Number(pct));
    if (!hasPct && d === 0) {
      return `<span class="delta-pill tabular"><span class="delta-label">${escapeHtml(label)}</span> 비교 없음</span>`;
    }
    const dirClass = d > 0 ? "up" : d < 0 ? "down" : "";
    const arrow = d > 0 ? "▲" : d < 0 ? "▼" : "•";
    const body = hasPct ? C.formatPct(pct) : C.formatKRW(Math.abs(d));
    return `<span class="delta-pill ${dirClass} tabular"><span class="delta-label">${escapeHtml(label)}</span> ${arrow} ${body}</span>`;
  }

  function renderHeroCard(mode, d) {
    const subtitleMap = {
      monthly: `${state.month}월 총 카드 지출`,
      quarterly: `${state.year}년 ${state.quarter}분기 총 지출`,
      yearly: `${state.year}년 연간 총 지출`
    };
    $("hero-subtitle").textContent = subtitleMap[mode];
    $("hero-tx-count").textContent = `${Number(d.count || 0).toLocaleString("ko-KR")}건`;
    $("hero-amount").textContent = C.formatKRW(d.total);

    const deltasEl = $("hero-deltas");
    const metricsEl = $("hero-metrics");
    const budgetWrap = $("hero-budget-wrap");

    if (mode === "monthly") {
      deltasEl.innerHTML =
        buildDeltaPill("전월 대비", d.prev_month_diff, d.prev_month_pct) +
        buildCompactPctPill("전년 동월", d.prev_year_same_month_diff, d.prev_year_same_month_pct);

      const cancelSub =
        Number(d.cancel_count || 0) > 0
          ? `취소 ${d.cancel_count}건 (${C.formatKRW(Math.abs(d.cancel_total || 0))})`
          : "하루 평균 카드 사용";
      metricsEl.innerHTML = `
        <div class="metric-box">
          <div class="metric-label">일평균 지출</div>
          <div class="metric-value tabular">${C.formatKRW(d.daily_average)}</div>
          <div class="metric-sub">${escapeHtml(cancelSub)}</div>
        </div>
        <div class="metric-box">
          <div class="metric-label">월말 예상 지출</div>
          <div class="metric-value tabular">${C.formatKRW(d.projected_total)}</div>
          <div class="metric-sub">현재 소비 속도 기준</div>
        </div>
      `;

      const budget = Number(d.budget || 0);
      if (budget > 0) {
        budgetWrap.classList.remove("hidden");
        const pct = Number(d.budget_pct || 0);
        const clamped = Math.min(100, Math.max(0, pct));
        const remain = budget - Number(d.total || 0);
        $("hero-budget-text").textContent = `${C.formatKRW(d.total)} / ${C.formatKRW(budget)}`;
        const bar = $("hero-budget-bar");
        bar.style.width = `${clamped.toFixed(1)}%`;
        bar.className = "progress-fill" + (pct >= 100 ? " over" : pct >= 80 ? " warn" : "");
        const pctEl = $("hero-budget-pct");
        pctEl.textContent = `${pct.toFixed(1)}%`;
        pctEl.className = "budget-pct tabular" + (pct >= 100 ? " over" : pct >= 80 ? " warn" : "");
        $("hero-budget-status").textContent =
          remain >= 0
            ? `남은 예산 ${C.formatKRW(remain)}`
            : `예산 ${C.formatKRW(Math.abs(remain))} 초과`;
      } else {
        budgetWrap.classList.add("hidden");
      }
    } else if (mode === "quarterly") {
      deltasEl.innerHTML =
        buildDeltaPill("전분기 대비", d.prev_quarter_diff, d.prev_quarter_pct) +
        buildCompactPctPill("전년 동분기", d.prev_year_same_quarter_diff, d.prev_year_same_quarter_pct);

      metricsEl.innerHTML = `
        <div class="metric-box">
          <div class="metric-label">분기 월평균 지출</div>
          <div class="metric-value tabular">${C.formatKRW(d.monthly_avg)}</div>
          <div class="metric-sub">3개월 평균</div>
        </div>
        <div class="metric-box">
          <div class="metric-label">총 승인 건수</div>
          <div class="metric-value tabular">${Number(d.count || 0).toLocaleString("ko-KR")}건</div>
          <div class="metric-sub">전년 동기 ${C.formatKRW(d.prev_year_same_quarter_total)}</div>
        </div>
      `;
      budgetWrap.classList.add("hidden");
    } else {
      deltasEl.innerHTML = buildDeltaPill("전년 대비", d.prev_year_diff, d.prev_year_pct);
      metricsEl.innerHTML = `
        <div class="metric-box">
          <div class="metric-label">연 월평균 지출</div>
          <div class="metric-value tabular">${C.formatKRW(d.monthly_avg)}</div>
          <div class="metric-sub">전년 총액 ${C.formatKRW(d.prev_year_total)}</div>
        </div>
        <div class="metric-box">
          <div class="metric-label">총 승인 건수</div>
          <div class="metric-value tabular">${Number(d.count || 0).toLocaleString("ko-KR")}건</div>
          <div class="metric-sub">${state.year}년 누적</div>
        </div>
      `;
      budgetWrap.classList.add("hidden");
    }

    renderHeroEeumStrip(d);
  }

  function renderHeroEeumStrip(d) {
    const strip = $("hero-eeum-strip");
    if (!strip) return;
    const total = Number((d && d.total) || 0);
    let es = d && d.eeum_summary;
    if (!es) {
      const eeumRow = ((d && d.by_card) || []).find((c) => c.card_company === "인천e음");
      const eTot = eeumRow ? Number(eeumRow.total || 0) : 0;
      const eCnt = eeumRow ? Number(eeumRow.count || 0) : 0;
      es = {
        total: eTot,
        count: eCnt,
        pct: total > 0 ? Number(((eTot / total) * 100).toFixed(1)) : 0,
        other_cards_total: total - eTot
      };
    }

    if (Number(es.total || 0) !== 0 || Number(es.count || 0) > 0) {
      strip.innerHTML = `
        <span>일반 카드 ${C.formatKRW(es.other_cards_total)} · <strong>🔵 인천e음 ${C.formatKRW(es.total)} (${Number(es.pct || 0).toFixed(1)}%)</strong></span>
        <button type="button" class="hero-eeum-action" data-hero-eeum-go="tx">내역 보기 ›</button>
      `;
    } else {
      strip.innerHTML = `
        <span><strong>🔵 인천e음 0원</strong> · 카드·인천e음 합산으로 함께 관리해요</span>
        <button type="button" class="hero-eeum-action" data-hero-eeum-go="eeum">등록하기 ›</button>
      `;
    }

    const btn = strip.querySelector("[data-hero-eeum-go]");
    if (btn) {
      btn.addEventListener("click", () => {
        if (btn.dataset.heroEeumGo === "tx") {
          jumpToTransactions({ card: "인천e음" });
        } else {
          openRegisterTab("eeum", "bulk");
        }
      });
    }
  }

  function renderCharts(mode, d) {
    const tooltipEl = $("chart-tooltip");
    const c1 = $("chart1-container");
    const c2 = $("chart2-container");

    if (mode === "monthly") {
      $("chart1-title").textContent = "당월 vs 전월 누적 지출";
      $("chart1-subtitle").textContent = "일별 누적 소비 페이스를 한눈에 비교해요";
      $("chart1-legend").innerHTML = `
        <span class="legend-item"><span class="legend-swatch" style="background:var(--accent)"></span>${state.month}월</span>
        <span class="legend-item"><span class="legend-swatch dashed"></span>전월</span>
      `;

      const series = d.daily_series || [];
      let cutoffDay = series.length;
      if (state.year === now.getFullYear() && state.month === now.getMonth() + 1) {
        const lastActive = series.reduce((mx, row) => (Number(row.current) !== 0 ? Math.max(mx, Number(row.day)) : mx), 0);
        cutoffDay = Math.max(now.getDate(), lastActive);
      }

      C.renderCumulativeLineChart(c1, series, {
        tooltipEl,
        currentLabel: `${state.month}월`,
        prevLabel: "전월",
        cutoffDay
      });

      $("chart2-title").textContent = "최근 6개월 지출 추이";
      $("chart2-subtitle").textContent = "막대를 눌러 해당 월을 바로 살펴보세요";
      $("chart2-legend").innerHTML = "";
      const recent6 = (d.recent_6_months || []).map((item) => ({
        ...item,
        tooltipTitle: `${item.year}년 ${item.month}월`
      }));
      const hlIdx = recent6.findIndex((it) => it.year === state.year && it.month === state.month);
      C.renderSingleBarChart(c2, recent6, {
        tooltipEl,
        highlightIndex: hlIdx >= 0 ? hlIdx : recent6.length - 1,
        ariaLabel: "최근 6개월 지출 추이",
        onBarClick: (item) => {
          if (item.year && item.month) {
            state.year = item.year;
            state.month = item.month;
            state.quarter = Math.floor((item.month - 1) / 3) + 1;
            loadDashboard();
          }
        }
      });
    } else if (mode === "quarterly") {
      const prevYear = state.year - 1;
      $("chart1-title").textContent = `${state.year}년 vs ${prevYear}년 분기별 비교`;
      $("chart1-subtitle").textContent = "분기를 누르면 해당 분기로 전환돼요";
      $("chart1-legend").innerHTML = `
        <span class="legend-item"><span class="legend-swatch" style="background:var(--accent)"></span>${state.year}년</span>
        <span class="legend-item"><span class="legend-swatch" style="background:var(--chart-prev)"></span>${prevYear}년</span>
      `;
      const qComp = d.quarters_comparison || [];
      const qHl = qComp.findIndex((q) => Number(q.quarter) === state.quarter);
      C.renderGroupedBarChart(c1, qComp, {
        tooltipEl,
        currentKey: "current_year",
        prevKey: "prev_year",
        currentLabel: `${state.year}년`,
        prevLabel: `${prevYear}년`,
        highlightIndex: qHl >= 0 ? qHl : undefined,
        ariaLabel: "분기별 올해 vs 작년 비교",
        onBarClick: (item) => {
          if (item.quarter) {
            state.quarter = Number(item.quarter);
            state.month = (state.quarter - 1) * 3 + 1;
            loadDashboard();
          }
        }
      });

      $("chart2-title").textContent = `${state.quarter}분기 월별 지출 (올해 vs 작년)`;
      $("chart2-subtitle").textContent = "월을 누르면 해당 월간 상세로 이동해요";
      $("chart2-legend").innerHTML = `
        <span class="legend-item"><span class="legend-swatch" style="background:var(--accent)"></span>${state.year}년</span>
        <span class="legend-item"><span class="legend-swatch" style="background:var(--chart-prev)"></span>${prevYear}년</span>
      `;
      C.renderGroupedBarChart(c2, d.months_in_quarter || [], {
        tooltipEl,
        currentKey: "total",
        prevKey: "prev_year_total",
        currentLabel: `${state.year}년`,
        prevLabel: `${prevYear}년`,
        ariaLabel: "선택 분기 내 월별 올해 vs 작년 비교",
        onBarClick: (item) => {
          if (item.month) {
            state.mode = "monthly";
            state.month = Number(item.month);
            loadDashboard();
          }
        }
      });
    } else {
      const prevYear = state.year - 1;
      $("chart1-title").textContent = `1월~12월 월별 지출 (${state.year} vs ${prevYear})`;
      $("chart1-subtitle").textContent = "막대(올해)와 주황 선(작년)을 비교해 보세요";
      $("chart1-legend").innerHTML = `
        <span class="legend-item"><span class="legend-swatch" style="background:var(--accent)"></span>${state.year}년</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#F59F00"></span>${prevYear}년</span>
      `;
      C.renderYearlyMonthlyChart(c1, d.monthly_comparison || [], {
        tooltipEl,
        currentLabel: `${state.year}년`,
        prevLabel: `${prevYear}년`,
        onBarClick: (item) => {
          if (item.month) {
            state.mode = "monthly";
            state.month = Number(item.month);
            state.quarter = Math.floor((state.month - 1) / 3) + 1;
            loadDashboard();
          }
        }
      });

      $("chart2-title").textContent = "연도별 총 지출 비교";
      $("chart2-subtitle").textContent = "연도를 눌러 해당 연간 리포트를 확인하세요";
      $("chart2-legend").innerHTML = "";
      const yTotals = (d.yearly_totals || []).map((yt) => ({
        ...yt,
        label: `${yt.year}년`,
        tooltipTitle: `${yt.year}년 연간 총 지출`
      }));
      const yHl = yTotals.findIndex((yt) => Number(yt.year) === state.year);
      C.renderSingleBarChart(c2, yTotals, {
        tooltipEl,
        highlightIndex: yHl >= 0 ? yHl : yTotals.length - 1,
        ariaLabel: "연도별 총 지출 비교",
        onBarClick: (item) => {
          if (item.year) {
            state.year = Number(item.year);
            loadDashboard();
          }
        }
      });
    }
  }

  function renderCardBreakdown(byCard) {
    const el = $("card-breakdown");
    if (!byCard || byCard.length === 0) {
      el.innerHTML = `<div class="empty-state">해당 기간의 카드 사용 내역이 없습니다.</div>`;
      return;
    }

    const maxTotal = Math.max(...byCard.map((c) => Math.max(0, Number(c.total) || 0)), 1);
    el.innerHTML = byCard
      .map((item) => {
        const brand = getCardBrand(item.card_company);
        const barW = Math.min(100, Math.max(3, (Math.max(0, Number(item.total) || 0) / maxTotal) * 100));
        const isEeum = item.card_company === "인천e음";
        return `
          <div class="card-row" data-filter-card="${escapeHtml(item.card_company)}">
            <div class="card-row-top">
              <div class="card-row-left">
                <span class="card-pill-dot" style="background:${brand.color}"></span>
                <span class="card-name">${escapeHtml(item.card_company)}</span>
                ${isEeum ? `<span class="eeum-card-tag">e음 · 체크 30%</span>` : ""}
                <span class="card-meta-count tabular">${Number(item.count || 0)}건</span>
              </div>
              <div class="card-row-right">
                <span class="card-amt tabular">${C.formatKRW(item.total)}</span>
                <span class="card-pct tabular">${Number(item.pct || 0).toFixed(1)}%</span>
              </div>
            </div>
            <div class="mini-bar-track">
              <div class="mini-bar-fill" style="width:${barW.toFixed(1)}%;background:${brand.color}"></div>
            </div>
          </div>
        `;
      })
      .join("");

    el.querySelectorAll(".card-row").forEach((row) => {
      row.addEventListener("click", () => {
        jumpToTransactions({ card: row.dataset.filterCard });
      });
    });
  }

  function renderCategoryDonut(byCategory) {
    const donutEl = $("category-donut");
    const legendEl = $("category-legend");
    const valid = (byCategory || []).filter((c) => Number(c.total) > 0);

    if (valid.length === 0) {
      C.renderDonutChart(donutEl, [], { colorMap: CATEGORY_COLORS });
      legendEl.innerHTML = `<div class="empty-state">카테고리별 지출 내역이 없습니다.</div>`;
      return;
    }

    legendEl.innerHTML = valid
      .map(
        (cat, idx) => `
          <div class="cat-legend-row" data-cat-idx="${idx}" data-cat-name="${escapeHtml(cat.category)}" title="${escapeHtml(CATEGORY_DESCRIPTIONS[cat.category] || "")}">
            <div class="cat-legend-left">
              <span class="cat-dot" style="background:${getCategoryColor(cat.category)}"></span>
              <span class="cat-name">${escapeHtml(cat.category)}</span>
              <span class="cat-pct tabular">${Number(cat.pct || 0).toFixed(1)}%</span>
            </div>
            <span class="cat-amt tabular">${C.formatKRW(cat.total)}</span>
          </div>
        `
      )
      .join("");

    const rows = Array.from(legendEl.querySelectorAll(".cat-legend-row"));
    state.donutCtrl = C.renderDonutChart(donutEl, valid, {
      colorMap: CATEGORY_COLORS,
      onHighlight: (activeIdx) => {
        rows.forEach((r, idx) => r.classList.toggle("active", idx === activeIdx));
      },
      onSelectCategory: (catName) => {
        jumpToTransactions({ category: catName });
      }
    });

    rows.forEach((row, idx) => {
      row.addEventListener("mouseenter", () => state.donutCtrl && state.donutCtrl.highlight(idx));
      row.addEventListener("mouseleave", () => state.donutCtrl && state.donutCtrl.highlight(null));
      row.addEventListener("click", () => {
        jumpToTransactions({ category: row.dataset.catName });
      });
    });
  }

  function renderTopMerchants(merchants) {
    const el = $("top-merchants");
    if (!merchants || merchants.length === 0) {
      el.innerHTML = `<div class="empty-state">집계된 가맹점 내역이 없습니다.</div>`;
      return;
    }

    el.innerHTML = merchants
      .slice(0, 5)
      .map(
        (m, i) => `
          <div class="merchant-row" data-merchant="${escapeHtml(m.merchant)}">
            <div class="merchant-left">
              <span class="rank-badge ${i === 0 ? "top1" : ""} tabular">${i + 1}</span>
              <span class="merchant-name">${escapeHtml(m.merchant)}</span>
            </div>
            <div class="merchant-right">
              <div class="merchant-amt tabular">${C.formatKRW(m.total)}</div>
              <div class="merchant-cnt tabular">${Number(m.count || 0)}회 결제</div>
            </div>
          </div>
        `
      )
      .join("");

    el.querySelectorAll(".merchant-row").forEach((row) => {
      row.addEventListener("click", () => {
        jumpToTransactions({ q: row.dataset.merchant });
      });
    });
  }

  function renderTransactionRowHTML(tx, showDate = false) {
    const brand = getCardBrand(tx.card_company);
    const isCancel = tx.tx_type === "cancel" || Number(tx.amount) < 0;
    const inst = Number(tx.installment_months || 0);
    const datePart = String(tx.tx_datetime || "").slice(5, 10).replace("-", "/");
    const timePart = formatTimeShort(tx.tx_datetime);
    const cardLabel = tx.card_last4 ? `${tx.card_company}(${tx.card_last4})` : tx.card_company;
    const pm = PAYMENT_METHOD_META[tx.payment_method] || PAYMENT_METHOD_META.credit;
    const special = tx.tax_special_type && tx.tax_special_type !== "none" ? TAX_SPECIAL_LABELS[tx.tax_special_type] : "";

    return `
      <div class="tx-item" data-tx-id="${tx.id}">
        <div class="tx-item-left">
          <div class="tx-card-avatar" style="background:${brand.color};color:${brand.text}">${escapeHtml(brand.short)}</div>
          <div class="tx-info">
            <div class="tx-merchant-line">
              <span class="tx-merchant">${escapeHtml(tx.merchant)}</span>
              ${isCancel ? `<span class="tx-badge cancel">취소</span>` : ""}
              ${inst > 0 ? `<span class="tx-badge inst">${inst}개월</span>` : ""}
            </div>
            <div class="tx-sub-line">
              <span>${escapeHtml(cardLabel)}</span>
              <span class="tx-badge ${pm.cls}">${escapeHtml(pm.short)}</span>
              <span class="tx-badge cat">${escapeHtml(tx.category)}</span>
              ${special ? `<span class="tx-badge special">${escapeHtml(special)}</span>` : ""}
              ${tx.memo ? `<span>· ${escapeHtml(tx.memo)}</span>` : ""}
            </div>
          </div>
        </div>
        <div class="tx-item-right">
          <div class="tx-amount ${isCancel ? "cancel" : ""} tabular">${isCancel ? C.formatSignedKRW(tx.amount) : C.formatKRW(tx.amount)}</div>
          <div class="tx-time tabular">${showDate ? `${datePart} ` : ""}${timePart}</div>
        </div>
      </div>
    `;
  }

  function renderRecentTransactions(items) {
    const el = $("recent-tx-list");
    if (!items || items.length === 0) {
      el.innerHTML = `<div class="empty-state"><strong>아직 승인 내역이 없어요</strong>문자 테스트 탭에서 카드 문자를 보내 보세요!</div>`;
      return;
    }

    el.innerHTML = items.map((tx) => renderTransactionRowHTML(tx, true)).join("");
    el.querySelectorAll(".tx-item").forEach((row) => {
      row.addEventListener("click", () => {
        const tx = items.find((t) => String(t.id) === row.dataset.txId);
        if (tx) openTxModal(tx);
      });
    });
  }

  /* ================= TRANSACTIONS TAB ================= */
  function renderTransactions() {
    renderTxPeriodControlsUI();

    const isDefaultMonth =
      state.txFilters.periodMode === "month" &&
      state.txFilters.year === now.getFullYear() &&
      state.txFilters.month === now.getMonth() + 1;
    const hasActiveFilter =
      !isDefaultMonth ||
      Boolean(state.txFilters.card) ||
      Boolean(state.txFilters.category) ||
      Boolean(state.txFilters.paymentMethod) ||
      Boolean(state.txFilters.q.trim());
    $("tx-filter-reset").classList.toggle("hidden", !hasActiveFilter);

    $("tx-summary-count").textContent = `총 ${state.txTotal.toLocaleString("ko-KR")}건`;
    $("tx-summary-sum").textContent = C.formatKRW(state.txSum);

    const container = $("tx-list-container");
    if (!state.txList || state.txList.length === 0) {
      container.innerHTML = `
        <div class="card empty-state">
          <strong>조건에 맞는 결제 내역이 없어요</strong>
          필터를 바꾸거나 '+ 수동 입력'으로 내역을 추가해 보세요.
        </div>
      `;
      $("tx-load-more-wrap").classList.add("hidden");
      return;
    }

    // Group by YYYY-MM-DD
    const groups = new Map();
    state.txList.forEach((tx) => {
      const dayKey = String(tx.tx_datetime || "").slice(0, 10) || "날짜 미상";
      if (!groups.has(dayKey)) groups.set(dayKey, []);
      groups.get(dayKey).push(tx);
    });

    let html = "";
    groups.forEach((dayItems, dayKey) => {
      const daySum = dayItems.reduce((acc, t) => acc + Number(t.amount || 0), 0);
      html += `
        <div class="tx-day-card">
          <div class="tx-day-header">
            <span>${escapeHtml(formatDateHeader(dayKey))}</span>
            <span class="tx-day-total tabular">${C.formatKRW(daySum)}</span>
          </div>
          <div class="tx-day-items">
            ${dayItems.map((tx) => renderTransactionRowHTML(tx, false)).join("")}
          </div>
        </div>
      `;
    });

    container.innerHTML = html;
    container.querySelectorAll(".tx-item").forEach((row) => {
      row.addEventListener("click", () => {
        const tx = state.txList.find((t) => String(t.id) === row.dataset.txId);
        if (tx) openTxModal(tx);
      });
    });

    $("tx-load-more-wrap").classList.toggle("hidden", state.txList.length >= state.txTotal);
  }

  function jumpToTransactions({
    card = "",
    category = "",
    q = "",
    periodMode = null,
    year = null,
    month = null,
    dateFrom = null,
    dateTo = null
  } = {}) {
    if (periodMode) {
      state.txFilters.periodMode = periodMode;
      if (year) state.txFilters.year = year;
      if (month) state.txFilters.month = month;
      if (dateFrom) state.txFilters.dateFrom = dateFrom;
      if (dateTo) state.txFilters.dateTo = dateTo;
    } else if (state.mode === "monthly") {
      state.txFilters.periodMode = "month";
      state.txFilters.year = state.year;
      state.txFilters.month = state.month;
    } else if (state.mode === "quarterly") {
      const startM = (state.quarter - 1) * 3 + 1;
      const endM = startM + 2;
      const lastDay = new Date(state.year, endM, 0).getDate();
      state.txFilters.periodMode = "range";
      state.txFilters.dateFrom = `${state.year}-${pad2(startM)}-01`;
      state.txFilters.dateTo = `${state.year}-${pad2(endM)}-${pad2(lastDay)}`;
    } else {
      state.txFilters.periodMode = "range";
      state.txFilters.dateFrom = `${state.year}-01-01`;
      state.txFilters.dateTo = `${state.year}-12-31`;
    }
    state.txFilters.card = card;
    state.txFilters.category = category;
    state.txFilters.q = q;
    $("tx-filter-card").value = card;
    $("tx-filter-category").value = category;
    $("tx-search").value = q;
    $("tx-search-clear").classList.toggle("hidden", !q);
    switchTab("transactions");
  }

  /* ================= TRANSACTION MODAL (ADD / EDIT) ================= */
  function setModalTxType(txType) {
    document.querySelectorAll("#tx-form .type-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.txType === txType);
    });
    $("tx-form").dataset.txType = txType;
  }

  function openTxModal(tx = null) {
    const isEdit = Boolean(tx && tx.id);
    $("tx-modal-title").textContent = isEdit ? "결제 내역 수정" : "결제 내역 수동 입력";
    $("tx-field-id").value = isEdit ? String(tx.id) : "";
    $("tx-field-merchant").value = isEdit ? tx.merchant || "" : "";
    $("tx-field-amount").value = isEdit ? Math.abs(Number(tx.raw_amount ?? tx.amount ?? 0)) : "";

    const cards = (state.meta && state.meta.card_companies) || DEFAULT_CARDS;
    const cats = (state.meta && state.meta.categories) || DEFAULT_CATEGORIES;
    populateSelect($("tx-field-card"), cards, null, isEdit ? tx.card_company : cards[0]);
    populateSelect($("tx-field-category"), cats, null, isEdit ? tx.category : cats[0]);

    // If tx has a card_company not in default list, ensure it's selectable
    if (isEdit && tx.card_company && !cards.includes(tx.card_company)) {
      const opt = document.createElement("option");
      opt.value = tx.card_company;
      opt.textContent = tx.card_company;
      $("tx-field-card").appendChild(opt);
      $("tx-field-card").value = tx.card_company;
    }

    $("tx-field-datetime").value = toDatetimeLocalValue(isEdit ? tx.tx_datetime : null);
    $("tx-field-installment").value = isEdit ? String(tx.installment_months || 0) : "0";
    $("tx-field-method").value = isEdit && tx.payment_method ? tx.payment_method : "credit";
    $("tx-field-special").value = isEdit && tx.tax_special_type ? tx.tax_special_type : "none";
    $("tx-field-memo").value = isEdit ? tx.memo || "" : "";
    setModalTxType(isEdit && (tx.tx_type === "cancel" || Number(tx.amount) < 0) ? "cancel" : "approval");

    const rawWrap = $("tx-raw-sms-wrap");
    if (isEdit && tx.raw_sms) {
      rawWrap.classList.remove("hidden");
      $("tx-raw-sms-text").textContent = tx.raw_sms;
    } else {
      rawWrap.classList.add("hidden");
    }

    $("tx-delete-btn").classList.toggle("hidden", !isEdit);
    $("tx-save-btn").textContent = isEdit ? "수정 내용 저장" : "결제 내역 추가";

    $("tx-modal").classList.remove("hidden");
  }

  function closeModal(modalId) {
    const el = $(modalId);
    if (el) el.classList.add("hidden");
  }

  function openConfirm(title, desc, okLabel, onConfirm) {
    $("confirm-title").textContent = title;
    $("confirm-desc").textContent = desc;
    $("confirm-ok").textContent = okLabel || "진행하기";
    state.confirmCallback = onConfirm;
    $("confirm-modal").classList.remove("hidden");
  }

  async function handleTxFormSubmit(evt) {
    evt.preventDefault();
    const id = $("tx-field-id").value;
    const txType = $("tx-form").dataset.txType || "approval";
    const rawAmt = Math.abs(Math.round(Number($("tx-field-amount").value) || 0));
    if (rawAmt <= 0) {
      showToast("올바른 금액을 입력해 주세요.", true);
      return;
    }

    const dtVal = $("tx-field-datetime").value;
    const txDatetime = dtVal.length === 16 ? dtVal + ":00" : dtVal;

    const payload = {
      merchant: $("tx-field-merchant").value.trim(),
      amount: txType === "cancel" ? -rawAmt : rawAmt,
      card_company: $("tx-field-card").value,
      category: $("tx-field-category").value,
      installment_months: Number($("tx-field-installment").value || 0),
      payment_method: $("tx-field-method").value || "credit",
      tax_special_type: $("tx-field-special").value || "none",
      tx_datetime: txDatetime,
      memo: $("tx-field-memo").value.trim(),
      tx_type: txType
    };

    const btn = $("tx-save-btn");
    btn.disabled = true;
    try {
      const res = id
        ? await apiFetch(`/api/transactions/${encodeURIComponent(id)}`, { method: "PATCH", body: payload })
        : await apiFetch("/api/transactions", { method: "POST", body: payload });

      if (res.ok) {
        closeModal("tx-modal");
        showToast(id ? "결제 내역을 수정했어요." : `${payload.merchant} ${C.formatKRW(payload.amount)} 추가됨`);
        scheduleLiveRefresh();
      } else if (res.networkError && Offline) {
        const offRes = id ? Offline.updateTransaction(id, payload) : Offline.addTransaction(payload);
        if (offRes.ok) {
          closeModal("tx-modal");
          showToast("오프라인 저장됨 · 연결 시 자동 동기화돼요");
          scheduleLiveRefresh();
        } else {
          showToast(offRes.error || "오프라인 저장에 실패했습니다.", true);
        }
      } else {
        showToast((res.data && res.data.error) || "저장에 실패했습니다.", true);
      }
    } finally {
      btn.disabled = false;
    }
  }

  function handleTxDeleteClick() {
    const id = $("tx-field-id").value;
    if (!id) return;
    const merchant = $("tx-field-merchant").value || "이 내역";
    openConfirm("결제 내역 삭제", `"${merchant}" 내역을 정말 삭제할까요?`, "삭제하기", async () => {
      const res = await apiFetch(`/api/transactions/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (res.ok) {
        closeModal("tx-modal");
        showToast("결제 내역을 삭제했어요.");
        scheduleLiveRefresh();
      } else if (res.networkError && Offline) {
        const offRes = Offline.deleteTransaction(id);
        if (offRes.ok) {
          closeModal("tx-modal");
          showToast("오프라인 삭제됨 · 연결 시 자동 동기화돼요");
          scheduleLiveRefresh();
        } else {
          showToast(offRes.error || "삭제에 실패했습니다.", true);
        }
      } else {
        showToast("삭제에 실패했습니다.", true);
      }
    });
  }

  /* ================= 등록 탭 (카드 vs 인천e음 · 사진/다건/1건) ================= */
  function syncRegisterPanelsUI() {
    const src = state.regSource === "eeum" ? "eeum" : "card";
    const sub = ["ocr", "bulk", "single"].includes(state.simSubTab) ? state.simSubTab : "bulk";

    // Source indicator (2-way)
    const srcIdx = src === "eeum" ? 1 : 0;
    const srcInd = $("reg-source-indicator");
    if (srcInd) srcInd.style.transform = `translateX(${srcIdx * 100}%)`;
    document.querySelectorAll(".reg-source-btn").forEach((btn) => {
      const active = btn.dataset.regSource === src;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    const cardGroup = $("reg-group-card");
    const eeumGroup = $("reg-group-eeum");
    if (cardGroup) cardGroup.classList.toggle("active", src === "card");
    if (eeumGroup) eeumGroup.classList.toggle("active", src === "eeum");

    // Method sub-tab indicator (3-way: ocr | bulk | single)
    const subOrder = ["ocr", "bulk", "single"];
    const subIdx = subOrder.indexOf(sub);
    const subInd = $("sim-subtab-indicator");
    if (subInd) subInd.style.transform = `translateX(${subIdx * 100}%)`;
    document.querySelectorAll(".sim-subtab-btn").forEach((btn) => {
      const active = btn.dataset.simSubtab === sub;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    if (src === "card") {
      ["ocr", "bulk", "single"].forEach((k) => {
        const panel = $(`sim-panel-${k}`);
        if (panel) panel.classList.toggle("active", k === sub);
      });
    } else {
      const multiPanel = $("eeum-reg-panel-multi");
      const singlePanel = $("eeum-reg-panel-single");
      const textBlock = $("eeum-text-block");
      const titleEl = $("eeum-reg-multi-title");
      const subEl = $("eeum-reg-multi-sub");
      if (multiPanel) multiPanel.classList.toggle("active", sub !== "single");
      if (singlePanel) singlePanel.classList.toggle("active", sub === "single");
      if (textBlock) textBlock.classList.toggle("hidden", sub === "ocr");
      if (titleEl) {
        titleEl.textContent =
          sub === "ocr" ? "📷 인천e음 이용내역 사진 올리기" : "✨ 인천e음 사진 · 텍스트 다건 등록";
      }
      if (subEl) {
        subEl.textContent =
          sub === "ocr"
            ? "이용내역 캡처를 올리면 이용내역·캐시(충전)로 구분해 보여드려요. 확인 후 등록하세요!"
            : "사진 여러 장과 텍스트(라이브 텍스트) 모두 분석해서 이용내역·캐시(충전) 확인 후 등록할 수 있어요!";
      }
    }
  }

  function switchRegSource(source) {
    state.regSource = source === "eeum" ? "eeum" : "card";
    syncRegisterPanelsUI();
  }

  function switchSimSubTab(subTab) {
    if (subTab === "eeum") {
      state.regSource = "eeum";
      state.simSubTab = "bulk";
      syncRegisterPanelsUI();
      return;
    }
    state.simSubTab = ["ocr", "bulk", "single"].includes(subTab) ? subTab : "bulk";
    syncRegisterPanelsUI();
  }

  function openRegisterTab(source = "card", subTab = "bulk") {
    state.regSource = source === "eeum" ? "eeum" : "card";
    state.simSubTab = ["ocr", "bulk", "single"].includes(subTab) ? subTab : "bulk";
    switchTab("simulator");
    syncRegisterPanelsUI();
  }

  async function handleBulkPhotoFiles(fileList) {
    const files = Array.from(fileList || []).filter((f) => f && f.type && f.type.startsWith("image/"));
    if (files.length === 0) {
      showToast("이미지 파일(JPG, PNG 등)을 선택해 주세요.", true);
      return;
    }
    if (state.bulk.photoBusy) return;
    state.bulk.photoBusy = true;

    const prog = $("bulk-photo-progress");
    const progTxt = $("bulk-photo-progress-text");
    if (prog) prog.classList.remove("hidden");
    let addedCount = 0;

    try {
      for (let i = 0; i < files.length; i++) {
        const f = files[i];
        if (progTxt) progTxt.textContent = `사진 ${i + 1}/${files.length} 분석 중 (${f.name || "스크린샷"})...`;
        const b64 = await compressImageToBase64(f);
        const res = await apiFetch("/api/sms/ocr", {
          method: "POST",
          skipWhenOffline: false,
          timeoutMs: 60000,
          body: {
            image_base64: b64,
            filename: f.name || `photo_${i + 1}.jpg`,
            auto_save: false
          }
        });
        if (res.authRequired) return;
        if (!res.ok || !res.data || !res.data.ok) {
          showToast((res.data && res.data.error) || `${f.name || "사진"} 인식에 실패했습니다.`, true);
          continue;
        }
        const items = Array.isArray(res.data.items) ? res.data.items : [];
        items.forEach((it, idx) => {
          const st = it.status === "duplicate" ? "duplicate" : "ready";
          state.bulk.items.push({
            bulkId: `bp_${Date.now()}_${i}_${idx}_${Math.random().toString(36).slice(2, 5)}`,
            status: st,
            selected: st === "ready",
            parsed: it.parsed || it.transaction || null,
            transaction: it.transaction || null
          });
          addedCount += 1;
        });
      }
      renderBulkPreview();
      if (addedCount > 0) {
        showToast(`사진에서 ${addedCount}건을 다건 목록에 추가했어요! 확인 후 등록해 주세요.`);
      } else {
        showToast("사진에서 카드 내역을 찾지 못했어요. 텍스트 붙여넣기도 함께 이용해 보세요.", true);
      }
    } finally {
      state.bulk.photoBusy = false;
      if (prog) prog.classList.add("hidden");
    }
  }

  /* ================= DEDICATED 인천e음 한눈에 대시보드 ================= */
  function getEeumPeriodLabel() {
    const ed = state.eeumDash;
    if (ed.mode === "monthly") return `${ed.year}년 ${ed.month}월`;
    if (ed.mode === "quarterly") return `${ed.year}년 ${ed.quarter}분기`;
    return `${ed.year}년`;
  }

  function isCurrentEeumPeriod() {
    const ed = state.eeumDash;
    const cy = now.getFullYear();
    const cm = now.getMonth() + 1;
    const cq = Math.floor(now.getMonth() / 3) + 1;
    if (ed.mode === "monthly") return ed.year === cy && ed.month === cm;
    if (ed.mode === "quarterly") return ed.year === cy && ed.quarter === cq;
    return ed.year === cy;
  }

  function updateEeumPeriodControlsUI() {
    const ed = state.eeumDash;
    const modeIdx = ed.mode === "monthly" ? 0 : ed.mode === "quarterly" ? 1 : 2;
    const ind = $("eeum-segment-indicator");
    if (ind) ind.style.transform = `translateX(${modeIdx * 100}%)`;
    document.querySelectorAll(".eeum-mode-btn[data-eeum-mode]").forEach((btn) => {
      const active = btn.dataset.eeumMode === ed.mode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    const lbl = $("eeum-period-label");
    if (lbl) lbl.textContent = getEeumPeriodLabel();
    const todayBtn = $("eeum-period-today-btn");
    if (todayBtn) {
      todayBtn.classList.toggle("hidden", isCurrentEeumPeriod());
      todayBtn.textContent = ed.mode === "monthly" ? "이번달" : ed.mode === "quarterly" ? "이번분기" : "올해";
    }
  }

  function stepEeumPeriod(delta) {
    const ed = state.eeumDash;
    if (ed.mode === "monthly") {
      let m = ed.month + delta;
      let y = ed.year;
      if (m < 1) {
        m = 12;
        y -= 1;
      } else if (m > 12) {
        m = 1;
        y += 1;
      }
      ed.year = y;
      ed.month = m;
      ed.quarter = Math.floor((m - 1) / 3) + 1;
    } else if (ed.mode === "quarterly") {
      let q = ed.quarter + delta;
      let y = ed.year;
      if (q < 1) {
        q = 4;
        y -= 1;
      } else if (q > 4) {
        q = 1;
        y += 1;
      }
      ed.year = y;
      ed.quarter = q;
      ed.month = (q - 1) * 3 + 1;
    } else {
      ed.year += delta;
    }
    loadEeumDashboard();
  }

  function resetEeumToTodayPeriod() {
    const ed = state.eeumDash;
    ed.year = now.getFullYear();
    ed.month = now.getMonth() + 1;
    ed.quarter = Math.floor(now.getMonth() / 3) + 1;
    loadEeumDashboard();
  }

  function jumpToEeumTransactions({ category = "", q = "", allTime = false } = {}) {
    const ed = state.eeumDash;
    if (allTime) {
      jumpToTransactions({ card: "인천e음", category, q, periodMode: "all" });
    } else if (ed.mode === "monthly") {
      jumpToTransactions({ card: "인천e음", category, q, periodMode: "month", year: ed.year, month: ed.month });
    } else if (ed.mode === "quarterly") {
      const startM = (ed.quarter - 1) * 3 + 1;
      const endM = startM + 2;
      const lastDay = new Date(ed.year, endM, 0).getDate();
      jumpToTransactions({
        card: "인천e음",
        category,
        q,
        periodMode: "range",
        dateFrom: `${ed.year}-${pad2(startM)}-01`,
        dateTo: `${ed.year}-${pad2(endM)}-${pad2(lastDay)}`
      });
    } else {
      jumpToTransactions({
        card: "인천e음",
        category,
        q,
        periodMode: "range",
        dateFrom: `${ed.year}-01-01`,
        dateTo: `${ed.year}-12-31`
      });
    }
  }

  async function loadEeumDashboard() {
    const ed = state.eeumDash;
    updateEeumPeriodControlsUI();

    const qs = new URLSearchParams({
      year: String(ed.year),
      month: String(ed.month),
      quarter: String(ed.quarter),
      card: "인천e음"
    });
    const txQs = new URLSearchParams({ card: "인천e음", limit: "5", offset: "0" });

    const [sumRes, txRes] = await Promise.all([
      apiFetch(`/api/analytics/summary?${qs.toString()}`),
      apiFetch(`/api/transactions?${txQs.toString()}`)
    ]);
    if (sumRes.authRequired || txRes.authRequired) return;

    let summary = sumRes.ok ? sumRes.data : null;
    let recent = txRes.ok && txRes.data ? txRes.data.items || [] : null;
    if (!summary && sumRes.networkError && Offline) {
      summary = Offline.computeAnalyticsSummary(ed.year, ed.month, ed.quarter, "인천e음");
    }
    if (!recent && txRes.networkError && Offline) {
      recent = Offline.listTransactions({ card: "인천e음", limit: 5, offset: 0 }).items || [];
    }
    if (summary) ed.summary = summary;
    if (recent) ed.recentTx = recent;
    renderEeumDashboard();
  }

  // Backward-compatible alias used after saving 인천e음 entries
  async function loadEeumSummary() {
    await loadEeumDashboard();
  }

  function renderEeumDashboard() {
    updateEeumPeriodControlsUI();
    const ed = state.eeumDash;
    if (!ed.summary) return;

    C.hideTooltip($("chart-tooltip"));
    const mode = ed.mode;
    const d = ed.summary[mode];
    if (!d) return;

    // 1. Hero Card
    const subtitleMap = {
      monthly: `${ed.month}월 인천e음 사용액`,
      quarterly: `${ed.year}년 ${ed.quarter}분기 인천e음`,
      yearly: `${ed.year}년 연간 인천e음`
    };
    $("eeum-hero-subtitle").textContent = subtitleMap[mode];
    $("eeum-hero-tx-count").textContent = `${Number(d.count || 0).toLocaleString("ko-KR")}건`;
    $("eeum-hero-amount").textContent = C.formatKRW(d.total);

    const deltasEl = $("eeum-hero-deltas");
    const metricsEl = $("eeum-hero-metrics");
    const estDeduct30 = Math.round(Math.max(0, Number(d.total || 0)) * 0.3);

    if (mode === "monthly") {
      deltasEl.innerHTML =
        buildDeltaPill("전월 대비", d.prev_month_diff, d.prev_month_pct) +
        buildCompactPctPill("전년 동월", d.prev_year_same_month_diff, d.prev_year_same_month_pct);
      const cancelSub =
        Number(d.cancel_count || 0) > 0
          ? `취소 ${d.cancel_count}건 (${C.formatKRW(Math.abs(d.cancel_total || 0))})`
          : "하루 평균 인천e음 결제";
      metricsEl.innerHTML = `
        <div class="metric-box">
          <div class="metric-label">일평균 지출</div>
          <div class="metric-value tabular">${C.formatKRW(d.daily_average)}</div>
          <div class="metric-sub">${escapeHtml(cancelSub)}</div>
        </div>
        <div class="metric-box">
          <div class="metric-label">체크 30% 공제 대상</div>
          <div class="metric-value tabular">${C.formatKRW(estDeduct30)}</div>
          <div class="metric-sub">연말정산 체크카드 합산</div>
        </div>
      `;
    } else if (mode === "quarterly") {
      deltasEl.innerHTML =
        buildDeltaPill("전분기 대비", d.prev_quarter_diff, d.prev_quarter_pct) +
        buildCompactPctPill("전년 동분기", d.prev_year_same_quarter_diff, d.prev_year_same_quarter_pct);
      metricsEl.innerHTML = `
        <div class="metric-box">
          <div class="metric-label">분기 월평균</div>
          <div class="metric-value tabular">${C.formatKRW(d.monthly_average)}</div>
          <div class="metric-sub">3개월 평균 사용액</div>
        </div>
        <div class="metric-box">
          <div class="metric-label">체크 30% 공제 대상</div>
          <div class="metric-value tabular">${C.formatKRW(estDeduct30)}</div>
          <div class="metric-sub">연말정산 체크카드 합산</div>
        </div>
      `;
    } else {
      deltasEl.innerHTML = buildDeltaPill("전년 대비", d.prev_year_diff, d.prev_year_pct);
      const peakStr = d.peak_month ? `${d.peak_month.month}월 (${C.formatKRW(d.peak_month.total)})` : "-";
      metricsEl.innerHTML = `
        <div class="metric-box">
          <div class="metric-label">연간 월평균</div>
          <div class="metric-value tabular">${C.formatKRW(d.monthly_average)}</div>
          <div class="metric-sub">최다 지출: ${escapeHtml(peakStr)}</div>
        </div>
        <div class="metric-box">
          <div class="metric-label">체크 30% 공제 대상</div>
          <div class="metric-value tabular">${C.formatKRW(estDeduct30)}</div>
          <div class="metric-sub">연말정산 체크카드 합산</div>
        </div>
      `;
    }

    // 2. Charts (mirrors 한눈에)
    const tooltipEl = $("chart-tooltip");
    const c1 = $("eeum-chart1-container");
    const c2 = $("eeum-chart2-container");

    if (mode === "monthly") {
      $("eeum-chart1-title").textContent = "당월 vs 전월 인천e음 누적 지출";
      $("eeum-chart1-subtitle").textContent = "일별 누적 소비 페이스를 한눈에 비교해요";
      $("eeum-chart1-legend").innerHTML = `
        <span class="legend-item"><span class="legend-swatch" style="background:#0EA5E9"></span>${ed.month}월</span>
        <span class="legend-item"><span class="legend-swatch dashed"></span>전월</span>
      `;
      const series = d.daily_series || [];
      let cutoffDay = series.length;
      if (ed.year === now.getFullYear() && ed.month === now.getMonth() + 1) {
        const lastActive = series.reduce((mx, row) => (Number(row.current) !== 0 ? Math.max(mx, Number(row.day)) : mx), 0);
        cutoffDay = Math.max(now.getDate(), lastActive);
      }
      C.renderCumulativeLineChart(c1, series, {
        tooltipEl,
        currentLabel: `${ed.month}월`,
        prevLabel: "전월",
        cutoffDay
      });

      $("eeum-chart2-title").textContent = "최근 6개월 인천e음 추이";
      $("eeum-chart2-subtitle").textContent = "막대를 눌러 해당 월을 바로 살펴보세요";
      $("eeum-chart2-legend").innerHTML = "";
      const recent6 = (d.recent_6_months || []).map((item) => ({
        ...item,
        tooltipTitle: `${item.year}년 ${item.month}월`
      }));
      const hlIdx = recent6.findIndex((it) => it.year === ed.year && it.month === ed.month);
      C.renderSingleBarChart(c2, recent6, {
        tooltipEl,
        highlightIndex: hlIdx >= 0 ? hlIdx : recent6.length - 1,
        ariaLabel: "최근 6개월 인천e음 추이",
        onBarClick: (item) => {
          if (item.year && item.month) {
            ed.year = item.year;
            ed.month = item.month;
            ed.quarter = Math.floor((item.month - 1) / 3) + 1;
            loadEeumDashboard();
          }
        }
      });
    } else if (mode === "quarterly") {
      const prevYear = ed.year - 1;
      $("eeum-chart1-title").textContent = `${ed.year}년 vs ${prevYear}년 분기별 인천e음`;
      $("eeum-chart1-subtitle").textContent = "분기를 누르면 해당 분기로 전환돼요";
      $("eeum-chart1-legend").innerHTML = `
        <span class="legend-item"><span class="legend-swatch" style="background:var(--accent)"></span>${ed.year}년</span>
        <span class="legend-item"><span class="legend-swatch" style="background:var(--chart-prev)"></span>${prevYear}년</span>
      `;
      const qComp = d.quarters_comparison || [];
      const qHl = qComp.findIndex((q) => Number(q.quarter) === ed.quarter);
      C.renderGroupedBarChart(c1, qComp, {
        tooltipEl,
        currentKey: "current_year",
        prevKey: "prev_year",
        currentLabel: `${ed.year}년`,
        prevLabel: `${prevYear}년`,
        highlightIndex: qHl >= 0 ? qHl : undefined,
        ariaLabel: "인천e음 분기별 올해 vs 작년 비교",
        onBarClick: (item) => {
          if (item.quarter) {
            ed.quarter = Number(item.quarter);
            ed.month = (ed.quarter - 1) * 3 + 1;
            loadEeumDashboard();
          }
        }
      });

      $("eeum-chart2-title").textContent = `${ed.quarter}분기 월별 인천e음 (올해 vs 작년)`;
      $("eeum-chart2-subtitle").textContent = "월을 누르면 해당 월간 상세로 이동해요";
      $("eeum-chart2-legend").innerHTML = `
        <span class="legend-item"><span class="legend-swatch" style="background:var(--accent)"></span>${ed.year}년</span>
        <span class="legend-item"><span class="legend-swatch" style="background:var(--chart-prev)"></span>${prevYear}년</span>
      `;
      C.renderGroupedBarChart(c2, d.months_in_quarter || [], {
        tooltipEl,
        currentKey: "total",
        prevKey: "prev_year_total",
        currentLabel: `${ed.year}년`,
        prevLabel: `${prevYear}년`,
        ariaLabel: "인천e음 선택 분기 내 월별 비교",
        onBarClick: (item) => {
          if (item.month) {
            ed.mode = "monthly";
            ed.month = Number(item.month);
            loadEeumDashboard();
          }
        }
      });
    } else {
      const prevYear = ed.year - 1;
      $("eeum-chart1-title").textContent = `1월~12월 월별 인천e음 (${ed.year} vs ${prevYear})`;
      $("eeum-chart1-subtitle").textContent = "막대(올해)와 주황 선(작년)을 비교해 보세요";
      $("eeum-chart1-legend").innerHTML = `
        <span class="legend-item"><span class="legend-swatch" style="background:var(--accent)"></span>${ed.year}년</span>
        <span class="legend-item"><span class="legend-swatch" style="background:#F59F00"></span>${prevYear}년</span>
      `;
      C.renderYearlyMonthlyChart(c1, d.monthly_comparison || [], {
        tooltipEl,
        currentLabel: `${ed.year}년`,
        prevLabel: `${prevYear}년`,
        onBarClick: (item) => {
          if (item.month) {
            ed.mode = "monthly";
            ed.month = Number(item.month);
            ed.quarter = Math.floor((item.month - 1) / 3) + 1;
            loadEeumDashboard();
          }
        }
      });

      $("eeum-chart2-title").textContent = "연도별 인천e음 총 지출 비교";
      $("eeum-chart2-subtitle").textContent = "연도를 눌러 해당 연간 리포트를 확인하세요";
      $("eeum-chart2-legend").innerHTML = "";
      const yTotals = (d.yearly_totals || []).map((yt) => ({
        ...yt,
        label: `${yt.year}년`,
        tooltipTitle: `${yt.year}년 인천e음 총 지출`
      }));
      const yHl = yTotals.findIndex((yt) => Number(yt.year) === ed.year);
      C.renderSingleBarChart(c2, yTotals, {
        tooltipEl,
        highlightIndex: yHl >= 0 ? yHl : yTotals.length - 1,
        ariaLabel: "연도별 인천e음 총 지출 비교",
        onBarClick: (item) => {
          if (item.year) {
            ed.year = Number(item.year);
            loadEeumDashboard();
          }
        }
      });
    }

    // 3. Category Donut
    const donutEl = $("eeum-category-donut");
    const legendEl = $("eeum-category-legend");
    const validCats = (d.by_category || []).filter((c) => Number(c.total) > 0);
    if (validCats.length === 0) {
      C.renderDonutChart(donutEl, [], { colorMap: CATEGORY_COLORS });
      legendEl.innerHTML = `<div class="empty-state">해당 기간의 인천e음 카테고리 내역이 없어요.</div>`;
    } else {
      legendEl.innerHTML = validCats
        .map(
          (cat, idx) => `
            <div class="cat-legend-row" data-eeum-cat-idx="${idx}" data-eeum-cat-name="${escapeHtml(cat.category)}">
              <div class="cat-legend-left">
                <span class="cat-dot" style="background:${getCategoryColor(cat.category)}"></span>
                <span class="cat-name">${escapeHtml(cat.category)}</span>
                <span class="cat-pct tabular">${Number(cat.pct || 0).toFixed(1)}%</span>
              </div>
              <span class="cat-amt tabular">${C.formatKRW(cat.total)}</span>
            </div>
          `
        )
        .join("");
      const rows = Array.from(legendEl.querySelectorAll(".cat-legend-row"));
      ed.donutCtrl = C.renderDonutChart(donutEl, validCats, {
        colorMap: CATEGORY_COLORS,
        onHighlight: (activeIdx) => {
          rows.forEach((r, idx) => r.classList.toggle("active", idx === activeIdx));
        },
        onSelectCategory: (catName) => {
          jumpToEeumTransactions({ category: catName });
        }
      });
      rows.forEach((row, idx) => {
        row.addEventListener("mouseenter", () => ed.donutCtrl && ed.donutCtrl.highlight(idx));
        row.addEventListener("mouseleave", () => ed.donutCtrl && ed.donutCtrl.highlight(null));
        row.addEventListener("click", () => jumpToEeumTransactions({ category: row.dataset.eeumCatName }));
      });
    }

    // 4. Top 5 Merchants
    const mEl = $("eeum-top-merchants");
    const merchants = d.top_merchants || [];
    if (merchants.length === 0) {
      mEl.innerHTML = `<div class="empty-state">해당 기간의 인천e음 가맹점 내역이 없어요.</div>`;
    } else {
      mEl.innerHTML = merchants
        .slice(0, 5)
        .map(
          (m, i) => `
            <div class="merchant-row" data-eeum-merchant="${escapeHtml(m.merchant)}">
              <div class="merchant-left">
                <span class="rank-badge ${i === 0 ? "top1" : ""} tabular">${i + 1}</span>
                <span class="merchant-name">${escapeHtml(m.merchant)}</span>
              </div>
              <div class="merchant-right">
                <div class="merchant-amt tabular">${C.formatKRW(m.total)}</div>
                <div class="merchant-cnt tabular">${Number(m.count || 0)}회 결제</div>
              </div>
            </div>
          `
        )
        .join("");
      mEl.querySelectorAll(".merchant-row").forEach((row) => {
        row.addEventListener("click", () => jumpToEeumTransactions({ q: row.dataset.eeumMerchant }));
      });
    }

    // 5. Recent 5 인천e음 Transactions
    renderEeumRecentList(ed.recentTx || []);
  }

  function renderEeumRecentList(items) {
    const el = $("eeum-recent-list");
    if (!el) return;
    if (!items || items.length === 0) {
      el.innerHTML = `<div class="empty-state">아직 등록된 인천e음 내역이 없어요.<br/><strong>등록 → 인천e음 등록</strong>에서 사진이나 텍스트로 간편하게 올려보세요!</div>`;
      return;
    }
    el.innerHTML = items.map((tx) => renderTransactionRowHTML(tx, true)).join("");
    el.querySelectorAll(".tx-item").forEach((row) => {
      row.addEventListener("click", () => {
        const tx = items.find((t) => String(t.id) === row.dataset.txId);
        if (tx) openTxModal(tx);
      });
    });
  }

  function updateEeumManualNetPreview() {
    const total = Math.max(0, Math.round(Number($("eeum-manual-total").value) || 0));
    const cashback = Math.max(0, Math.round(Number($("eeum-manual-cashback").value) || 0));
    const net = Math.max(0, total - cashback);
    const el = $("eeum-manual-net-preview");
    if (!el) return;
    if (cashback > 0 && total > 0) {
      el.textContent = `실제 충전금 결제액 (30% 공제): ${C.formatKRW(net)} (캐시백 ${C.formatKRW(cashback)} 차감)`;
    } else {
      el.textContent = `실제 충전금 결제액 (30% 공제): ${C.formatKRW(net)}`;
    }
  }

  function renderEeumUploads() {
    const wrap = $("eeum-uploads-wrap");
    const countEl = $("eeum-uploads-count");
    const listEl = $("eeum-thumbs");
    if (!wrap || !listEl) return;

    const uploads = state.eeum.uploads;
    if (!uploads || uploads.length === 0) {
      wrap.classList.add("hidden");
      listEl.innerHTML = "";
      return;
    }

    wrap.classList.remove("hidden");
    countEl.textContent = `업로드한 사진 ${uploads.length}장`;

    listEl.innerHTML = uploads
      .map((u) => {
        let badgeText = "분석 중...";
        if (u.status === "success") badgeText = `이용 ${u.usageCount} · 캐시 ${u.cashCount}`;
        else if (u.status === "empty") badgeText = "인식 실패 (0건)";
        else if (u.status === "error") badgeText = u.errorMsg ? `오류: ${u.errorMsg}` : "인식 실패 (오류)";

        return `
          <div class="ocr-upload-card ${escapeHtml(u.status)}" data-eeum-upload-id="${escapeHtml(u.id)}">
            <div class="ocr-upload-thumb">
              <img src="${escapeHtml(u.thumbUrl)}" alt="${escapeHtml(u.filename)}" />
            </div>
            <div class="ocr-upload-meta">
              <div class="ocr-upload-name" title="${escapeHtml(u.filename)}">${escapeHtml(u.filename)}</div>
              <span class="ocr-upload-badge ${escapeHtml(u.status)} tabular">${escapeHtml(badgeText)}</span>
            </div>
            <button type="button" class="ocr-upload-del-btn" data-eeum-del-upload="${escapeHtml(u.id)}" aria-label="${escapeHtml(u.filename)} 삭제">삭제 ✕</button>
          </div>
        `;
      })
      .join("");

    listEl.querySelectorAll("[data-eeum-del-upload]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const uid = btn.dataset.eeumDelUpload;
        state.eeum.uploads = state.eeum.uploads.filter((u) => u.id !== uid);
        state.eeum.items = state.eeum.items.filter((it) => it.uploadId !== uid);
        renderEeumUploads();
        renderEeumPreview();
        showToast("인천e음 사진을 삭제했어요.");
      });
    });
  }

  function handleClearEeumUploads() {
    state.eeum.uploads = [];
    state.eeum.items = state.eeum.items.filter((it) => !it.uploadId);
    state.eeum.warning = "";
    renderEeumUploads();
    renderEeumPreview();
    showToast("인천e음 사진 목록을 비웠어요.");
  }

  async function handleEeumOcrFiles(fileList) {
    if (state.eeum.ocrBusy) return;
    const files = Array.from(fileList || []).filter(
      (f) => f && ((f.type && f.type.startsWith("image/")) || typeof f.data_base64 === "string" || /\.(png|jpe?g|webp|heic|heif|gif)$/i.test(f.name || ""))
    ).slice(0, 10);
    if (files.length === 0) {
      showToast("인천e음 이용내역 이미지 파일을 선택해 주세요.", true);
      return;
    }

    state.eeum.ocrBusy = true;
    const prog = $("eeum-ocr-progress");
    const progTxt = $("eeum-ocr-progress-text");
    progTxt.textContent = `인천e음 사진 ${files.length}장 분석 중...`;
    prog.classList.remove("hidden");

    const batchUploads = [];
    try {
      const encoded = [];
      for (const f of files) {
        const enc = await compressImageToBase64(f);
        encoded.push(enc);
        const rec = {
          id: `eu${state.eeum.nextUploadId++}`,
          filename: enc.filename,
          thumbUrl: enc.thumbUrl,
          status: "processing",
          errorMsg: "",
          usageCount: 0,
          cashCount: 0
        };
        batchUploads.push(rec);
        state.eeum.uploads.push(rec);
      }
      renderEeumUploads();

      const res = await apiFetch("/api/sms/ocr", {
        method: "POST",
        timeoutMs: 75000,
        skipWhenOffline: false,
        body: {
          images: encoded.map((img) => ({
            filename: img.filename,
            data_base64: img.data_base64,
            mime_type: img.mime_type
          })),
          auto_save: false,
          source_hint: "incheon_eeum",
          include_eeum_cash: true
        }
      });
      if (res.authRequired) {
        batchUploads.forEach((u) => {
          u.status = "error";
          u.errorMsg = "잠금 해제 필요";
        });
        renderEeumUploads();
        return;
      }
      if (res.networkError) {
        batchUploads.forEach((u) => {
          u.status = "error";
          u.errorMsg = "서버 연결 필요";
        });
        renderEeumUploads();
        showToast("사진 인식(OCR)은 서버 연결 시 사용할 수 있어요.", true);
        return;
      }
      if (!res.ok || !res.data || !res.data.ok) {
        const errMsg = (res.data && res.data.error) || "인천e음 사진 인식에 실패했습니다.";
        state.eeum.warning = (res.data && res.data.warning) || errMsg;
        batchUploads.forEach((u) => {
          u.status = "error";
          u.errorMsg = errMsg;
        });
        renderEeumUploads();
        renderEeumPreview();
        showToast(errMsg, true);
        return;
      }

      const d = res.data;
      state.eeum.engine = d.engine || "OCR";
      state.eeum.warning = d.warning || "";
      const respItems = Array.isArray(d.items) ? d.items : [];

      respItems.forEach((it, idx) => {
        const targetUpload = batchUploads.find((u) => u.filename === it.filename) || batchUploads[0];
        const parsed = it.parsed
          ? Object.assign({}, it.parsed, { card_company: "인천e음", payment_method: "debit" })
          : null;
        const kind = it.eeum_kind || (parsed && parsed.eeum_kind) || "usage";
        const status = it.status || "ready";
        if (targetUpload) {
          if (kind === "cash") targetUpload.cashCount += 1;
          else targetUpload.usageCount += 1;
        }
        state.eeum.items.push({
          eeumId: `eeum_${Date.now()}_${idx}_${Math.random().toString(36).slice(2, 5)}`,
          uploadId: targetUpload ? targetUpload.id : null,
          eeum_kind: kind,
          status,
          selected: kind === "usage" && status === "ready",
          parsed,
          transaction: it.transaction || null
        });
      });

      batchUploads.forEach((u) => {
        u.status = u.usageCount + u.cashCount > 0 ? "success" : "empty";
      });

      const batchUsage = batchUploads.reduce((s, u) => s + u.usageCount, 0);
      const batchCash = batchUploads.reduce((s, u) => s + u.cashCount, 0);
      if (batchUsage === 0 && batchCash > 0) {
        state.eeum.kindFilter = "cash";
      } else {
        state.eeum.kindFilter = "usage";
      }

      if (batchUsage === 0) {
        const combinedRaw = (d.raw_texts || [])
          .map((rt) => String((rt && rt.text) || "").trim())
          .filter(Boolean)
          .join("\n\n");
        if (combinedRaw) {
          $("eeum-text-input").value = combinedRaw;
        }
      }

      renderEeumUploads();
      renderEeumPreview();

      if (batchUsage + batchCash === 0) {
        showToast("인천e음 사진에서 내역을 찾지 못했어요. 아래 텍스트를 확인해 주세요.", true);
      } else {
        showToast(`이용내역 ${batchUsage}건 · 캐시 ${batchCash}건 분석 완료! 확인 후 등록하세요.`);
      }
    } finally {
      state.eeum.ocrBusy = false;
      prog.classList.add("hidden");
    }
  }

  function getFilteredEeumItems() {
    const f = state.eeum.kindFilter || "usage";
    if (f === "all") return state.eeum.items;
    return state.eeum.items.filter((it) => (it.eeum_kind || "usage") === f);
  }

  function updateEeumSaveButton() {
    const btn = $("btn-eeum-save");
    if (!btn) return;
    const count = state.eeum.items.filter((it) => it.status === "ready" && it.selected).length;
    btn.textContent = `선택한 ${count}건 인천e음 등록하기`;
    btn.disabled = count === 0;

    const toggleBtn = $("btn-eeum-toggle-all");
    if (toggleBtn) {
      const visibleReady = getFilteredEeumItems().filter((it) => it.status === "ready");
      const allChecked = visibleReady.length > 0 && visibleReady.every((it) => it.selected);
      toggleBtn.textContent = allChecked ? "현재 탭 전체 해제" : "현재 탭 전체 선택";
      toggleBtn.classList.toggle("hidden", visibleReady.length === 0);
    }
  }

  function renderEeumPreview() {
    const card = $("eeum-preview-card");
    const listEl = $("eeum-preview-list");
    const sumEl = $("eeum-preview-summary");
    const saveWrap = $("eeum-save-wrap");
    const warnEl = $("eeum-ocr-warning");
    if (!card || !listEl) return;

    const allItems = state.eeum.items;
    if (allItems.length === 0 && state.eeum.uploads.length === 0 && !state.eeum.warning) {
      card.classList.add("hidden");
      return;
    }

    card.classList.remove("hidden");
    $("eeum-engine-badge").textContent = getFriendlyOcrEngineName(state.eeum.engine);

    if (warnEl) {
      if (state.eeum.warning) {
        warnEl.textContent = `⚠️ ${state.eeum.warning}`;
        warnEl.classList.remove("hidden");
      } else {
        warnEl.textContent = "";
        warnEl.classList.add("hidden");
      }
    }

    const usageCount = allItems.filter((it) => (it.eeum_kind || "usage") === "usage").length;
    const cashCount = allItems.filter((it) => it.eeum_kind === "cash").length;
    const readyCount = allItems.filter((it) => it.status === "ready").length;
    const createdCount = allItems.filter((it) => it.status === "created").length;
    const dupCount = allItems.filter((it) => it.status === "duplicate").length;

    // Update filter tab counts & active state
    document.querySelectorAll("#eeum-kind-tabs .eeum-kind-btn").forEach((btn) => {
      const k = btn.dataset.eeumKind;
      btn.classList.toggle("active", k === state.eeum.kindFilter);
      if (k === "all") btn.textContent = `전체 (${allItems.length})`;
      else if (k === "usage") btn.textContent = `이용내역 (${usageCount})`;
      else if (k === "cash") btn.textContent = `캐시·충전 (${cashCount})`;
    });

    const hintEl = $("eeum-kind-hint");
    if (hintEl) {
      if (state.eeum.kindFilter === "cash") {
        hintEl.textContent = "충전·캐시백 지급은 지출 중복 방지를 위해 기본 해제돼요";
      } else if (state.eeum.kindFilter === "all") {
        hintEl.textContent = `이용내역 ${usageCount}건(선택) · 캐시·충전 ${cashCount}건(미선택)`;
      } else {
        hintEl.textContent = "실제 결제한 이용내역만 기본 선택되어 있어요";
      }
    }

    if (allItems.length === 0) {
      sumEl.textContent = "인식된 인천e음 내역 0건";
    } else if (createdCount > 0 && readyCount === 0) {
      sumEl.textContent = `인천e음 ${allItems.length}건 처리 완료 (등록 ${createdCount}건 · 중복 ${dupCount}건)`;
    } else {
      sumEl.textContent = `총 ${allItems.length}건 인식 (이용 ${usageCount} · 캐시 ${cashCount})`;
    }

    const visibleItems = getFilteredEeumItems();
    if (visibleItems.length === 0) {
      listEl.innerHTML = `<div class="ocr-empty-note">${
        state.eeum.kindFilter === "cash"
          ? "캐시·충전 항목이 없습니다."
          : state.eeum.kindFilter === "usage"
            ? "인식된 이용내역이 없습니다. 위 텍스트 입력 칸에서 내용을 확인·수정해 보세요."
            : "인식된 인천e음 내역이 없습니다."
      }</div>`;
    } else {
      listEl.innerHTML = visibleItems
        .map((item) => {
          const tx = item.transaction || item.parsed || {};
          const isCancel = tx.tx_type === "cancel" || Number(tx.amount) < 0;
          const isCash = item.eeum_kind === "cash";
          const dtShort = String(tx.tx_datetime || "").replace("T", " ").slice(5, 16);
          const status = item.status || "ready";
          const statusLabel =
            status === "created"
              ? "등록 완료 ✓"
              : status === "duplicate"
                ? "중복 제외"
                : isCash
                  ? "지출 제외 권장"
                  : "신규 대기";

          return `
            <div class="ocr-res-row-wrap" data-eeum-id="${escapeHtml(item.eeumId)}">
              <div class="ocr-res-top">
                <div class="ocr-res-left">
                  ${
                    status === "ready"
                      ? `<input type="checkbox" class="ocr-res-check" data-eeum-check="${escapeHtml(item.eeumId)}" ${item.selected ? "checked" : ""} aria-label="${escapeHtml(tx.merchant || "거래")} 선택" />`
                      : `<span class="card-pill-dot" style="background:${isCash ? "#F59F00" : "#0EA5E9"}"></span>`
                  }
                  <div class="ocr-res-info">
                    <div class="ocr-res-merchant-line">
                      <span class="tx-badge ${isCash ? "kind-cash" : "kind-usage"}">${isCash ? "캐시·충전" : "이용내역"}</span>
                      <span class="ocr-res-merchant">${escapeHtml(tx.merchant || "가맹점")}</span>
                      ${isCancel ? `<span class="tx-badge cancel">취소</span>` : ""}
                    </div>
                    <div class="ocr-res-sub">
                      <span class="tx-badge method-debit">체크 30%</span>
                      ${tx.category ? `<span class="tx-badge cat">${escapeHtml(tx.category)}</span>` : ""}
                      <span class="tabular">${escapeHtml(dtShort)}</span>
                      ${tx.memo ? `<span>· ${escapeHtml(tx.memo)}</span>` : ""}
                    </div>
                  </div>
                </div>
                <div class="ocr-res-right">
                  <div class="ocr-res-amt ${isCancel ? "cancel" : ""} tabular">${isCancel ? C.formatSignedKRW(tx.amount) : C.formatKRW(tx.amount)}</div>
                  <span class="ocr-status-pill ${escapeHtml(status)}">${escapeHtml(statusLabel)}</span>
                </div>
              </div>
              <div class="ocr-res-actions">
                <button type="button" class="ocr-mini-btn danger" data-eeum-remove="${escapeHtml(item.eeumId)}">✕ 제외</button>
              </div>
            </div>
          `;
        })
        .join("");

      listEl.querySelectorAll("[data-eeum-check]").forEach((cb) => {
        cb.addEventListener("change", (e) => {
          const it = state.eeum.items.find((x) => x.eeumId === cb.dataset.eeumCheck);
          if (it) it.selected = Boolean(e.target.checked);
          updateEeumSaveButton();
        });
      });

      listEl.querySelectorAll("[data-eeum-remove]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.eeum.items = state.eeum.items.filter((x) => x.eeumId !== btn.dataset.eeumRemove);
          renderEeumPreview();
        });
      });
    }

    const hasReady = readyCount > 0;
    saveWrap.classList.toggle("hidden", !hasReady);
    if (hasReady) updateEeumSaveButton();
  }

  function handleEeumToggleAllVisible() {
    const visibleReady = getFilteredEeumItems().filter((it) => it.status === "ready");
    if (visibleReady.length === 0) return;
    const allChecked = visibleReady.every((it) => it.selected);
    visibleReady.forEach((it) => {
      it.selected = !allChecked;
    });
    renderEeumPreview();
  }

  async function handleEeumParse() {
    let text = $("eeum-text-input").value.trim();
    if (!text) {
      showToast("인천e음 이용내역 텍스트를 먼저 붙여넣어 주세요.", true);
      return;
    }
    if (!/인천e음|인천이음|이음카드|코나/i.test(text)) {
      text = "인천e음 이용내역\n" + text;
    }

    const btn = $("btn-eeum-parse");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/sms/parse-multi", {
        method: "POST",
        timeoutMs: 25000,
        skipWhenOffline: false,
        body: { text, auto_save: false, source_hint: "incheon_eeum", include_eeum_cash: true }
      });
      if (res.authRequired) return;
      if (res.networkError) {
        showToast("서버에 연결할 수 없어 인천e음 분석에 실패했습니다.", true);
        return;
      }
      if (!res.ok || !res.data || !res.data.ok) {
        showToast((res.data && res.data.error) || "인천e음 텍스트 분석에 실패했습니다.", true);
        return;
      }

      const rawItems = Array.isArray(res.data.items) ? res.data.items : [];
      state.eeum.engine = "텍스트 파서";
      state.eeum.warning = "";
      state.eeum.items = rawItems.map((it, idx) => {
        const parsed = it.parsed
          ? Object.assign({}, it.parsed, { card_company: "인천e음", payment_method: "debit" })
          : null;
        const kind = it.eeum_kind || (parsed && parsed.eeum_kind) || "usage";
        const status = it.status || "ready";
        return {
          eeumId: `eeum_${Date.now()}_${idx}`,
          uploadId: null,
          eeum_kind: kind,
          status,
          selected: kind === "usage" && status === "ready",
          parsed,
          transaction: it.transaction || null
        };
      });
      state.eeum.kindFilter = "usage";
      renderEeumPreview();

      if (state.eeum.items.length === 0) {
        showToast("인식된 인천e음 내역이 없어요.", true);
      } else {
        const uCnt = state.eeum.items.filter((it) => it.eeum_kind !== "cash").length;
        const cCnt = state.eeum.items.filter((it) => it.eeum_kind === "cash").length;
        showToast(`이용내역 ${uCnt}건 · 캐시 ${cCnt}건 분석 완료! 확인 후 등록하세요.`);
      }
    } finally {
      btn.disabled = false;
    }
  }

  async function handleEeumSave() {
    const picked = state.eeum.items.filter((it) => it.status === "ready" && it.selected && it.parsed);
    if (picked.length === 0) return;

    const operations = picked.map((it, idx) => {
      const p = it.parsed;
      return {
        op: "create_tx",
        client_id: `eeum_${Date.now()}_${idx}`,
        payload: {
          card_company: "인천e음",
          card_last4: p.card_last4 || null,
          amount: p.amount,
          raw_amount: p.raw_amount,
          currency: p.currency || "KRW",
          merchant: p.merchant,
          category: p.category,
          tx_type: p.tx_type,
          installment_months: 0,
          tx_datetime: p.tx_datetime,
          memo: p.memo || "인천e음",
          raw_sms: p.raw_sms || "",
          sender: p.sender || "",
          payment_method: "debit",
          tax_special_type: p.tax_special_type || "none",
          dedup_hash: p.dedup_hash || undefined
        }
      };
    });

    const btn = $("btn-eeum-save");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/sync/batch", {
        method: "POST",
        skipWhenOffline: false,
        timeoutMs: 20000,
        body: { operations }
      });
      if (res.authRequired) return;
      if (!res.ok || !res.data || !Array.isArray(res.data.results)) {
        showToast((res.data && res.data.error) || "인천e음 일괄 등록에 실패했습니다.", true);
        return;
      }

      let newlyCreated = 0;
      res.data.results.forEach((r, i) => {
        const target = picked[i];
        if (!target) return;
        if (r.status === "applied") {
          target.status = "created";
          target.selected = false;
          if (r.transaction) target.transaction = r.transaction;
          newlyCreated += 1;
        } else if (r.status === "duplicate") {
          target.status = "duplicate";
          target.selected = false;
          if (r.transaction) target.transaction = r.transaction;
        }
      });

      renderEeumPreview();
      showToast(
        newlyCreated > 0
          ? `인천e음 ${newlyCreated}건을 체크 30% 공제 내역으로 등록했어요!`
          : "선택한 내역이 모두 이미 등록된 중복 건이에요."
      );
      await loadEeumSummary();
      scheduleLiveRefresh();
    } finally {
      updateEeumSaveButton();
    }
  }

  function handleEeumSample() {
    $("eeum-text-input").value = [
      "인천e음 이용내역",
      "2026.12.28",
      "송도정육점",
      "14:22 · 결제완료",
      "-25,000원",
      "캐시백 사용 2,500원",
      "",
      "계좌 자동충전",
      "10:00 · 충전완료",
      "+200,000원",
      "",
      "파리바게뜨 송도점",
      "09:15 · 결제완료",
      "-12,000원",
      "캐시백 적립 1,200원"
    ].join("\n");
    handleEeumParse();
  }

  function handleEeumClear() {
    $("eeum-text-input").value = "";
    state.eeum.items = [];
    $("eeum-preview-card").classList.add("hidden");
  }

  async function handleEeumManualSubmit(evt) {
    evt.preventDefault();
    const merchant = $("eeum-manual-merchant").value.trim();
    const total = Math.max(0, Math.round(Number($("eeum-manual-total").value) || 0));
    const cashback = Math.max(0, Math.round(Number($("eeum-manual-cashback").value) || 0));
    const net = total - cashback;
    if (!merchant || total <= 0) {
      showToast("가맹점명과 총 결제금액을 입력해 주세요.", true);
      return;
    }
    if (net <= 0) {
      showToast("캐시백 사용액이 총 결제금액보다 작아야 해요.", true);
      return;
    }

    const dateVal = $("eeum-manual-date").value || `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
    const timePart = `${pad2(new Date().getHours())}:${pad2(new Date().getMinutes())}:00`;
    const memo =
      cashback > 0
        ? `인천e음 · 캐시백 ${cashback.toLocaleString("ko-KR")}원 차감 (총 ${total.toLocaleString("ko-KR")}원)`
        : "인천e음";

    const payload = {
      merchant,
      amount: net,
      card_company: "인천e음",
      category: $("eeum-manual-category").value || "식비",
      payment_method: "debit",
      tx_type: "approval",
      installment_months: 0,
      tx_datetime: `${dateVal}T${timePart}`,
      memo
    };

    const btn = $("btn-eeum-manual-save");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/transactions", { method: "POST", body: payload });
      if (res.authRequired) return;
      if (res.ok) {
        $("eeum-manual-merchant").value = "";
        $("eeum-manual-total").value = "";
        $("eeum-manual-cashback").value = "0";
        updateEeumManualNetPreview();
        showToast(`인천e음 · ${merchant} ${C.formatKRW(net)} 등록했어요!`);
        await loadEeumSummary();
        scheduleLiveRefresh();
      } else if (res.networkError && Offline) {
        Offline.addTransaction(payload);
        $("eeum-manual-merchant").value = "";
        $("eeum-manual-total").value = "";
        $("eeum-manual-cashback").value = "0";
        updateEeumManualNetPreview();
        showToast("인천e음 오프라인 저장됨 · 연결 시 자동 동기화돼요");
        await loadEeumSummary();
        scheduleLiveRefresh();
      } else {
        showToast((res.data && res.data.error) || "인천e음 등록에 실패했습니다.", true);
      }
    } finally {
      btn.disabled = false;
    }
  }

  function updateBulkSaveButton() {
    const btn = $("btn-bulk-save");
    if (!btn) return;
    const count = state.bulk.items.filter((it) => it.status === "ready" && it.selected).length;
    btn.textContent = `선택한 ${count}건 한 번에 등록하기`;
    btn.disabled = count === 0;
  }

  function renderBulkPreview() {
    const card = $("bulk-preview-card");
    const listEl = $("bulk-preview-list");
    const sumEl = $("bulk-preview-summary");
    const saveWrap = $("bulk-save-wrap");
    if (!card || !listEl) return;

    const items = state.bulk.items;
    card.classList.remove("hidden");

    const total = items.length;
    const readyItems = items.filter((it) => it.status === "ready");
    const dupItems = items.filter((it) => it.status === "duplicate");
    const createdItems = items.filter((it) => it.status === "created");

    if (total === 0) {
      sumEl.textContent = "인식된 카드 내역 0건";
      listEl.innerHTML = `<div class="ocr-empty-note">인식된 카드 승인 내역이 없어요.<br />날짜 · 가맹점 · 금액이 포함되도록 입력해 보세요.</div>`;
      saveWrap.classList.add("hidden");
      return;
    }

    if (createdItems.length > 0 && readyItems.length === 0) {
      sumEl.textContent = `총 ${total}건 처리 완료 (등록 ${createdItems.length}건 · 중복 ${dupItems.length}건)`;
    } else {
      sumEl.textContent = `총 ${total}건 인식됨 (신규 ${readyItems.length}건 · 중복 ${dupItems.length}건)`;
    }

    listEl.innerHTML = items
      .map((item) => {
        const tx = item.transaction || item.parsed || {};
        const brand = getCardBrand(tx.card_company);
        const pm = PAYMENT_METHOD_META[tx.payment_method] || PAYMENT_METHOD_META.credit;
        const isCancel = tx.tx_type === "cancel" || Number(tx.amount) < 0;
        const inst = Number(tx.installment_months || 0);
        const dtShort = String(tx.tx_datetime || "").replace("T", " ").slice(5, 16);
        const status = item.status || "ready";
        const statusLabel =
          status === "created" ? "등록 완료 ✓" : status === "duplicate" ? "중복 제외" : "신규 대기";

        return `
          <div class="ocr-res-row-wrap" data-bulk-id="${escapeHtml(item.bulkId)}">
            <div class="ocr-res-top">
              <div class="ocr-res-left">
                ${
                  status === "ready"
                    ? `<input type="checkbox" class="ocr-res-check" data-bulk-check="${escapeHtml(item.bulkId)}" ${item.selected ? "checked" : ""} aria-label="${escapeHtml(tx.merchant || "거래")} 선택" />`
                    : `<span class="card-pill-dot" style="background:${brand.color}"></span>`
                }
                <div class="ocr-res-info">
                  <div class="ocr-res-merchant-line">
                    <span class="ocr-res-merchant">${escapeHtml(tx.merchant || "가맹점")}</span>
                    ${isCancel ? `<span class="tx-badge cancel">취소</span>` : ""}
                    ${inst > 0 ? `<span class="tx-badge inst">${inst}개월</span>` : ""}
                  </div>
                  <div class="ocr-res-sub">
                    <span>${escapeHtml(tx.card_company || "기타카드")}</span>
                    <span class="tx-badge ${pm.cls}">${escapeHtml(pm.short)}</span>
                    <span class="tabular">${escapeHtml(dtShort)}</span>
                    ${tx.memo ? `<span>· ${escapeHtml(tx.memo)}</span>` : ""}
                  </div>
                </div>
              </div>
              <div class="ocr-res-right">
                <div class="ocr-res-amt ${isCancel ? "cancel" : ""} tabular">${isCancel ? C.formatSignedKRW(tx.amount) : C.formatKRW(tx.amount)}</div>
                <span class="ocr-status-pill ${escapeHtml(status)}">${escapeHtml(statusLabel)}</span>
              </div>
            </div>
            <div class="ocr-res-actions">
              <button type="button" class="ocr-mini-btn danger" data-bulk-remove="${escapeHtml(item.bulkId)}">✕ 제외</button>
            </div>
          </div>
        `;
      })
      .join("");

    listEl.querySelectorAll("[data-bulk-check]").forEach((cb) => {
      cb.addEventListener("change", (e) => {
        const it = state.bulk.items.find((x) => x.bulkId === cb.dataset.bulkCheck);
        if (it) it.selected = Boolean(e.target.checked);
        updateBulkSaveButton();
      });
    });

    listEl.querySelectorAll("[data-bulk-remove]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.bulk.items = state.bulk.items.filter((x) => x.bulkId !== btn.dataset.bulkRemove);
        renderBulkPreview();
      });
    });

    const hasReady = readyItems.length > 0;
    saveWrap.classList.toggle("hidden", !hasReady);
    if (hasReady) updateBulkSaveButton();
  }

  async function handleBulkParse() {
    const text = $("bulk-text-input").value.trim();
    if (!text) {
      showToast("분석할 카드 내역 텍스트를 먼저 붙여넣어 주세요.", true);
      return;
    }

    const btn = $("btn-bulk-parse");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/sms/parse-multi", {
        method: "POST",
        timeoutMs: 25000,
        skipWhenOffline: false,
        body: { text, auto_save: false }
      });
      if (res.authRequired) return;
      if (res.networkError) {
        showToast("서버에 연결할 수 없어 다건 분석에 실패했습니다.", true);
        return;
      }
      if (!res.ok || !res.data || !res.data.ok) {
        showToast((res.data && res.data.error) || "텍스트 분석에 실패했습니다.", true);
        return;
      }

      const rawItems = Array.isArray(res.data.items) ? res.data.items : [];
      state.bulk.items = rawItems.map((it, idx) => ({
        bulkId: `b_${Date.now()}_${idx}`,
        status: it.status || "ready",
        selected: (it.status || "ready") === "ready",
        parsed: it.parsed || null,
        transaction: it.transaction || null
      }));
      renderBulkPreview();

      if (state.bulk.items.length === 0) {
        showToast("인식된 카드 내역이 없어요. 날짜·가맹점·금액을 확인해 주세요.", true);
      } else {
        showToast(`총 ${state.bulk.items.length}건을 분석했어요! 확인 후 등록해 주세요.`);
      }
    } finally {
      btn.disabled = false;
    }
  }

  async function handleBulkSave() {
    const picked = state.bulk.items.filter((it) => it.status === "ready" && it.selected && it.parsed);
    if (picked.length === 0) return;

    const operations = picked.map((it, idx) => {
      const p = it.parsed;
      return {
        op: "create_tx",
        client_id: `bulk_${Date.now()}_${idx}`,
        payload: {
          card_company: p.card_company,
          card_last4: p.card_last4,
          amount: p.amount,
          raw_amount: p.raw_amount,
          currency: p.currency || "KRW",
          merchant: p.merchant,
          category: p.category,
          tx_type: p.tx_type,
          installment_months: p.installment_months || 0,
          accumulated_amount: p.accumulated_amount,
          tx_datetime: p.tx_datetime,
          memo: p.memo || "",
          raw_sms: p.raw_sms || "",
          sender: p.sender || "",
          payment_method: p.payment_method || "credit",
          tax_special_type: p.tax_special_type || "none",
          dedup_hash: p.dedup_hash || undefined
        }
      };
    });

    const btn = $("btn-bulk-save");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/sync/batch", {
        method: "POST",
        skipWhenOffline: false,
        timeoutMs: 20000,
        body: { operations }
      });
      if (res.authRequired) return;
      if (!res.ok || !res.data || !Array.isArray(res.data.results)) {
        showToast((res.data && res.data.error) || "일괄 등록에 실패했습니다.", true);
        return;
      }

      let newlyCreated = 0;
      res.data.results.forEach((r, i) => {
        const target = picked[i];
        if (!target) return;
        if (r.status === "applied") {
          target.status = "created";
          target.selected = false;
          if (r.transaction) target.transaction = r.transaction;
          newlyCreated += 1;
        } else if (r.status === "duplicate") {
          target.status = "duplicate";
          target.selected = false;
          if (r.transaction) target.transaction = r.transaction;
        }
      });

      renderBulkPreview();
      showToast(
        newlyCreated > 0
          ? `🎉 선택한 ${newlyCreated}건을 한 번에 등록했어요! (기존 내역 유지)`
          : "선택한 내역이 모두 이미 등록된 중복 건이에요."
      );
      scheduleLiveRefresh();
    } finally {
      updateBulkSaveButton();
    }
  }

  function handleBulkSample() {
    $("bulk-text-input").value = [
      "[Web발신]",
      "신한카드승인 홍*동(1234) 12/31 09:15",
      "6,500원 일시불",
      "스타벅스 강남역점",
      "",
      "[Web발신]",
      "KB국민체크(8901) 승인 12/31 08:30",
      "58,400원 티머니 후불교통",
      "",
      "2026-12-31, 쿠팡, 45900, 삼성카드",
      "12/31 | 배달의민족 | 28,500원 | 현대카드"
    ].join("\n");
    handleBulkParse();
  }

  function handleBulkClear() {
    $("bulk-text-input").value = "";
    state.bulk.items = [];
    $("bulk-preview-card").classList.add("hidden");
  }

  function handleOcrSendToBulk() {
    const txt = $("ocr-raw-text-editor").value.trim();
    if (!txt) {
      showToast("보낼 인식 텍스트가 없습니다.", true);
      return;
    }
    $("bulk-text-input").value = txt;
    switchSimSubTab("bulk");
    handleBulkParse();
  }

  /* ================= SCREENSHOT OCR MULTI-TRANSACTION UPLOAD ================= */
  function getFriendlyOcrEngineName(engine) {
    const e = String(engine || "").toLowerCase();
    if (e.includes("vision") && e.includes("gemini")) return "Gemini Vision ✨";
    if (e.includes("gemini")) return "Gemini Vision ✨";
    if (e.includes("vision") || e.includes("macos") || e.includes("apple")) return "Apple Vision";
    if (e.includes("tesseract")) return "Tesseract OCR";
    return engine || "OCR";
  }

  function readFileAsDataURL(file) {
    return new Promise((resolve, reject) => {
      if (typeof FileReader === "undefined") {
        reject(new Error("FileReader unavailable"));
        return;
      }
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error("파일을 읽지 못했습니다."));
      reader.readAsDataURL(file);
    });
  }

  async function compressImageToBase64(file) {
    const MAX_WIDTH = 1500;
    const MAX_ORIGINAL_BYTES = 3.5 * 1024 * 1024;
    const filename = (file && file.name) || "screenshot.png";
    const origMime = (file && file.type) || "image/png";

    // Support direct pre-encoded object (e.g., tests or fallback inputs)
    if (file && typeof file.data_base64 === "string") {
      const b64 = file.data_base64;
      const thumbUrl = b64.startsWith("data:") ? b64 : `data:${origMime};base64,${b64}`;
      return { filename, data_base64: b64, mime_type: origMime, thumbUrl };
    }

    const dataUrl = await readFileAsDataURL(file);
    const fileSize = Number(file && file.size) || 0;
    const isStandardWebImage = /^image\/(png|jpeg|jpg|webp)$/i.test(origMime);

    if (typeof Image === "undefined") {
      return { filename, data_base64: dataUrl, mime_type: origMime, thumbUrl: dataUrl };
    }

    // Load image to inspect width ONLY (never crush tall scrolling screenshots!)
    try {
      const img = await new Promise((resolve, reject) => {
        const el = new Image();
        el.onload = () => resolve(el);
        el.onerror = () => reject(new Error("image load error"));
        el.src = dataUrl;
      });

      let w = img.naturalWidth || img.width || 0;
      let h = img.naturalHeight || img.height || 0;
      if (w <= 0 || h <= 0) {
        return { filename, data_base64: dataUrl, mime_type: origMime, thumbUrl: dataUrl };
      }

      // If width <= 1500 and size < 3.5MB (PNG/JPEG/WebP), keep razor-sharp original bytes untouched!
      if (w <= MAX_WIDTH && isStandardWebImage && fileSize < MAX_ORIGINAL_BYTES) {
        return { filename, data_base64: dataUrl, mime_type: origMime, thumbUrl: dataUrl };
      }

      const canvas = document.createElement("canvas");
      const ctx = canvas && typeof canvas.getContext === "function" ? canvas.getContext("2d") : null;
      if (!ctx) {
        return { filename, data_base64: dataUrl, mime_type: origMime, thumbUrl: dataUrl };
      }

      if (w > MAX_WIDTH) {
        const scale = MAX_WIDTH / w;
        w = MAX_WIDTH;
        h = Math.max(1, Math.round(h * scale));
      }
      canvas.width = w;
      canvas.height = h;
      ctx.drawImage(img, 0, 0, w, h);
      const outUrl = canvas.toDataURL("image/jpeg", 0.94);
      return {
        filename,
        data_base64: outUrl,
        mime_type: "image/jpeg",
        thumbUrl: outUrl
      };
    } catch (_) {
      return { filename, data_base64: dataUrl, mime_type: origMime, thumbUrl: dataUrl };
    }
  }

  // Expose helper for diagnostics/testing
  window.compressImageToBase64 = compressImageToBase64;

  function recomputeUploadCounts(upload) {
    const items = Array.isArray(upload.items) ? upload.items : [];
    upload.detectedCount = items.length;
    upload.createdCount = items.filter((it) => it.status === "created").length;
    upload.duplicateCount = items.filter((it) => it.status === "duplicate").length;
    if (upload.status !== "processing" && upload.status !== "error") {
      upload.status = items.length > 0 ? "success" : "empty";
    }
  }

  function getAllOcrItems() {
    const flat = [];
    state.ocr.uploads.forEach((u) => {
      (u.items || []).forEach((it) => flat.push({ upload: u, item: it }));
    });
    return flat;
  }

  function renderOcrUploads() {
    const wrap = $("ocr-uploads-wrap");
    const countEl = $("ocr-uploads-count");
    const listEl = $("ocr-thumbs");
    if (!wrap || !listEl) return;

    const uploads = state.ocr.uploads;
    if (!uploads || uploads.length === 0) {
      wrap.classList.add("hidden");
      listEl.innerHTML = "";
      return;
    }

    wrap.classList.remove("hidden");
    countEl.textContent = `업로드한 스크린샷 ${uploads.length}장`;

    listEl.innerHTML = uploads
      .map((u) => {
        let badgeText = "분석 중...";
        if (u.status === "success") {
          badgeText = `${u.detectedCount}건 인식됨`;
        } else if (u.status === "empty") {
          badgeText = "인식 실패 (0건)";
        } else if (u.status === "error") {
          badgeText = u.errorMsg ? `오류: ${u.errorMsg}` : "인식 실패 (오류)";
        }
        const thumbHtml = u.thumbUrl
          ? `<img src="${escapeHtml(u.thumbUrl)}" alt="${escapeHtml(u.filename)}" />`
          : `<div style="width:100%;height:100%;display:flex;align-items:center;justify-content:center;font-size:18px">📝</div>`;

        return `
          <div class="ocr-upload-card ${escapeHtml(u.status)}" data-ocr-upload-id="${escapeHtml(u.id)}">
            <div class="ocr-upload-thumb">${thumbHtml}</div>
            <div class="ocr-upload-meta">
              <div class="ocr-upload-name" title="${escapeHtml(u.filename)}">${escapeHtml(u.filename)}</div>
              <span class="ocr-upload-badge ${escapeHtml(u.status)} tabular">${escapeHtml(badgeText)}</span>
            </div>
            <button type="button" class="ocr-upload-del-btn" data-ocr-del-upload="${escapeHtml(u.id)}" aria-label="${escapeHtml(u.filename)} 삭제">삭제 ✕</button>
          </div>
        `;
      })
      .join("");

    listEl.querySelectorAll(".ocr-upload-del-btn").forEach((btn) => {
      btn.addEventListener("click", () => handleDeleteOcrUpload(btn.dataset.ocrDelUpload));
    });
  }

  function updateOcrSaveSelectedButton() {
    const btn = $("btn-ocr-save-selected");
    if (!btn) return;
    const count = getAllOcrItems().filter(({ item }) => item.status === "ready" && item.selected).length;
    btn.textContent = `선택한 ${count}건 한 번에 등록하기`;
    btn.disabled = count === 0;
  }

  function syncOcrRawTextEditor(autoOpenWhenEmpty = false) {
    const rawDetails = $("ocr-raw-text-details");
    const editor = $("ocr-raw-text-editor");
    if (!rawDetails || !editor) return;

    const textBlocks = state.ocr.uploads
      .filter((u) => u.rawText && u.rawText.trim())
      .map((u) => {
        const hdr = state.ocr.uploads.length > 1 ? `--- ${u.filename} (${u.detectedCount}건) ---\n` : "";
        return hdr + u.rawText.trim();
      });

    const combined = textBlocks.join("\n\n");
    if (combined) {
      editor.value = combined;
      rawDetails.classList.remove("hidden");
      if (autoOpenWhenEmpty) rawDetails.open = true;
    } else if (state.ocr.uploads.length > 0) {
      editor.value = "";
      rawDetails.classList.remove("hidden");
      if (autoOpenWhenEmpty) rawDetails.open = true;
    } else {
      editor.value = "";
      rawDetails.classList.add("hidden");
    }
  }

  function renderOcrResults(autoOpenRawOnEmpty = false) {
    renderOcrUploads();
    const card = $("ocr-results-card");
    if (!card) return;

    if (state.ocr.uploads.length === 0) {
      card.classList.add("hidden");
      syncOcrRawTextEditor(false);
      return;
    }

    card.classList.remove("hidden");
    $("ocr-engine-badge").textContent = getFriendlyOcrEngineName(state.ocr.engine);

    const flat = getAllOcrItems();
    const detected = flat.length;
    const created = flat.filter(({ item }) => item.status === "created").length;
    const dup = flat.filter(({ item }) => item.status === "duplicate").length;
    const ready = flat.filter(({ item }) => item.status === "ready").length;

    if (detected === 0) {
      $("ocr-results-summary").textContent = "인식된 카드 내역 0건";
    } else if (ready > 0 && created === 0) {
      const dupText = dup > 0 ? ` (중복 ${dup}건)` : "";
      $("ocr-results-summary").textContent = `총 ${detected}건 인식 · 등록할 내역을 선택하세요${dupText}`;
    } else {
      const parts = [`총 ${detected}건 인식`];
      if (created > 0) parts.push(`${created}건 자동 등록 완료`);
      if (ready > 0) parts.push(`${ready}건 대기`);
      const dupText = dup > 0 ? ` (중복 ${dup}건 제외)` : "";
      $("ocr-results-summary").textContent = parts.join(" · ") + dupText;
    }

    const listEl = $("ocr-results-list");
    const warnBannerHtml = state.ocr.warning
      ? `<div class="ocr-ai-hint" style="margin:0 0 8px">⚠️ ${escapeHtml(state.ocr.warning)}</div>`
      : "";
    if (flat.length === 0) {
      listEl.innerHTML =
        warnBannerHtml +
        `
        <div class="ocr-empty-note">
          사진에서 카드 승인 내역을 찾지 못했어요.<br />
          위의 <strong>삭제 ✕</strong> 버튼으로 실패한 스크린샷을 지우거나, 아래 원본 텍스트를 살짝 고쳐 <strong>다건 다시 인식</strong>을 눌러보세요.
        </div>
      `;
    } else {
      listEl.innerHTML =
        warnBannerHtml +
        flat
          .map(({ item }) => {
          const tx = item.transaction || item.parsed || {};
          const brand = getCardBrand(tx.card_company);
          const pm = PAYMENT_METHOD_META[tx.payment_method] || PAYMENT_METHOD_META.credit;
          const isCancel = tx.tx_type === "cancel" || Number(tx.amount) < 0;
          const inst = Number(tx.installment_months || 0);
          const dtShort = String(tx.tx_datetime || "").replace("T", " ").slice(5, 16);
          const status = item.status || "ready";

          const statusLabel =
            status === "created" ? "자동 등록됨 ✓" : status === "duplicate" ? "중복 제외" : "등록 대기";
          const showCheckbox = status === "ready";
          const checkedAttr = item.selected ? "checked" : "";
          const canEdit = Boolean(item.transaction && item.transaction.id);

          return `
            <div class="ocr-res-row-wrap" data-ocr-item-id="${escapeHtml(item.itemId)}">
              <div class="ocr-res-top">
                <div class="ocr-res-left">
                  ${
                    showCheckbox
                      ? `<input type="checkbox" class="ocr-res-check" data-ocr-check="${escapeHtml(item.itemId)}" ${checkedAttr} aria-label="${escapeHtml(tx.merchant || "거래")} 선택" />`
                      : `<span class="card-pill-dot" style="background:${brand.color}"></span>`
                  }
                  <div class="ocr-res-info">
                    <div class="ocr-res-merchant-line">
                      <span class="ocr-res-merchant">${escapeHtml(tx.merchant || "가맹점")}</span>
                      ${isCancel ? `<span class="tx-badge cancel">취소</span>` : ""}
                      ${inst > 0 ? `<span class="tx-badge inst">${inst}개월</span>` : ""}
                    </div>
                    <div class="ocr-res-sub">
                      <span>${escapeHtml(tx.card_company || "기타카드")}</span>
                      <span class="tx-badge ${pm.cls}">${escapeHtml(pm.short)}</span>
                      <span class="tabular">${escapeHtml(dtShort)}</span>
                    </div>
                  </div>
                </div>
                <div class="ocr-res-right">
                  <div class="ocr-res-amt ${isCancel ? "cancel" : ""} tabular">${isCancel ? C.formatSignedKRW(tx.amount) : C.formatKRW(tx.amount)}</div>
                  <span class="ocr-status-pill ${escapeHtml(status)}">${escapeHtml(statusLabel)}</span>
                </div>
              </div>
              <div class="ocr-res-actions">
                ${
                  canEdit
                    ? `<button type="button" class="ocr-mini-btn" data-ocr-edit-item="${escapeHtml(item.itemId)}">수정</button>`
                    : ""
                }
                <button type="button" class="ocr-mini-btn danger" data-ocr-del-item="${escapeHtml(item.itemId)}">삭제</button>
              </div>
            </div>
          `;
        })
        .join("");

      listEl.querySelectorAll(".ocr-res-check").forEach((cb) => {
        cb.addEventListener("change", (e) => {
          const entry = getAllOcrItems().find(({ item }) => item.itemId === cb.dataset.ocrCheck);
          if (entry) entry.item.selected = Boolean(e.target.checked);
          updateOcrSaveSelectedButton();
        });
      });

      listEl.querySelectorAll("[data-ocr-edit-item]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const entry = getAllOcrItems().find(({ item }) => item.itemId === btn.dataset.ocrEditItem);
          if (entry && entry.item.transaction && entry.item.transaction.id) {
            openTxModal(entry.item.transaction);
          }
        });
      });

      listEl.querySelectorAll("[data-ocr-del-item]").forEach((btn) => {
        btn.addEventListener("click", () => handleDeleteOcrItem(btn.dataset.ocrDelItem));
      });
    }

    const hasReady = ready > 0;
    $("ocr-preview-actions").classList.toggle("hidden", !hasReady);
    if (hasReady) updateOcrSaveSelectedButton();

    syncOcrRawTextEditor(autoOpenRawOnEmpty && detected === 0);
  }

  async function handleDeleteOcrUpload(uploadId) {
    const upload = state.ocr.uploads.find((u) => u.id === uploadId);
    if (!upload) return;

    const createdItems = (upload.items || []).filter(
      (it) => it.status === "created" && it.transaction && it.transaction.id
    );

    const removeUploadOnly = () => {
      state.ocr.uploads = state.ocr.uploads.filter((u) => u.id !== uploadId);
      renderOcrResults(false);
    };

    if (createdItems.length === 0) {
      removeUploadOnly();
      showToast("스크린샷을 삭제했어요.");
      return;
    }

    openConfirm(
      "스크린샷 및 등록 내역 삭제",
      `"${upload.filename}" 스크린샷과 함께 자동 등록된 ${createdItems.length}건의 내역도 삭제할까요?`,
      "함께 삭제하기",
      async () => {
        let deletedCount = 0;
        for (const it of createdItems) {
          const res = await apiFetch(`/api/transactions/${encodeURIComponent(it.transaction.id)}`, {
            method: "DELETE"
          });
          if (res.authRequired) return;
          if (res.ok) deletedCount += 1;
        }
        removeUploadOnly();
        showToast(`스크린샷과 등록 내역 ${deletedCount}건을 삭제했어요.`);
        scheduleLiveRefresh();
      }
    );
  }

  async function handleDeleteOcrItem(itemId) {
    const entry = getAllOcrItems().find(({ item }) => item.itemId === itemId);
    if (!entry) return;
    const { upload, item } = entry;

    if (item.status === "created" && item.transaction && item.transaction.id) {
      const res = await apiFetch(`/api/transactions/${encodeURIComponent(item.transaction.id)}`, {
        method: "DELETE"
      });
      if (res.authRequired) return;
      if (!res.ok) {
        showToast((res.data && res.data.error) || "내역 삭제에 실패했습니다.", true);
        return;
      }
      upload.items = (upload.items || []).filter((it) => it.itemId !== itemId);
      recomputeUploadCounts(upload);
      renderOcrResults(false);
      showToast("내역을 삭제했어요.");
      scheduleLiveRefresh();
    } else {
      upload.items = (upload.items || []).filter((it) => it.itemId !== itemId);
      recomputeUploadCounts(upload);
      renderOcrResults(false);
      showToast("항목을 목록에서 제거했어요.");
    }
  }

  function handleClearAllOcrUploads() {
    state.ocr.uploads = [];
    state.ocr.warning = "";
    renderOcrResults(false);
    showToast("업로드 목록을 비웠어요 (이미 등록된 내역은 유지돼요).");
  }

  async function handleOcrFiles(fileList) {
    if (state.ocr.busy) return;
    const allFiles = Array.from(fileList || []).filter(
      (f) => f && ((f.type && f.type.startsWith("image/")) || typeof f.data_base64 === "string" || /\.(png|jpe?g|webp|heic|heif|gif)$/i.test(f.name || ""))
    );
    if (allFiles.length === 0) {
      showToast("이미지 파일(PNG, JPG, HEIC 등)을 선택해 주세요.", true);
      return;
    }

    let files = allFiles;
    if (files.length > 10) {
      files = files.slice(0, 10);
      showToast("한 번에 최대 10장까지 올릴 수 있어 앞 10장만 처리해요.");
    }

    state.ocr.busy = true;
    const progressEl = $("ocr-progress");
    const progressTxt = $("ocr-progress-text");
    progressTxt.textContent = `사진 ${files.length}장에서 카드 내역 인식 중...`;
    progressEl.classList.remove("hidden");

    const batchUploads = [];
    try {
      const encoded = [];
      for (const f of files) {
        const enc = await compressImageToBase64(f);
        encoded.push(enc);
        const uid = `u${state.ocr.nextUploadId++}`;
        const rec = {
          id: uid,
          filename: enc.filename,
          thumbUrl: enc.thumbUrl,
          status: "processing",
          autoSave: Boolean($("ocr-auto-save").checked),
          engine: state.ocr.engine,
          errorMsg: "",
          detectedCount: 0,
          createdCount: 0,
          duplicateCount: 0,
          rawText: "",
          items: []
        };
        batchUploads.push(rec);
        state.ocr.uploads.push(rec);
      }
      renderOcrUploads();

      const autoSave = Boolean($("ocr-auto-save").checked);
      const res = await apiFetch("/api/sms/ocr", {
        method: "POST",
        timeoutMs: 75000,
        skipWhenOffline: false,
        body: {
          images: encoded.map((img) => ({
            filename: img.filename,
            data_base64: img.data_base64,
            mime_type: img.mime_type
          })),
          auto_save: autoSave
        }
      });

      if (res.authRequired) {
        batchUploads.forEach((u) => {
          u.status = "error";
          u.errorMsg = "잠금 해제 필요";
        });
        renderOcrUploads();
        return;
      }
      if (res.networkError) {
        batchUploads.forEach((u) => {
          u.status = "error";
          u.errorMsg = "서버 연결 필요";
        });
        renderOcrResults(false);
        showToast("사진 인식(OCR)은 서버 연결 시 사용할 수 있어요.", true);
        return;
      }
      if (!res.ok || !res.data || !res.data.ok) {
        const errMsg = (res.data && res.data.error) || "인식 실패";
        state.ocr.warning = (res.data && res.data.warning) || "";
        batchUploads.forEach((u) => {
          u.status = "error";
          u.errorMsg = errMsg;
        });
        renderOcrResults(true);
        showToast(errMsg, true);
        return;
      }

      const data = res.data;
      state.ocr.engine = data.engine || state.ocr.engine;
      state.ocr.warning = data.warning || "";
      const rawTexts = Array.isArray(data.raw_texts) ? data.raw_texts : [];
      const respItems = Array.isArray(data.items) ? data.items : [];

      // Attach raw texts and extracted items to each screenshot card in this batch
      batchUploads.forEach((u, bIdx) => {
        u.engine = state.ocr.engine;
        const rt = rawTexts[bIdx] || rawTexts.find((r) => r.filename === u.filename);
        u.rawText = rt && rt.text ? String(rt.text) : "";
      });

      respItems.forEach((item, idx) => {
        const targetUpload =
          batchUploads.find((u) => u.filename === item.filename) || batchUploads[0];
        if (!targetUpload) return;
        targetUpload.items.push({
          itemId: `${targetUpload.id}_${idx}_${Date.now()}`,
          filename: item.filename || targetUpload.filename,
          status: item.status || (autoSave ? "created" : "ready"),
          selected: (item.status || "ready") === "ready",
          parsed: item.parsed || null,
          transaction: item.transaction || null
        });
      });

      batchUploads.forEach((u) => {
        u.status = u.items.length > 0 ? "success" : "empty";
        recomputeUploadCounts(u);
      });

      const batchDetected = batchUploads.reduce((acc, u) => acc + u.detectedCount, 0);
      const batchCreated = batchUploads.reduce((acc, u) => acc + u.createdCount, 0);

      renderOcrResults(batchDetected === 0);

      if (autoSave && batchCreated > 0) {
        const firstCreated = respItems.find((it) => it.status === "created" && it.transaction);
        if (firstCreated && firstCreated.transaction && firstCreated.transaction.tx_datetime) {
          const dt = String(firstCreated.transaction.tx_datetime);
          const y = Number(dt.slice(0, 4));
          const m = Number(dt.slice(5, 7));
          if (y >= 2000 && m >= 1 && m <= 12) {
            state.year = y;
            state.month = m;
            state.quarter = Math.floor((m - 1) / 3) + 1;
          }
        }
        showToast(`사진에서 ${batchCreated}건의 카드 내역을 자동 등록했어요!`);
        scheduleLiveRefresh();
      } else if (batchDetected === 0) {
        showToast("사진에서 카드 내역을 찾지 못했어요. 아래 원본 텍스트를 수정해 다시 인식해 보세요.", true);
      } else if (autoSave && batchCreated === 0) {
        showToast("인식된 내역이 모두 이미 등록된 중복 건이에요.");
      } else {
        showToast(`총 ${batchDetected}건 인식 완료! 아래에서 선택해 등록하세요.`);
      }
    } catch (_) {
      batchUploads.forEach((u) => {
        u.status = "error";
        u.errorMsg = "처리 오류";
      });
      renderOcrResults(false);
      showToast("사진을 처리하는 중 오류가 발생했습니다.", true);
    } finally {
      state.ocr.busy = false;
      progressEl.classList.add("hidden");
    }
  }

  async function handleOcrReparseText() {
    const editor = $("ocr-raw-text-editor");
    const text = editor ? editor.value.trim() : "";
    if (!text) {
      showToast("다시 인식할 텍스트를 입력해 주세요.", true);
      return;
    }

    const btn = $("btn-ocr-reparse");
    btn.disabled = true;
    try {
      const autoSave = Boolean($("ocr-auto-save").checked);
      const res = await apiFetch("/api/sms/parse-multi", {
        method: "POST",
        timeoutMs: 30000,
        skipWhenOffline: false,
        body: { text, auto_save: autoSave }
      });

      if (res.authRequired) return;
      if (res.networkError) {
        showToast("서버에 연결할 수 없어 텍스트 재인식에 실패했습니다.", true);
        return;
      }
      if (!res.ok || !res.data || !res.data.ok) {
        showToast((res.data && res.data.error) || "텍스트에서 카드 내역을 찾지 못했습니다.", true);
        return;
      }

      const data = res.data;
      const respItems = Array.isArray(data.items) ? data.items : [];
      const uid = `u${state.ocr.nextUploadId++}`;
      const reparseUpload = {
        id: uid,
        filename: "수정 텍스트 재인식",
        thumbUrl: "",
        status: respItems.length > 0 ? "success" : "empty",
        autoSave,
        engine: "텍스트 다건 파서",
        errorMsg: "",
        detectedCount: 0,
        createdCount: 0,
        duplicateCount: 0,
        rawText: text,
        items: respItems.map((it, idx) => ({
          itemId: `${uid}_${idx}_${Date.now()}`,
          filename: "수정 텍스트",
          status: it.status || (autoSave ? "created" : "ready"),
          selected: (it.status || "ready") === "ready",
          parsed: it.parsed || null,
          transaction: it.transaction || null
        }))
      };
      recomputeUploadCounts(reparseUpload);

      // Replace previous failed/empty uploads or append cleanly
      state.ocr.uploads.push(reparseUpload);
      renderOcrResults(false);

      const created = Number(data.created_count || 0);
      const detected = Number(data.detected_count ?? respItems.length);
      if (autoSave && created > 0) {
        showToast(`수정된 텍스트에서 ${created}건을 등록했어요!`);
        scheduleLiveRefresh();
      } else if (detected > 0) {
        showToast(`수정된 텍스트에서 ${detected}건을 인식했어요!`);
      } else {
        showToast("수정된 텍스트에서도 카드 내역을 찾지 못했어요.", true);
      }
    } finally {
      btn.disabled = false;
    }
  }

  async function handleOcrSaveSelected() {
    const pickedEntries = getAllOcrItems().filter(
      ({ item }) => item.status === "ready" && item.selected && item.parsed
    );
    if (pickedEntries.length === 0) return;

    const operations = pickedEntries.map(({ item }, idx) => {
      const p = item.parsed;
      return {
        op: "create_tx",
        client_id: `ocr_${Date.now()}_${idx}`,
        payload: {
          card_company: p.card_company,
          card_last4: p.card_last4,
          amount: p.amount,
          raw_amount: p.raw_amount,
          currency: p.currency || "KRW",
          merchant: p.merchant,
          category: p.category,
          tx_type: p.tx_type,
          installment_months: p.installment_months || 0,
          accumulated_amount: p.accumulated_amount,
          tx_datetime: p.tx_datetime,
          memo: p.memo || "",
          raw_sms: p.raw_sms || "",
          sender: p.sender || "",
          payment_method: p.payment_method || "credit",
          tax_special_type: p.tax_special_type || "none",
          dedup_hash: p.dedup_hash || undefined
        }
      };
    });

    const btn = $("btn-ocr-save-selected");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/sync/batch", {
        method: "POST",
        skipWhenOffline: false,
        timeoutMs: 15000,
        body: { operations }
      });
      if (res.authRequired) return;
      if (!res.ok || !res.data || !Array.isArray(res.data.results)) {
        showToast((res.data && res.data.error) || "선택한 내역 등록에 실패했습니다.", true);
        return;
      }

      let newlyCreated = 0;
      res.data.results.forEach((r, i) => {
        const entry = pickedEntries[i];
        if (!entry) return;
        if (r.status === "applied") {
          entry.item.status = "created";
          entry.item.selected = false;
          if (r.transaction) entry.item.transaction = r.transaction;
          newlyCreated += 1;
        } else if (r.status === "duplicate") {
          entry.item.status = "duplicate";
          entry.item.selected = false;
          if (r.transaction) entry.item.transaction = r.transaction;
        }
        recomputeUploadCounts(entry.upload);
      });

      renderOcrResults(false);
      showToast(newlyCreated > 0 ? `선택한 ${newlyCreated}건을 등록했어요!` : "선택한 내역이 이미 등록되어 있습니다.");
      scheduleLiveRefresh();
    } finally {
      updateOcrSaveSelectedButton();
    }
  }

  /* ================= SMS SIMULATOR TAB ================= */
  function renderSampleSmsChips(samples) {
    const wrap = $("sample-sms-chips");
    if (!wrap) return;
    if (!samples || samples.length === 0) {
      wrap.innerHTML = `<span class="card-subtitle">샘플 문자를 불러오는 중...</span>`;
      return;
    }

    wrap.innerHTML = samples
      .map((s, idx) => {
        const brand = getCardBrand(s.card_company);
        return `
          <button type="button" class="sample-chip ${idx === state.selectedSampleIdx ? "selected" : ""}" data-sample-idx="${idx}">
            <span class="card-pill-dot" style="background:${brand.color}"></span>
            <span>${escapeHtml(s.label)}</span>
          </button>
        `;
      })
      .join("");

    wrap.querySelectorAll(".sample-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.sampleIdx);
        const sample = samples[idx];
        if (!sample) return;
        state.selectedSampleIdx = idx;
        wrap.querySelectorAll(".sample-chip").forEach((b, i) => b.classList.toggle("selected", i === idx));
        $("sms-text").value = sample.text || "";
        $("sms-sender").value = sample.sender || "";
        runSmsPreview();
      });
    });
  }

  function scheduleSmsPreview() {
    clearTimeout(state.previewTimer);
    state.previewTimer = setTimeout(runSmsPreview, 240);
  }

  async function runSmsPreview() {
    const box = $("sms-preview-box");
    const text = $("sms-text").value.trim();
    const sender = $("sms-sender").value.trim();

    if (!text) {
      box.className = "sms-preview-box empty";
      box.innerHTML = `<div class="preview-placeholder">샘플 문자를 고르거나 직접 입력하면 실시간으로 파싱 결과를 미리 보여드려요.</div>`;
      state.lastParsedPreview = null;
      return;
    }

    const res = await apiFetch("/api/sms/preview", {
      method: "POST",
      body: { text, sender }
    });

    let parsed = res.data && res.data.parsed;
    let ok = res.ok;
    if (res.networkError && Offline) {
      parsed = Offline.parseCardSmsLocal(text, sender);
      ok = Boolean(parsed && parsed.parsed);
    }
    state.lastParsedPreview = parsed;

    if (!ok || !parsed || !parsed.parsed) {
      box.className = "sms-preview-box err";
      const reason = (parsed && parsed.error) || (res.data && res.data.error) || "카드 승인 문자로 인식되지 않았습니다.";
      box.innerHTML = `
        <div class="preview-head">
          <span class="preview-status">인식 불가</span>
        </div>
        <div class="preview-placeholder" style="text-align:left;padding:0">${escapeHtml(reason)}</div>
      `;
      return;
    }

    const isCancel = parsed.tx_type === "cancel";
    const cardLabel = parsed.card_last4 ? `${parsed.card_company} (${parsed.card_last4})` : parsed.card_company;
    const instLabel = Number(parsed.installment_months || 0) > 0 ? `${parsed.installment_months}개월 할부` : "일시불";
    const dtStr = String(parsed.tx_datetime || "").replace("T", " ").slice(0, 16);
    const confPct = Math.round(Number(parsed.confidence || 0) * 100);
    const curNote = parsed.currency && parsed.currency !== "KRW" ? ` (${parsed.currency} 환산)` : "";
    const pmInfo = PAYMENT_METHOD_META[parsed.payment_method] || PAYMENT_METHOD_META.credit;
    const spLabel =
      parsed.tax_special_type && parsed.tax_special_type !== "none"
        ? ` · ${TAX_SPECIAL_LABELS[parsed.tax_special_type] || parsed.tax_special_type}`
        : "";
    const accCell = parsed.accumulated_amount
      ? `<div class="preview-cell"><div class="preview-cell-label">문자 내 누적액</div><div class="preview-cell-val tabular">${C.formatKRW(parsed.accumulated_amount)}</div></div>`
      : "";

    box.className = "sms-preview-box ok";
    box.innerHTML = `
      <div class="preview-head">
        <span class="preview-status">✓ ${isCancel ? "승인 취소 인식됨" : "카드 승인 인식됨"}</span>
        <span class="tx-badge cat tabular">신뢰도 ${confPct}%</span>
      </div>
      <div class="preview-grid">
        <div class="preview-cell">
          <div class="preview-cell-label">카드사</div>
          <div class="preview-cell-val">${escapeHtml(cardLabel)}</div>
        </div>
        <div class="preview-cell">
          <div class="preview-cell-label">결제 금액${escapeHtml(curNote)}</div>
          <div class="preview-cell-val tabular" style="color:${isCancel ? "var(--down-color)" : "var(--text-primary)"}">${isCancel ? C.formatSignedKRW(parsed.amount) : C.formatKRW(parsed.amount)}</div>
        </div>
        <div class="preview-cell">
          <div class="preview-cell-label">가맹점</div>
          <div class="preview-cell-val">${escapeHtml(parsed.merchant)}</div>
        </div>
        <div class="preview-cell">
          <div class="preview-cell-label">자동 카테고리</div>
          <div class="preview-cell-val">${escapeHtml(parsed.category)}</div>
        </div>
        <div class="preview-cell">
          <div class="preview-cell-label">결제수단 (연말정산)</div>
          <div class="preview-cell-val">${escapeHtml(pmInfo.full + spLabel)}</div>
        </div>
        <div class="preview-cell">
          <div class="preview-cell-label">결제 일시 · 할부</div>
          <div class="preview-cell-val tabular">${escapeHtml(dtStr)} · ${escapeHtml(instLabel)}</div>
        </div>
        ${accCell}
      </div>
    `;
  }

  async function handleSendSms() {
    const text = $("sms-text").value.trim();
    const sender = $("sms-sender").value.trim();
    if (!text) {
      showToast("먼저 카드 승인 문자를 입력하거나 샘플을 선택해 주세요.", true);
      return;
    }

    const btn = $("btn-send-sms");
    btn.disabled = true;
    try {
      const headers = {};
      if (state.meta && state.meta.require_token && state.meta.webhook_token) {
        headers["X-API-Key"] = state.meta.webhook_token;
      }
      const res = await apiFetch("/api/sms", {
        method: "POST",
        headers,
        body: { text, sender }
      });

      let ok = res.ok;
      let status = res.status;
      let data = res.data;
      let offlineSaved = false;
      if (res.networkError && Offline) {
        data = Offline.submitSms(text, sender);
        ok = Boolean(data && data.ok);
        offlineSaved = ok;
      }

      if (ok && data && data.ok) {
        if (data.duplicate) {
          showToast("이미 동일한 승인 내역이 기록되어 있습니다.");
        } else if (data.transaction) {
          const tx = data.transaction;
          showToast(
            offlineSaved
              ? `${tx.card_company} · ${tx.merchant} ${C.formatKRW(tx.amount)} (오프라인 저장됨)`
              : `${tx.card_company} · ${tx.merchant} ${C.formatKRW(tx.amount)} 방금 반영됨`
          );
          // Jump dashboard period to the new transaction's date if different
          const dt = String(tx.tx_datetime || "");
          const y = Number(dt.slice(0, 4));
          const m = Number(dt.slice(5, 7));
          if (y >= 2000 && m >= 1 && m <= 12) {
            state.year = y;
            state.month = m;
            state.quarter = Math.floor((m - 1) / 3) + 1;
          }
          scheduleLiveRefresh();
        }
      } else {
        const errMsg =
          (data && data.error) ||
          (status === 401 ? "보안 토큰(X-API-Key) 인증에 실패했습니다." : "카드 승인 문자 파싱에 실패했습니다.");
        showToast(errMsg, true);
      }
    } finally {
      btn.disabled = false;
    }
  }

  /* ================= YEAR-END TAX DEDUCTION (KID-FRIENDLY + SIMULATOR) ================= */
  function formatManWon(val) {
    const n = Math.round(Number(val) || 0);
    if (n === 0) return "0원";
    if (n >= 100000000) {
      const eok = Math.floor(n / 100000000);
      const remMan = Math.round((n % 100000000) / 10000);
      return remMan > 0 ? `${eok}억 ${remMan.toLocaleString("ko-KR")}만원` : `${eok}억원`;
    }
    if (n >= 10000) {
      return `${Math.round(n / 10000).toLocaleString("ko-KR")}만원`;
    }
    return C.formatKRW(n);
  }

  function getActiveTaxYear() {
    return state.tax.viewMode === "simulate" ? state.tax.simYear : state.tax.year;
  }

  function updateTaxInputHelpers() {
    $("tax-salary-pretty").textContent = formatManWon(state.tax.salary);
    $("tax-cash-pretty").textContent = C.formatKRW(state.tax.cashReceiptExtra);
    document.querySelectorAll("#tax-children-group .child-seg-btn").forEach((btn) => {
      const v = Number(btn.dataset.children);
      const cur = state.tax.children >= 2 ? 2 : state.tax.children;
      btn.classList.toggle("active", v === cur);
    });
  }

  function renderTaxYearSelect() {
    const sel = $("tax-year-select");
    if (!sel) return;
    const years = state.tax.availableYears;
    const activeYear = getActiveTaxYear();
    sel.innerHTML = years
      .map((y) => `<option value="${y}" ${y === activeYear ? "selected" : ""}>${y}년</option>`)
      .join("");
    sel.value = String(activeYear);
  }

  function updatePolicyBarDisplay(year, pol) {
    const ver = pol && pol.version ? `v${String(pol.version).replace(/^v/i, "")}` : "";
    $("tax-policy-badge").textContent = `${year} 정책 ${ver}`.trim();
    $("tax-policy-source").textContent = (pol && pol.source_name) || "법령 기준 적용 중";
  }

  async function loadTaxSettingsIfNeeded() {
    if (state.tax.settingsLoaded) return;
    const [setRes, polRes] = await Promise.all([
      apiFetch("/api/settings"),
      apiFetch("/api/tax/policies")
    ]);
    if (setRes.authRequired || polRes.authRequired) return;
    const setData = (setRes.ok && setRes.data) || (setRes.networkError && Offline && Offline.getSettings()) || null;
    const polData = (polRes.ok && polRes.data) || (polRes.networkError && Offline && Offline.getPoliciesResponse()) || null;

    if (setRes.ok && setRes.data && Offline) Offline.saveSnapshot({ settings: setRes.data });
    if (polRes.ok && polRes.data && polRes.data.policies && Offline) {
      Offline.saveSnapshot({ tax_policies: polRes.data.policies });
    }

    if (setData) {
      if (setData.annual_salary !== undefined) state.tax.salary = Number(setData.annual_salary) || 60000000;
      if (setData.children_count !== undefined) state.tax.children = Number(setData.children_count) || 0;
      if (setData.cash_receipt_extra !== undefined) state.tax.cashReceiptExtra = Number(setData.cash_receipt_extra) || 0;
      if (setData.policy_feed_url !== undefined) state.tax.policyFeedUrl = String(setData.policy_feed_url || "");
      $("tax-input-salary").value = state.tax.salary;
      $("tax-input-cash").value = state.tax.cashReceiptExtra;
      $("pol-feed-url").value = state.tax.policyFeedUrl;

      // Seed simulator defaults from user's saved salary/children
      state.tax.sim.salary = Math.min(150000000, Math.max(20000000, state.tax.salary));
      state.tax.sim.children = state.tax.children;
      updateTaxInputHelpers();
      syncSimSliderInputsAndLabels();
    }
    if (polData) {
      if (Array.isArray(polData.available_years) && polData.available_years.length) {
        state.tax.availableYears = polData.available_years.map(Number).sort((a, b) => a - b);
        renderTaxYearSelect();
      }
      if (polData.policy_feed_url !== undefined && !state.tax.policyFeedUrl) {
        state.tax.policyFeedUrl = String(polData.policy_feed_url || "");
        $("pol-feed-url").value = state.tax.policyFeedUrl;
      }
    }
    state.tax.settingsLoaded = true;
  }

  function switchTaxMode(nextMode) {
    state.tax.viewMode = nextMode === "simulate" ? "simulate" : "actual";
    const isSim = state.tax.viewMode === "simulate";

    $("tax-mode-indicator").style.transform = `translateX(${isSim ? 100 : 0}%)`;
    document.querySelectorAll(".tax-mode-btn").forEach((btn) => {
      const active = btn.dataset.taxMode === state.tax.viewMode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    $("tax-pane-actual").classList.toggle("active", !isSim);
    $("tax-pane-simulate").classList.toggle("active", isSim);
    renderTaxYearSelect();
    refreshActiveTaxView();
  }

  async function refreshActiveTaxView() {
    if (state.tax.viewMode === "simulate") {
      await runTaxSimulation();
    } else {
      await loadTaxSummary();
    }
  }

  async function loadTaxSummary() {
    await loadTaxSettingsIfNeeded();
    const qs = new URLSearchParams({
      year: String(state.tax.year),
      salary: String(state.tax.salary),
      children: String(state.tax.children),
      cash_receipt: String(state.tax.cashReceiptExtra)
    });
    const res = await apiFetch(`/api/tax/summary?${qs.toString()}`);
    if (res.authRequired) return;
    let data = res.ok ? res.data : null;
    if (!data && res.networkError && Offline) {
      data = Offline.computeTaxSummary(state.tax.year, state.tax.salary, state.tax.children, state.tax.cashReceiptExtra);
    }
    if (!data) return;
    state.tax.summary = data;
    renderTaxSummary();

    if (!$("tax-policy-modal").classList.contains("hidden") && data.policy && state.tax.viewMode === "actual") {
      populatePolicyForm(data.policy);
    }
  }

  function scheduleTaxInputsSaveAndRefresh() {
    updateTaxInputHelpers();
    clearTimeout(state.tax.debounceTimer);
    state.tax.debounceTimer = setTimeout(async () => {
      const patch = {
        annual_salary: state.tax.salary,
        children_count: state.tax.children,
        cash_receipt_extra: state.tax.cashReceiptExtra
      };
      const res = await apiFetch("/api/settings", { method: "PATCH", body: patch });
      if (res.networkError && Offline) {
        Offline.updateSettings(patch);
        updateConnectionStatusUI();
      } else if (res.ok && Offline) {
        Offline.saveSnapshot({ settings: patch });
      }
      await loadTaxSummary();
    }, 260);
  }

  function renderTaxSummary() {
    const s = state.tax.summary;
    if (!s) return;

    const pol = s.policy || {};
    const rates = pol.rates || {};
    const sp = s.spending || {};
    const th = s.threshold || {};
    const ded = s.deduction || {};
    const tr = s.tax_rate || {};
    const rf = s.refund || {};
    const st = s.strategy || {};
    const gr = s.golden_ratio || {};
    const kid = s.kid_summary || {};

    if (state.tax.viewMode === "actual") {
      renderTaxYearSelect();
      updatePolicyBarDisplay(s.year, pol);
    }

    // Hero Refund Card (Kid-Friendly Copy)
    $("tax-hero-subtitle").textContent = `🎁 ${s.year}년 지금까지 모은 돌려받을 돈`;
    const effRate = Number(tr.effective_rate || 0);
    const effRatePct = (effRate * 100).toFixed(1);
    $("tax-rate-pill").textContent = `세율 ${effRatePct}%`;
    $("tax-refund-amount").textContent = C.formatKRW(rf.estimated_refund);
    $("tax-max-basic-refund").textContent = C.formatKRW(rf.max_basic_refund);
    $("tax-max-total-refund").textContent = C.formatKRW(rf.max_total_refund);

    // Stage 1 Gauge: 25% Threshold
    const minRatioPct = Math.round(Number(pol.min_spend_ratio || 0.25) * 100);
    $("tax-threshold-title").textContent = `🏁 1단계: 혜택 시작선 (연봉의 ${minRatioPct}%)`;
    const thPct = Number(th.achieved_pct || 0);
    const thBadge = $("tax-threshold-badge");
    thBadge.textContent = th.is_reached ? "통과 완료! 🎉" : `${thPct.toFixed(0)}%`;
    thBadge.classList.toggle("reached", Boolean(th.is_reached));
    $("tax-threshold-bar").style.width = `${Math.min(100, Math.max(0, thPct)).toFixed(1)}%`;
    $("tax-threshold-detail").textContent = `${formatManWon(th.current_spent)} / ${formatManWon(th.amount)}`;
    $("tax-threshold-remain").textContent = th.is_reached
      ? "이제 쓰는 돈부터 돌려받아요!"
      : `${formatManWon(th.remaining)} 더 쓰면 시작!`;

    // Stage 2 Gauge: Refund Fill
    const basicPct = Number(ded.basic_pct || 0);
    $("tax-basic-pct").textContent = `${basicPct.toFixed(0)}% 채웠어요!`;
    $("tax-basic-bar").style.width = `${Math.min(100, Math.max(0, basicPct)).toFixed(1)}%`;
    $("tax-refund-fill-detail").textContent = `${C.formatKRW(rf.basic_only_refund)} / ${C.formatKRW(rf.max_basic_refund)}`;
    const remPot = Number(rf.remaining_basic_refund_potential || 0);
    $("tax-remain-potential").textContent =
      remPot > 0 ? `+${C.formatKRW(remPot)} 더 채울 수 있어요` : "기본 최대치 달성! 🎉";

    // Friendly 1-Line Coach Banner
    const phase = st.phase || "before_threshold";
    const phaseLabels = {
      before_threshold: "1단계 · 시작선 채우기",
      use_debit: "2단계 · 체크카드 추천",
      basic_maxed: "3단계 · 최대치 달성!"
    };
    const coachBox = $("tax-coach-box");
    coachBox.className = `coach-box kid-tip-box phase-${phase}`;
    $("tax-coach-phase").textContent = phaseLabels[phase] || "꿀팁";

    if (phase === "before_threshold") {
      $("tax-coach-headline").textContent = `혜택 시작선까지 ${formatManWon(th.remaining)} 남았어요!`;
      $("tax-coach-detail").textContent =
        "지금은 돌려받는 돈이 0원 구간이라, 할인·적립 혜택이 좋은 신용카드를 편하게 쓰셔도 좋아요.";
    } else if (phase === "use_debit") {
      $("tax-coach-headline").textContent =
        "지금은 체크카드를 쓰면 최대 환급액까지 2배 빨리 채워요!";
      $("tax-coach-detail").textContent =
        kid.step2_tip ||
        `체크카드로 약 ${formatManWon(st.needed_debit_for_basic_max)} 쓰면 기본 최대 환급액을 다 채울 수 있어요.`;
    } else {
      $("tax-coach-headline").textContent = "기본 돌려받는 돈을 100% 다 채웠어요! 🎉";
      $("tax-coach-detail").textContent =
        "이제는 대중교통·전통시장 추가 혜택을 챙기거나, 할인 혜택이 큰 신용카드를 쓰는 게 가장 이득이에요.";
    }

    const targetsEl = $("tax-coach-targets");
    if (phase === "basic_maxed") {
      targetsEl.innerHTML = `
        <div class="coach-target-cell">
          <div class="coach-target-label">기본 환급 달성</div>
          <div class="coach-target-val tabular">${C.formatKRW(rf.max_basic_refund)} 완료</div>
        </div>
        <div class="coach-target-cell">
          <div class="coach-target-label">추가 혜택 환급</div>
          <div class="coach-target-val tabular">${C.formatKRW(rf.extra_refund)}</div>
        </div>
      `;
    } else {
      targetsEl.innerHTML = `
        <div class="coach-target-cell">
          <div class="coach-target-label">🟢 체크카드로 채우면</div>
          <div class="coach-target-val tabular">${formatManWon(st.needed_debit_for_basic_max)}</div>
        </div>
        <div class="coach-target-cell">
          <div class="coach-target-label">💳 신용카드로 채우면</div>
          <div class="coach-target-val tabular">${formatManWon(st.needed_credit_for_basic_max)}</div>
        </div>
      `;
    }

    // 3 Big Friendly Mini-Cards (Dynamic from active policy rates!)
    const rCredit = Number(rates.credit || 0.15);
    const rDebit = Number(rates.debit || 0.30);
    const rTransit = Number(rates.transit || 0.40);
    const rMarket = Number(rates.market || 0.40);
    const bonusRate = Math.max(rTransit, rMarket);

    const credit1m = Math.round(1000000 * rCredit * effRate);
    const debit1m = Math.round(1000000 * rDebit * effRate);
    const bonus1m = Math.round(1000000 * bonusRate * effRate);

    $("kid-rate-credit-pct").textContent = `${Math.round(rCredit * 100)}%`;
    $("kid-rate-credit-1m").textContent = `100만원 → 약 ${C.formatKRW(credit1m)}`;
    $("kid-rate-debit-pct").textContent = `${Math.round(rDebit * 100)}%`;
    $("kid-rate-debit-1m").textContent = `100만원 → 약 ${C.formatKRW(debit1m)}`;
    $("kid-rate-transit-pct").textContent = `${Math.round(bonusRate * 100)}%`;
    $("kid-rate-transit-1m").textContent = `100만원 → 약 ${C.formatKRW(bonus1m)}`;

    // Stacked Credit vs Debit/Cash Ratio Bar
    const creditPct = Number(sp.credit_ratio_pct || 0);
    const debitPct = Number(sp.debit_and_cash_ratio_pct || 0);
    const hasSpend = Number(sp.total || 0) > 0;
    $("tax-ratio-credit-seg").style.width = hasSpend ? `${Math.max(0, Math.min(100, creditPct)).toFixed(1)}%` : "50%";
    $("tax-ratio-debit-seg").style.width = hasSpend ? `${Math.max(0, Math.min(100, debitPct)).toFixed(1)}%` : "50%";
    $("tax-credit-ratio-pct").textContent = `${creditPct.toFixed(0)}%`;
    $("tax-debit-ratio-pct").textContent = `${debitPct.toFixed(0)}%`;
    $("tax-credit-amount").textContent = C.formatKRW(sp.credit);
    $("tax-debit-amount").textContent = C.formatKRW(sp.debit_and_cash);

    const specialParts = [];
    if (Number(sp.transit || 0) > 0) specialParts.push(`<span class="special-pill tabular">🚌 대중교통 ${C.formatKRW(sp.transit)}</span>`);
    if (Number(sp.market || 0) > 0) specialParts.push(`<span class="special-pill tabular">🧺 전통시장 ${C.formatKRW(sp.market)}</span>`);
    if (Number(sp.culture || 0) > 0) specialParts.push(`<span class="special-pill tabular">🎬 문화·체육 ${C.formatKRW(sp.culture)}</span>`);
    const spRow = $("tax-special-spend-row");
    if (specialParts.length > 0) {
      spRow.innerHTML = specialParts.join("");
      spRow.classList.remove("hidden");
    } else {
      spRow.classList.add("hidden");
    }

    const goldenNote = $("tax-actual-golden-note");
    const extraGain = Number(gr.extra_gain_vs_current || 0);
    if (extraGain > 0) {
      goldenNote.textContent = `✨ 같은 금액을 황금비율(신용 ${formatManWon(gr.credit_annual)} + 체크 ${formatManWon(gr.debit_annual)})로 썼다면 +${C.formatKRW(extraGain)} 더 돌려받았을 거예요!`;
      goldenNote.classList.remove("hidden");
    } else {
      goldenNote.classList.add("hidden");
    }

    // Collapsible Details Accordion (Jargon / Detailed Math / Salary Table)
    const bracketStr = tr.bracket_label ? `${tr.bracket_label} · ` : "";
    $("tax-bracket-note").textContent = `${bracketStr}지방소득세 포함 실효 한계세율 ${effRatePct}% 기준`;

    const pctInt = (r) => `${Math.round(Number(r || 0) * 100)}%`;
    const cultureCap = Number(pol.culture_salary_cap || 70000000);
    const cultureExcluded = Number(state.tax.salary) > cultureCap;
    $("tax-rate-chips").innerHTML = `
      <span class="rate-chip tabular">신용카드 <strong>${pctInt(rates.credit)}</strong></span>
      <span class="rate-chip tabular">체크·현금 <strong>${pctInt(rates.debit)}</strong></span>
      <span class="rate-chip tabular ${cultureExcluded ? "muted" : ""}">문화·체육 <strong>${pctInt(rates.culture)}</strong></span>
      <span class="rate-chip tabular">전통시장 <strong>${pctInt(rates.market)}</strong></span>
      <span class="rate-chip tabular">대중교통 <strong>${pctInt(rates.transit)}</strong></span>
    `;

    $("tax-basic-detail").textContent = `${C.formatKRW(ded.basic_applied)} / ${C.formatKRW(ded.basic_limit)}`;
    $("tax-extra-detail").textContent = `${C.formatKRW(ded.extra_applied)} / ${C.formatKRW(ded.extra_limit)}`;
    $("tax-applied-deduction-sub").textContent = C.formatKRW(ded.total_applied);

    const rows = s.salary_table || [];
    const tbody = $("tax-salary-tbody");
    tbody.innerHTML = rows
      .map((row) => {
        const effPct = (Number(row.effective_rate || 0) * 100).toFixed(1);
        const basicM = C.formatCompactKRW(row.basic_limit);
        const extraM = C.formatCompactKRW(row.extra_limit);
        return `
          <tr class="${row.is_current ? "current-row" : ""}" data-sim-salary="${row.salary}">
            <td>${escapeHtml(row.label)}${row.is_current ? `<span class="me-tag">나</span>` : ""}</td>
            <td>${C.formatCompactKRW(row.threshold)}</td>
            <td>${basicM}+${extraM}</td>
            <td>${effPct}%</td>
            <td>${C.formatCompactKRW(row.max_total_refund)}원</td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll("tr[data-sim-salary]").forEach((trEl) => {
      trEl.addEventListener("click", () => {
        const nextSalary = Number(trEl.dataset.simSalary);
        if (nextSalary > 0) {
          state.tax.salary = nextSalary;
          $("tax-input-salary").value = nextSalary;
          scheduleTaxInputsSaveAndRefresh();
          showToast(`1년 연봉 ${formatManWon(nextSalary)} 기준으로 계산했어요.`);
        }
      });
    });
  }

  /* ================= NEXT-YEAR SIMULATOR (내년 미리 계산) ================= */
  function syncSimSliderInputsAndLabels() {
    const sim = state.tax.sim;
    $("sim-slider-salary").value = Math.min(150000000, Math.max(20000000, sim.salary));
    $("sim-val-salary").textContent = formatManWon(sim.salary);

    document.querySelectorAll("#sim-children-group .child-seg-btn").forEach((btn) => {
      const v = Number(btn.dataset.simChildren);
      const cur = sim.children >= 2 ? 2 : sim.children;
      btn.classList.toggle("active", v === cur);
    });

    const updateMonthly = (sliderId, mId, yId, monthlyVal, maxVal) => {
      const m = Math.max(0, Math.round(Number(monthlyVal) || 0));
      const el = $(sliderId);
      if (el) el.value = Math.min(maxVal, m);
      $(mId).textContent = `월 ${formatManWon(m)}`;
      $(yId).textContent = `(1년 총 ${formatManWon(m * 12)})`;
    };

    updateMonthly("sim-slider-credit", "sim-val-credit-m", "sim-val-credit-y", sim.creditMonthly, 4000000);
    updateMonthly("sim-slider-debit", "sim-val-debit-m", "sim-val-debit-y", sim.debitMonthly, 4000000);
    updateMonthly("sim-slider-transit", "sim-val-transit-m", "sim-val-transit-y", sim.transitMonthly, 500000);
    updateMonthly("sim-slider-market", "sim-val-market-m", "sim-val-market-y", sim.marketMonthly, 500000);
    updateMonthly("sim-slider-culture", "sim-val-culture-m", "sim-val-culture-y", sim.cultureMonthly, 500000);
  }

  function scheduleTaxSimulation() {
    state.tax.sim.goldenNotice = "";
    syncSimSliderInputsAndLabels();
    clearTimeout(state.tax.sim.debounceTimer);
    state.tax.sim.debounceTimer = setTimeout(runTaxSimulation, 150);
  }

  async function runTaxSimulation() {
    await loadTaxSettingsIfNeeded();
    syncSimSliderInputsAndLabels();

    const sim = state.tax.sim;
    const simYear = state.tax.simYear;
    const payload = {
      year: simYear,
      annual_salary: sim.salary,
      children_count: sim.children,
      credit_annual: Math.round(sim.creditMonthly * 12),
      debit_annual: Math.round(sim.debitMonthly * 12),
      cash_receipt_annual: 0,
      transit_annual: Math.round(sim.transitMonthly * 12),
      culture_annual: Math.round(sim.cultureMonthly * 12),
      market_annual: Math.round(sim.marketMonthly * 12),
      compare_year: simYear - 1
    };

    const res = await apiFetch("/api/tax/simulate", {
      method: "POST",
      body: payload
    });
    if (res.authRequired) return;
    let data = res.ok ? res.data : null;
    if (!data && res.networkError && Offline) {
      data = Offline.simulateTax(payload);
    }
    if (!data) return;
    state.tax.sim.result = data;
    renderTaxSimulation();

    if (!$("tax-policy-modal").classList.contains("hidden") && data.policy && state.tax.viewMode === "simulate") {
      populatePolicyForm(data.policy);
    }
  }

  function renderTaxSimulation() {
    const r = state.tax.sim.result;
    if (!r) return;

    const pol = r.policy || {};
    const sp = r.spending || {};
    const th = r.threshold || {};
    const ded = r.deduction || {};
    const tr = r.tax_rate || {};
    const rf = r.refund || {};
    const gr = r.golden_ratio || {};
    const kid = r.kid_summary || {};
    const cmp = r.comparison || {};

    if (state.tax.viewMode === "simulate") {
      renderTaxYearSelect();
      updatePolicyBarDisplay(r.year, pol);
    }

    const effRatePct = (Number(tr.effective_rate || 0) * 100).toFixed(1);
    const yearPrefix = Number(r.year) > now.getFullYear() ? `내년(${r.year}년)` : `${r.year}년`;
    $("sim-hero-subtitle").textContent = `🔮 ${yearPrefix} 예상 돌려받는 돈`;
    $("sim-rate-pill").textContent = `세율 ${effRatePct}%`;
    $("sim-refund-amount").textContent = C.formatKRW(rf.estimated_refund);

    const basicPct = Number(ded.basic_pct || 0);
    const extraPart = Number(rf.extra_refund || 0) > 0 ? ` · 추가혜택 +${C.formatKRW(rf.extra_refund)}` : "";
    $("sim-refund-sub").textContent = `기본 최대 ${C.formatKRW(rf.max_basic_refund)} 중 ${basicPct.toFixed(0)}% 달성${extraPart}`;

    // Policy Change Banner (e.g. 2027 transit rate sunset vs 2026)
    const polBanner = $("sim-policy-diff-banner");
    const diffNote = cmp.policy_diff_note || (r.simulation && r.simulation.policy_changes_note) || "";
    const diffRefund = Number(cmp.refund_diff_vs_prev_policy || 0);
    if (diffNote) {
      const diffSuffix =
        diffRefund !== 0
          ? ` (${cmp.compare_year || r.year - 1}년 정책 대비 ${C.formatSignedKRW(diffRefund)})`
          : "";
      polBanner.textContent = `📢 ${diffNote}${diffSuffix}`;
      polBanner.classList.remove("hidden");
    } else {
      polBanner.classList.add("hidden");
    }

    // Visual Journey Stacked Bar: [25% Threshold] -> [Credit excess] -> [Debit/Extra excess]
    const totalSpend = Math.max(0, Number(sp.total || 0));
    const threshAmt = Math.max(0, Number(th.amount || 0));
    $("sim-total-spend").textContent = formatManWon(totalSpend);
    $("sim-threshold-tag").textContent = `시작선 ${formatManWon(threshAmt)}`;

    if (totalSpend <= 0) {
      $("sim-j-threshold").style.width = "100%";
      $("sim-j-credit").style.width = "0%";
      $("sim-j-debit").style.width = "0%";
    } else {
      const thUsed = Math.min(totalSpend, threshAmt);
      const crEx = Math.max(0, Number(ded.credit_excess || 0));
      const dbEx = Math.max(0, totalSpend - thUsed - crEx);
      const denom = Math.max(totalSpend, threshAmt, 1);
      const pTh = (thUsed / denom) * 100;
      const pCr = (crEx / denom) * 100;
      const pDb = (dbEx / denom) * 100;
      $("sim-j-threshold").style.width = `${pTh.toFixed(1)}%`;
      $("sim-j-credit").style.width = `${pCr.toFixed(1)}%`;
      $("sim-j-debit").style.width = `${pDb.toFixed(1)}%`;
    }

    // 3-Way Comparison Cards (including extra_refund cleanly on same basis)
    const extraRf = Number(rf.extra_refund || 0);
    const allCreditTotal = Number(gr.all_credit_refund || 0) + extraRf;
    const currentTotal = Number(rf.estimated_refund || 0);
    const goldenTotal = Math.max(currentTotal, Number(gr.estimated_refund || 0) + extraRf);
    const gainVsCur = Math.max(0, goldenTotal - currentTotal);

    $("sim-cmp-all-credit").textContent = C.formatKRW(allCreditTotal);
    $("sim-cmp-current").textContent = C.formatKRW(currentTotal);
    $("sim-cmp-golden").textContent = C.formatKRW(goldenTotal);

    const gainBadge = $("sim-cmp-golden-gain");
    if (gainVsCur > 0) {
      gainBadge.textContent = `+${C.formatKRW(gainVsCur)}`;
      gainBadge.classList.remove("hidden");
    } else {
      gainBadge.classList.add("hidden");
    }

    // Celebratory Golden Ratio Banner
    const goldenBanner = $("sim-golden-banner");
    if (state.tax.sim.goldenNotice) {
      goldenBanner.textContent = state.tax.sim.goldenNotice;
      goldenBanner.classList.remove("hidden");
    } else if (gainVsCur > 0) {
      goldenBanner.textContent = `✨ 같은 금액을 써도 황금비율(월 신용 ${formatManWon(gr.credit_monthly)} + 체크 ${formatManWon(gr.debit_monthly)})로 바꾸면 +${C.formatKRW(gainVsCur)} 더 돌려받아요!`;
      goldenBanner.classList.remove("hidden");
    } else if (Number(gr.extra_gain_vs_all_credit || 0) > 0 && currentTotal >= goldenTotal) {
      goldenBanner.textContent = `🎉 완벽한 황금비율이에요! 신용카드만 쓸 때보다 +${C.formatKRW(gr.extra_gain_vs_all_credit)} 더 돌려받아요!`;
      goldenBanner.classList.remove("hidden");
    } else {
      goldenBanner.classList.add("hidden");
    }

    // Plain-Korean 3-Step Summary
    $("sim-kid-step1").textContent = kid.step1_status || `혜택 시작선은 ${formatManWon(threshAmt)}이에요.`;
    $("sim-kid-step2").textContent = kid.step2_tip || "시작선을 넘으면 체크카드가 2배 더 돌려받아요.";
    $("sim-kid-step3").textContent = kid.step3_status || `최대 ${C.formatKRW(rf.max_basic_refund)} 중 ${C.formatKRW(rf.basic_only_refund)} 채웠어요.`;
  }

  function handleSimLoadActual() {
    const r = state.tax.sim.result;
    const avg = r && r.comparison && r.comparison.actual_prev_year_monthly_avg;
    const sim = state.tax.sim;

    if (avg && (avg.credit || avg.debit || avg.cash_receipt || avg.transit || avg.market || avg.culture)) {
      sim.creditMonthly = Math.min(4000000, Math.round(Number(avg.credit || 0) / 10000) * 10000);
      sim.debitMonthly = Math.min(4000000, Math.round((Number(avg.debit || 0) + Number(avg.cash_receipt || 0)) / 10000) * 10000);
      sim.transitMonthly = Math.min(500000, Math.round(Number(avg.transit || 0) / 10000) * 10000);
      sim.marketMonthly = Math.min(500000, Math.round(Number(avg.market || 0) / 10000) * 10000);
      sim.cultureMonthly = Math.min(500000, Math.round(Number(avg.culture || 0) / 10000) * 10000);
      sim.goldenNotice = "";
      syncSimSliderInputsAndLabels();
      runTaxSimulation();
      showToast(`${(r.comparison && r.comparison.compare_year) || state.tax.simYear - 1}년 월평균 소비 패턴을 불러왔어요!`);
    } else {
      // Sensible fallback when no prior-year data exists
      sim.creditMonthly = 1200000;
      sim.debitMonthly = 800000;
      sim.transitMonthly = 60000;
      sim.marketMonthly = 50000;
      sim.cultureMonthly = 50000;
      sim.goldenNotice = "";
      syncSimSliderInputsAndLabels();
      runTaxSimulation();
      showToast("이전 연도 내역이 없어 표준 소비 패턴으로 채웠어요.");
    }
  }

  function handleSimApplyGolden() {
    const r = state.tax.sim.result;
    if (!r) return;

    const sim = state.tax.sim;
    const gr = r.golden_ratio || {};
    const th = r.threshold || {};
    const prevRefund = Number((r.refund && r.refund.estimated_refund) || 0);
    const allCreditGain = Number(gr.extra_gain_vs_all_credit || 0);
    const curGain = Number(gr.extra_gain_vs_current || 0);

    // Keep exact same credit + debit monthly budget, placing up to 25% threshold on credit and rest on debit
    const baseMonthlyBudget = sim.creditMonthly + sim.debitMonthly;
    const thresholdMonthly = Math.round(Number(th.amount || 0) / 12);
    if (sim.transitMonthly === 0 && sim.marketMonthly === 0 && sim.cultureMonthly === 0 && gr.credit_monthly !== undefined) {
      sim.creditMonthly = Math.min(4000000, Number(gr.credit_monthly || 0));
      sim.debitMonthly = Math.min(4000000, Number(gr.debit_monthly || 0));
    } else {
      const optCredit = Math.min(baseMonthlyBudget, thresholdMonthly);
      const optDebit = Math.max(0, baseMonthlyBudget - optCredit);
      sim.creditMonthly = Math.min(4000000, optCredit);
      sim.debitMonthly = Math.min(4000000, optDebit);
    }

    if (curGain > 0) {
      sim.goldenNotice = `🎉 황금비율 적용 완료! 같은 금액을 써도 +${C.formatKRW(curGain)} 더 돌려받아요!`;
    } else if (allCreditGain > 0) {
      sim.goldenNotice = `🎉 황금비율 적용 완료! 신용카드만 쓸 때보다 +${C.formatKRW(allCreditGain)} 더 돌려받아요!`;
    } else {
      sim.goldenNotice = `✨ 황금비율(월 신용 ${formatManWon(sim.creditMonthly)} + 체크 ${formatManWon(sim.debitMonthly)})으로 맞췄어요!`;
    }

    syncSimSliderInputsAndLabels();
    runTaxSimulation();
    showToast(curGain > 0 ? `황금비율 적용! +${C.formatKRW(curGain)} 더 돌려받아요` : "최대 환급 황금비율로 맞췄어요!");
    void prevRefund;
  }

  /* ================= TAX POLICY EDITOR & SYNC SHEET ================= */
  function populatePolicyForm(pol) {
    if (!pol) return;
    const activeYear = getActiveTaxYear();
    const rates = pol.rates || {};
    const limits = pol.basic_limits || {};
    const under = limits.under_or_equal || {};
    const over = limits.over || {};

    $("policy-modal-title").textContent = `${activeYear}년 연말정산 정책 편집`;
    const metaParts = [];
    if (pol.version) metaParts.push(`v${String(pol.version).replace(/^v/i, "")}`);
    if (pol.effective_date) metaParts.push(`시행 ${pol.effective_date}`);
    if (pol.updated_at) metaParts.push(`갱신 ${String(pol.updated_at).slice(0, 10)}`);
    $("policy-modal-meta").textContent = metaParts.join(" · ");

    const toPct = (v) => Number((Number(v || 0) * 100).toFixed(2));
    $("pol-min-spend").value = toPct(pol.min_spend_ratio ?? 0.25);
    $("pol-culture-cap").value = Number(pol.culture_salary_cap ?? 70000000);
    $("pol-rate-credit").value = toPct(rates.credit ?? 0.15);
    $("pol-rate-debit").value = toPct(rates.debit ?? 0.30);
    $("pol-rate-cash").value = toPct(rates.cash_receipt ?? 0.30);
    $("pol-rate-culture").value = toPct(rates.culture ?? 0.30);
    $("pol-rate-market").value = toPct(rates.market ?? 0.40);
    $("pol-rate-transit").value = toPct(rates.transit ?? 0.40);

    $("pol-u-base").value = Number(under.base ?? 3000000);
    $("pol-u-extra").value = Number(under.extra_limit ?? 3000000);
    $("pol-u-c1").value = Number(under.child_1_bonus ?? 0);
    $("pol-u-c2").value = Number(under.child_2_plus_bonus ?? 0);

    $("pol-o-base").value = Number(over.base ?? 2500000);
    $("pol-o-extra").value = Number(over.extra_limit ?? 2000000);
    $("pol-o-c1").value = Number(over.child_1_bonus ?? 0);
    $("pol-o-c2").value = Number(over.child_2_plus_bonus ?? 0);

    $("pol-source-name").value = pol.source_name || "";
    $("pol-change-note").value = "";
    $("pol-feed-url").value = state.tax.policyFeedUrl || "";

    // Changelog (already newest-first from backend)
    const clEl = $("policy-changelog-list");
    const logs = Array.isArray(pol.changelog) ? pol.changelog : [];
    if (logs.length === 0) {
      clEl.innerHTML = `<li>등록된 변경 이력이 없습니다.</li>`;
    } else {
      clEl.innerHTML = logs
        .slice(0, 8)
        .map((entry) => {
          if (typeof entry === "string") {
            return `<li>${escapeHtml(entry)}</li>`;
          }
          const ts = entry.at || entry.date || entry.updated_at || "";
          const head = [entry.version ? `v${String(entry.version).replace(/^v/i, "")}` : "", String(ts).replace("T", " ").slice(0, 16)]
            .filter(Boolean)
            .join(" · ");
          const note = entry.note || entry.summary || entry.message || JSON.stringify(entry);
          return `<li>${head ? `<span class="changelog-meta tabular">${escapeHtml(head)}</span>` : ""}${escapeHtml(note)}</li>`;
        })
        .join("");
    }
  }

  async function openPolicyModal() {
    const activeYear = getActiveTaxYear();
    let pol =
      state.tax.viewMode === "simulate"
        ? state.tax.sim.result && state.tax.sim.result.policy
        : state.tax.summary && state.tax.summary.policy;
    const res = await apiFetch(`/api/tax/policy/${encodeURIComponent(activeYear)}`);
    if (res.authRequired) return;
    if (res.ok && res.data && res.data.policy) {
      pol = res.data.policy;
    } else if (!pol && res.networkError && Offline) {
      pol = Offline.getPolicy(activeYear);
    }
    if (pol) populatePolicyForm(pol);
    $("tax-policy-modal").classList.remove("hidden");
  }

  async function handlePolicyFormSubmit(evt) {
    evt.preventDefault();
    const activeYear = getActiveTaxYear();
    const fromPct = (id) => Number((Number($(id).value) / 100).toFixed(4));
    const toInt = (id) => Math.max(0, Math.round(Number($(id).value) || 0));

    const curPol =
      state.tax.viewMode === "simulate"
        ? state.tax.sim.result && state.tax.sim.result.policy
        : state.tax.summary && state.tax.summary.policy;
    const curLimits = (curPol && curPol.basic_limits) || {};
    const patch = {
      min_spend_ratio: fromPct("pol-min-spend"),
      culture_salary_cap: toInt("pol-culture-cap"),
      rates: {
        credit: fromPct("pol-rate-credit"),
        debit: fromPct("pol-rate-debit"),
        cash_receipt: fromPct("pol-rate-cash"),
        culture: fromPct("pol-rate-culture"),
        market: fromPct("pol-rate-market"),
        transit: fromPct("pol-rate-transit")
      },
      basic_limits: {
        salary_threshold: Number(curLimits.salary_threshold || 70000000),
        under_or_equal: {
          base: toInt("pol-u-base"),
          child_1_bonus: toInt("pol-u-c1"),
          child_2_plus_bonus: toInt("pol-u-c2"),
          extra_limit: toInt("pol-u-extra")
        },
        over: {
          base: toInt("pol-o-base"),
          child_1_bonus: toInt("pol-o-c1"),
          child_2_plus_bonus: toInt("pol-o-c2"),
          extra_limit: toInt("pol-o-extra")
        }
      },
      source_name: $("pol-source-name").value.trim() || "사용자 직접 수정"
    };
    const note = $("pol-change-note").value.trim();
    if (note) patch.note = note;

    const btn = $("btn-policy-save");
    btn.disabled = true;
    try {
      const res = await apiFetch(`/api/tax/policy/${encodeURIComponent(activeYear)}`, {
        method: "PATCH",
        body: patch
      });
      if (res.ok && res.data && res.data.ok) {
        if (Offline && res.data.policy) {
          Offline.saveSnapshot({ tax_policies: { [String(activeYear)]: res.data.policy } });
        }
        closeModal("tax-policy-modal");
        showToast(`${activeYear}년 정책이 즉시 반영되었습니다.`);
        await Promise.all([loadTaxSummary(), state.tax.viewMode === "simulate" ? runTaxSimulation() : Promise.resolve()]);
      } else if (res.networkError && Offline) {
        Offline.updatePolicy(activeYear, patch);
        closeModal("tax-policy-modal");
        showToast(`${activeYear}년 정책 오프라인 반영됨 · 연결 시 동기화돼요`);
        updateConnectionStatusUI();
        await Promise.all([loadTaxSummary(), state.tax.viewMode === "simulate" ? runTaxSimulation() : Promise.resolve()]);
      } else {
        showToast((res.data && res.data.error) || "정책 저장에 실패했습니다.", true);
      }
    } finally {
      btn.disabled = false;
    }
  }

  function handlePolicyReset() {
    const activeYear = getActiveTaxYear();
    openConfirm(
      "기본 법령으로 복원",
      `${activeYear}년 연말정산 정책을 내장된 법령 기본값으로 되돌릴까요?`,
      "복원하기",
      async () => {
        const res = await apiFetch(`/api/tax/policy/${encodeURIComponent(activeYear)}/reset`, {
          method: "POST"
        });
        if (res.ok && res.data && res.data.ok) {
          if (res.data.policy) populatePolicyForm(res.data.policy);
          showToast(`${activeYear}년 기본 법령으로 복원했어요.`);
          await refreshActiveTaxView();
        } else {
          showToast((res.data && res.data.error) || "정책 복원에 실패했습니다.", true);
        }
      }
    );
  }

  async function handlePolicySyncUrl() {
    const url = $("pol-feed-url").value.trim();
    if (!url) {
      showToast("동기화할 원격 정책 JSON URL을 입력해 주세요.", true);
      return;
    }
    const btn = $("btn-policy-sync-url");
    btn.disabled = true;
    try {
      state.tax.policyFeedUrl = url;
      await apiFetch("/api/settings", { method: "PATCH", body: { policy_feed_url: url } });
      const res = await apiFetch("/api/tax/policy/sync", {
        method: "POST",
        body: { url }
      });
      if (res.ok && res.data && res.data.ok) {
        const yrs = (res.data.updated_years || []).join(", ");
        showToast(yrs ? `정책 동기화 완료 (${yrs}년 반영)` : "원격 정책이 즉시 반영되었습니다.");
        await refreshActiveTaxView();
      } else {
        showToast((res.data && res.data.error) || "원격 정책 동기화에 실패했습니다.", true);
      }
    } finally {
      btn.disabled = false;
    }
  }

  async function handlePolicySyncJson() {
    const raw = $("pol-json-paste").value.trim();
    if (!raw) {
      showToast("반영할 정책 JSON을 붙여넣어 주세요.", true);
      return;
    }
    let parsed;
    try {
      parsed = JSON.parse(raw);
    } catch (_) {
      showToast("올바른 JSON 형식이 아닙니다.", true);
      return;
    }

    const btn = $("btn-policy-sync-json");
    btn.disabled = true;
    try {
      const res = await apiFetch("/api/tax/policy/sync", {
        method: "POST",
        body: { policy: parsed }
      });
      if (res.ok && res.data && res.data.ok) {
        $("pol-json-paste").value = "";
        const yrs = (res.data.updated_years || []).join(", ");
        showToast(yrs ? `JSON 정책 반영 완료 (${yrs}년)` : "JSON 정책이 즉시 반영되었습니다.");
        await refreshActiveTaxView();
      } else {
        showToast((res.data && res.data.error) || "JSON 정책 반영에 실패했습니다.", true);
      }
    } finally {
      btn.disabled = false;
    }
  }

  /* ================= SETTINGS & DATA MANAGEMENT ================= */
  async function copyText(text, label) {
    if (!text) return;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      showToast(`${label} 복사됨`);
    } catch (_) {
      showToast("클립보드 복사에 실패했습니다.", true);
    }
  }

  async function saveBudget() {
    const val = Math.max(0, Math.round(Number($("setting-budget").value) || 0));
    const res = await apiFetch("/api/settings", {
      method: "PATCH",
      body: { monthly_budget: val }
    });
    if (res.ok) {
      showToast(`월간 목표 예산을 ${C.formatKRW(val)}으로 저장했어요.`);
      scheduleLiveRefresh();
    } else if (res.networkError && Offline) {
      Offline.updateSettings({ monthly_budget: val });
      showToast(`예산 ${C.formatKRW(val)} 오프라인 저장됨 · 연결 시 동기화돼요`);
      scheduleLiveRefresh();
    } else {
      showToast("예산 저장에 실패했습니다.", true);
    }
  }

  async function toggleRequireToken() {
    const checked = $("setting-require-token").checked;
    const res = await apiFetch("/api/settings", {
      method: "PATCH",
      body: { require_token: checked }
    });
    if (res.ok) {
      showToast(checked ? "웹훅 보안 토큰 검사를 켰습니다." : "웹훅 보안 토큰 검사를 껐습니다.");
      await loadMeta();
    } else if (res.networkError && Offline) {
      Offline.updateSettings({ require_token: checked });
      showToast("오프라인 설정 저장됨 · 연결 시 동기화돼요");
      updateConnectionStatusUI();
    } else {
      $("setting-require-token").checked = !checked;
      showToast("보안 설정 변경에 실패했습니다.", true);
    }
  }

  function handleDemoLoad() {
    openConfirm(
      "샘플 데이터 불러오기",
      "2024년~2026년 한국 주요 카드사 샘플 지출 내역을 불러옵니다. 기존 실사용 내역은 유지됩니다.",
      "불러오기",
      async () => {
        const { ok } = await apiFetch("/api/demo/load", { method: "POST" });
        if (ok) {
          showToast("샘플 데이터(2024~2026)를 불러왔어요.");
          scheduleLiveRefresh();
        } else {
          showToast("샘플 데이터 로드에 실패했습니다.", true);
        }
      }
    );
  }

  function handleDemoClear(clearAll) {
    const title = clearAll ? "전체 데이터 초기화" : "샘플 데이터 지우기";
    const desc = clearAll
      ? "샘플 내역과 직접 기록한 모든 결제 내역을 완전히 삭제하고 빈 가계부로 시작합니다."
      : "샘플(데모) 내역만 깔끔하게 삭제합니다. 직접 입력하거나 문자로 수신한 내역은 안전하게 유지됩니다.";
    openConfirm(title, desc, clearAll ? "전체 초기화" : "샘플 삭제", async () => {
      const url = clearAll ? "/api/demo/clear?all=true" : "/api/demo/clear";
      const { ok } = await apiFetch(url, { method: "POST" });
      if (ok) {
        showToast(clearAll ? "모든 데이터를 초기화했어요." : "샘플 데이터를 삭제했어요.");
        scheduleLiveRefresh();
      } else {
        showToast("데이터 정리에 실패했습니다.", true);
      }
    });
  }

  /* ================= REAL-TIME SSE CLIENT ================= */
  function setSseStatus(status) {
    state.sseState = status;
    updateConnectionStatusUI();
  }

  function connectSSE() {
    if (state.auth.locked) return;
    if (state.eventSource) {
      try {
        state.eventSource.close();
      } catch (_) {}
      state.eventSource = null;
    }
    clearTimeout(state.sseRetryTimer);

    if (typeof EventSource === "undefined") {
      setSseStatus("reconnecting");
      return;
    }

    const es = new EventSource("/api/events");
    state.eventSource = es;

    es.onopen = () => {
      setSseStatus("connected");
      if (state.isOffline || (Offline && Offline.getOutbox().length > 0)) {
        attemptReconnectAndSync(false);
      }
    };

    es.addEventListener("transaction_created", (evt) => {
      let payload = null;
      try {
        payload = JSON.parse(evt.data);
      } catch (_) {}
      const tx = payload && (payload.transaction || payload);
      if (tx && tx.merchant) {
        const amtStr = tx.tx_type === "cancel" ? C.formatSignedKRW(tx.amount) : C.formatKRW(tx.amount);
        showToast(`${tx.card_company} · ${tx.merchant} ${amtStr} 방금 반영됨`);
      }
      scheduleLiveRefresh();
    });

    es.addEventListener("transaction_updated", () => {
      scheduleLiveRefresh();
    });

    es.addEventListener("transaction_deleted", () => {
      scheduleLiveRefresh();
    });

    es.addEventListener("data_reset", () => {
      scheduleLiveRefresh();
    });

    es.addEventListener("settings_updated", () => {
      scheduleLiveRefresh();
    });

    es.addEventListener("tax_policy_updated", () => {
      showToast("연말정산 정책이 즉시 반영되었습니다");
      loadTaxSummary();
      if (state.tax.viewMode === "simulate" || state.tax.sim.result) {
        runTaxSimulation();
      }
    });

    es.onerror = () => {
      setSseStatus("reconnecting");
      try {
        es.close();
      } catch (_) {}
      state.eventSource = null;
      clearTimeout(state.sseRetryTimer);
      state.sseRetryTimer = setTimeout(connectSSE, 3500);
    };
  }

  /* ================= NAVIGATION & PERIOD STEPPER ================= */
  function switchTab(tabName) {
    state.tab = tabName;
    C.hideTooltip($("chart-tooltip"));

    document.querySelectorAll(".tab-view").forEach((sec) => {
      sec.classList.toggle("active", sec.id === `view-${tabName}`);
    });
    document.querySelectorAll(".tab-item").forEach((btn) => {
      const active = btn.dataset.tab === tabName;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    window.scrollTo({ top: 0, behavior: "instant" });

    if (tabName === "dashboard") {
      loadDashboard();
    } else if (tabName === "transactions") {
      loadTransactions(false);
    } else if (tabName === "eeum") {
      loadEeumSummary();
    } else if (tabName === "tax") {
      refreshActiveTaxView();
    } else if (tabName === "setup") {
      loadMeta();
    }
  }

  function stepPeriod(delta) {
    if (state.mode === "monthly") {
      let m = state.month + delta;
      let y = state.year;
      if (m < 1) {
        m = 12;
        y -= 1;
      } else if (m > 12) {
        m = 1;
        y += 1;
      }
      state.year = y;
      state.month = m;
      state.quarter = Math.floor((m - 1) / 3) + 1;
    } else if (state.mode === "quarterly") {
      let q = state.quarter + delta;
      let y = state.year;
      if (q < 1) {
        q = 4;
        y -= 1;
      } else if (q > 4) {
        q = 1;
        y += 1;
      }
      state.year = y;
      state.quarter = q;
      state.month = (q - 1) * 3 + 1;
    } else {
      state.year += delta;
    }
    loadDashboard();
  }

  function resetToTodayPeriod() {
    state.year = now.getFullYear();
    state.month = now.getMonth() + 1;
    state.quarter = Math.floor(now.getMonth() / 3) + 1;
    loadDashboard();
  }

  /* ================= EVENT BINDINGS ================= */
  function bindEvents() {
    // Theme toggle & Live/Offline pill reconnect
    $("theme-toggle").addEventListener("click", toggleTheme);
    $("sse-pill").addEventListener("click", () => attemptReconnectAndSync(true));

    // Demo badge -> jump to setup data section
    $("demo-badge").addEventListener("click", () => {
      switchTab("setup");
      setTimeout(() => {
        $("btn-demo-clear").scrollIntoView({ behavior: "smooth", block: "center" });
      }, 120);
    });

    // Bottom tabs
    document.querySelectorAll(".tab-item").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    // Segmented mode buttons (Dashboard)
    document.querySelectorAll(".segment-btn[data-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextMode = btn.dataset.mode;
        if (nextMode && nextMode !== state.mode) {
          state.mode = nextMode;
          loadDashboard();
        }
      });
    });

    // Period stepper
    $("period-prev").addEventListener("click", () => stepPeriod(-1));
    $("period-next").addEventListener("click", () => stepPeriod(1));
    $("period-today-btn").addEventListener("click", resetToTodayPeriod);

    // View all recent tx
    $("view-all-tx-btn").addEventListener("click", () => {
      state.txFilters.periodMode = "all";
      state.txFilters.card = "";
      state.txFilters.category = "";
      state.txFilters.paymentMethod = "";
      state.txFilters.q = "";
      $("tx-filter-card").value = "";
      $("tx-filter-category").value = "";
      $("tx-filter-method").value = "";
      $("tx-search").value = "";
      $("tx-search-clear").classList.add("hidden");
      switchTab("transactions");
    });

    // Transactions tab controls (월별 / 기간별 / 전체 + 텍스트 검색)
    $("btn-add-tx").addEventListener("click", () => openTxModal(null));
    document.querySelectorAll("#tx-period-modes .tx-pm-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextMode = btn.dataset.txPeriodMode || "month";
        if (nextMode !== state.txFilters.periodMode) {
          state.txFilters.periodMode = nextMode;
          loadTransactions(false);
        }
      });
    });
    $("tx-month-prev").addEventListener("click", () => stepTxMonth(-1));
    $("tx-month-next").addEventListener("click", () => stepTxMonth(1));
    $("tx-month-today").addEventListener("click", () => {
      state.txFilters.periodMode = "month";
      state.txFilters.year = now.getFullYear();
      state.txFilters.month = now.getMonth() + 1;
      loadTransactions(false);
    });
    $("tx-month-input").addEventListener("change", (e) => {
      const val = String(e.target.value || "");
      const m = val.match(/^(\d{4})-(\d{2})$/);
      if (m) {
        state.txFilters.periodMode = "month";
        state.txFilters.year = Number(m[1]);
        state.txFilters.month = Number(m[2]);
        loadTransactions(false);
      }
    });
    $("tx-date-from").addEventListener("change", (e) => {
      state.txFilters.periodMode = "range";
      state.txFilters.dateFrom = e.target.value || "";
      if (state.txFilters.dateTo && state.txFilters.dateFrom && state.txFilters.dateFrom > state.txFilters.dateTo) {
        state.txFilters.dateTo = state.txFilters.dateFrom;
      }
      loadTransactions(false);
    });
    $("tx-date-to").addEventListener("change", (e) => {
      state.txFilters.periodMode = "range";
      state.txFilters.dateTo = e.target.value || "";
      if (state.txFilters.dateFrom && state.txFilters.dateTo && state.txFilters.dateTo < state.txFilters.dateFrom) {
        state.txFilters.dateFrom = state.txFilters.dateTo;
      }
      loadTransactions(false);
    });
    document.querySelectorAll(".tx-range-preset").forEach((btn) => {
      btn.addEventListener("click", () => applyTxRangePreset(btn.dataset.rangePreset));
    });
    $("tx-filter-card").addEventListener("change", (e) => {
      state.txFilters.card = e.target.value;
      loadTransactions(false);
    });
    $("tx-filter-category").addEventListener("change", (e) => {
      state.txFilters.category = e.target.value;
      loadTransactions(false);
    });
    $("tx-filter-method").addEventListener("change", (e) => {
      state.txFilters.paymentMethod = e.target.value;
      loadTransactions(false);
    });
    $("tx-search").addEventListener("input", (e) => {
      state.txFilters.q = e.target.value;
      $("tx-search-clear").classList.toggle("hidden", !e.target.value);
      clearTimeout(state.searchTimer);
      state.searchTimer = setTimeout(() => loadTransactions(false), 220);
    });
    $("tx-search-clear").addEventListener("click", () => {
      $("tx-search").value = "";
      $("tx-search-clear").classList.add("hidden");
      state.txFilters.q = "";
      loadTransactions(false);
    });
    $("tx-filter-reset").addEventListener("click", () => {
      state.txFilters.periodMode = "month";
      state.txFilters.year = now.getFullYear();
      state.txFilters.month = now.getMonth() + 1;
      state.txFilters.card = "";
      state.txFilters.category = "";
      state.txFilters.paymentMethod = "";
      state.txFilters.q = "";
      $("tx-filter-card").value = "";
      $("tx-filter-category").value = "";
      $("tx-filter-method").value = "";
      $("tx-search").value = "";
      $("tx-search-clear").classList.add("hidden");
      loadTransactions(false);
    });
    $("tx-load-more").addEventListener("click", () => {
      state.txFilters.offset += state.txFilters.limit;
      loadTransactions(true);
    });

    // Dedicated 인천e음 Dashboard tab controls
    document.querySelectorAll(".eeum-mode-btn[data-eeum-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextMode = btn.dataset.eeumMode;
        if (nextMode && nextMode !== state.eeumDash.mode) {
          state.eeumDash.mode = nextMode;
          loadEeumDashboard();
        }
      });
    });
    $("eeum-period-prev").addEventListener("click", () => stepEeumPeriod(-1));
    $("eeum-period-next").addEventListener("click", () => stepEeumPeriod(1));
    $("eeum-period-today-btn").addEventListener("click", resetEeumToTodayPeriod);
    $("btn-eeum-go-register").addEventListener("click", () => openRegisterTab("eeum", "bulk"));

    // Tax Deduction tab controls (2-Mode Switcher + Year Select + Actual + Simulator)
    renderTaxYearSelect();
    document.querySelectorAll(".tax-mode-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchTaxMode(btn.dataset.taxMode));
    });
    $("tax-year-select").addEventListener("change", (e) => {
      const y = Number(e.target.value);
      if (!y) return;
      if (state.tax.viewMode === "simulate") {
        state.tax.simYear = y;
      } else {
        state.tax.year = y;
      }
      refreshActiveTaxView();
    });
    $("btn-open-policy-sheet").addEventListener("click", openPolicyModal);
    $("tax-input-salary").addEventListener("input", (e) => {
      state.tax.salary = Math.max(0, Math.round(Number(e.target.value) || 0));
      scheduleTaxInputsSaveAndRefresh();
    });
    document.querySelectorAll(".tax-salary-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = Number(btn.dataset.salary);
        if (val > 0) {
          state.tax.salary = val;
          $("tax-input-salary").value = val;
          scheduleTaxInputsSaveAndRefresh();
        }
      });
    });
    document.querySelectorAll("#tax-children-group .child-seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.tax.children = Number(btn.dataset.children || 0);
        scheduleTaxInputsSaveAndRefresh();
      });
    });
    $("tax-input-cash").addEventListener("input", (e) => {
      state.tax.cashReceiptExtra = Math.max(0, Math.round(Number(e.target.value) || 0));
      scheduleTaxInputsSaveAndRefresh();
    });

    // Next-Year Simulator controls
    syncSimSliderInputsAndLabels();
    $("btn-sim-load-actual").addEventListener("click", handleSimLoadActual);
    $("btn-sim-apply-golden").addEventListener("click", handleSimApplyGolden);
    $("sim-slider-salary").addEventListener("input", (e) => {
      state.tax.sim.salary = Number(e.target.value) || 60000000;
      scheduleTaxSimulation();
    });
    document.querySelectorAll(".sim-salary-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = Number(btn.dataset.simPresetSalary);
        if (val > 0) {
          state.tax.sim.salary = val;
          scheduleTaxSimulation();
        }
      });
    });
    document.querySelectorAll("#sim-children-group .child-seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.tax.sim.children = Number(btn.dataset.simChildren || 0);
        scheduleTaxSimulation();
      });
    });
    $("sim-slider-credit").addEventListener("input", (e) => {
      state.tax.sim.creditMonthly = Number(e.target.value) || 0;
      scheduleTaxSimulation();
    });
    $("sim-slider-debit").addEventListener("input", (e) => {
      state.tax.sim.debitMonthly = Number(e.target.value) || 0;
      scheduleTaxSimulation();
    });
    $("sim-slider-transit").addEventListener("input", (e) => {
      state.tax.sim.transitMonthly = Number(e.target.value) || 0;
      scheduleTaxSimulation();
    });
    $("sim-slider-market").addEventListener("input", (e) => {
      state.tax.sim.marketMonthly = Number(e.target.value) || 0;
      scheduleTaxSimulation();
    });
    $("sim-slider-culture").addEventListener("input", (e) => {
      state.tax.sim.cultureMonthly = Number(e.target.value) || 0;
      scheduleTaxSimulation();
    });

    // Policy Editor sheet controls
    $("policy-form").addEventListener("submit", handlePolicyFormSubmit);
    $("btn-policy-reset").addEventListener("click", handlePolicyReset);
    $("btn-policy-sync-url").addEventListener("click", handlePolicySyncUrl);
    $("btn-policy-sync-json").addEventListener("click", handlePolicySyncJson);

    // Tx Modal
    document.querySelectorAll("#tx-form .type-btn").forEach((btn) => {
      btn.addEventListener("click", () => setModalTxType(btn.dataset.txType));
    });
    $("tx-form").addEventListener("submit", handleTxFormSubmit);
    $("tx-delete-btn").addEventListener("click", handleTxDeleteClick);

    // Close modals
    document.querySelectorAll("[data-close-modal]").forEach((el) => {
      el.addEventListener("click", () => closeModal(el.dataset.closeModal));
    });
    $("confirm-ok").addEventListener("click", async () => {
      closeModal("confirm-modal");
      if (typeof state.confirmCallback === "function") {
        const cb = state.confirmCallback;
        state.confirmCallback = null;
        await cb();
      }
    });
    document.addEventListener("keydown", (e) => {
      if (state.auth.locked) {
        if (/^[0-9]$/.test(e.key)) {
          e.preventDefault();
          handlePinDigit(e.key);
        } else if (e.key === "Backspace") {
          e.preventDefault();
          handlePinBackspace();
        } else if (e.key === "Enter") {
          e.preventDefault();
          submitPinLogin();
        }
        return;
      }
      if (e.key === "Escape") {
        closeModal("confirm-modal");
        closeModal("pin-settings-modal");
        closeModal("tax-policy-modal");
        closeModal("tx-modal");
      }
    });

    // PIN Lock keypad & security settings bindings
    document.querySelectorAll("#pin-keypad .pin-key[data-pin-digit]").forEach((btn) => {
      btn.addEventListener("click", () => handlePinDigit(btn.dataset.pinDigit));
    });
    $("pin-key-back").addEventListener("click", handlePinBackspace);
    $("pin-key-submit").addEventListener("click", submitPinLogin);
    $("btn-pin-setup").addEventListener("click", () => openPinSettingsModal("setup"));
    $("btn-pin-change").addEventListener("click", () => openPinSettingsModal("change"));
    $("btn-pin-disable").addEventListener("click", () => openPinSettingsModal("disable"));
    $("btn-pin-lock-now").addEventListener("click", handlePinLockNow);
    $("pin-settings-form").addEventListener("submit", handlePinSettingsSubmit);

    // 등록 탭: 카드 vs 인천e음 구분 + 사진/다건/1건 전환
    document.querySelectorAll(".reg-source-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchRegSource(btn.dataset.regSource));
    });
    document.querySelectorAll(".sim-subtab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchSimSubTab(btn.dataset.simSubtab));
    });
    syncRegisterPanelsUI();
    renderTxPeriodControlsUI();

    $("btn-single-manual-card").addEventListener("click", () => openTxModal(null));
    $("bulk-photo-input").addEventListener("change", (e) => {
      if (e.target.files && e.target.files.length > 0) handleBulkPhotoFiles(e.target.files);
      e.target.value = "";
    });
    const bulkDrop = $("bulk-photo-dropzone");
    if (bulkDrop) {
      bulkDrop.addEventListener("dragover", (e) => {
        e.preventDefault();
        bulkDrop.classList.add("dragover");
      });
      bulkDrop.addEventListener("dragleave", () => bulkDrop.classList.remove("dragover"));
      bulkDrop.addEventListener("drop", (e) => {
        e.preventDefault();
        bulkDrop.classList.remove("dragover");
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
          handleBulkPhotoFiles(e.dataTransfer.files);
        }
      });
    }
    $("btn-bulk-parse").addEventListener("click", handleBulkParse);
    $("btn-bulk-sample").addEventListener("click", handleBulkSample);
    $("btn-bulk-clear").addEventListener("click", handleBulkClear);
    $("btn-bulk-save").addEventListener("click", handleBulkSave);
    $("btn-ocr-send-to-bulk").addEventListener("click", handleOcrSendToBulk);

    // 인천e음 등록 & 대시보드 바로가기 controls
    $("eeum-manual-date").value = `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
    populateSelect($("eeum-manual-category"), DEFAULT_CATEGORIES, null, DEFAULT_CATEGORIES[0]);
    updateEeumManualNetPreview();
    $("btn-eeum-view-tx").addEventListener("click", () => jumpToEeumTransactions({ allTime: true }));
    if ($("btn-eeum-recent-all")) {
      $("btn-eeum-recent-all").addEventListener("click", () => jumpToEeumTransactions({ allTime: true }));
    }
    $("eeum-file-input").addEventListener("change", (e) => {
      if (e.target.files && e.target.files.length > 0) handleEeumOcrFiles(e.target.files);
      e.target.value = "";
    });
    const eeumDropzone = $("eeum-dropzone");
    if (eeumDropzone) {
      eeumDropzone.addEventListener("dragover", (e) => {
        e.preventDefault();
        eeumDropzone.classList.add("dragover");
      });
      eeumDropzone.addEventListener("dragleave", () => {
        eeumDropzone.classList.remove("dragover");
      });
      eeumDropzone.addEventListener("drop", (e) => {
        e.preventDefault();
        eeumDropzone.classList.remove("dragover");
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
          handleEeumOcrFiles(e.dataTransfer.files);
        }
      });
    }
    $("btn-eeum-clear-uploads").addEventListener("click", handleClearEeumUploads);
    document.querySelectorAll("#eeum-kind-tabs .eeum-kind-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.eeum.kindFilter = btn.dataset.eeumKind || "usage";
        renderEeumPreview();
      });
    });
    $("btn-eeum-toggle-all").addEventListener("click", handleEeumToggleAllVisible);
    $("btn-eeum-parse").addEventListener("click", handleEeumParse);
    $("btn-eeum-sample").addEventListener("click", handleEeumSample);
    $("btn-eeum-clear").addEventListener("click", handleEeumClear);
    $("btn-eeum-save").addEventListener("click", handleEeumSave);
    $("eeum-manual-total").addEventListener("input", updateEeumManualNetPreview);
    $("eeum-manual-cashback").addEventListener("input", updateEeumManualNetPreview);
    $("eeum-manual-form").addEventListener("submit", handleEeumManualSubmit);

    // Screenshot OCR multi-upload controls
    $("ocr-file-input").addEventListener("change", (e) => {
      if (e.target.files && e.target.files.length > 0) {
        handleOcrFiles(e.target.files);
      }
      e.target.value = "";
    });
    const dropzone = $("ocr-dropzone");
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
    dropzone.addEventListener("dragleave", () => {
      dropzone.classList.remove("dragover");
    });
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
        handleOcrFiles(e.dataTransfer.files);
      }
    });
    document.addEventListener("paste", (e) => {
      if (state.tab !== "simulator" || state.auth.locked) return;
      const items = e.clipboardData && e.clipboardData.items;
      if (!items) return;
      const imgs = [];
      for (let i = 0; i < items.length; i++) {
        if (items[i].type && items[i].type.startsWith("image/")) {
          const f = items[i].getAsFile();
          if (f) imgs.push(f);
        }
      }
      if (imgs.length > 0) {
        e.preventDefault();
        if (state.regSource === "eeum") {
          handleEeumOcrFiles(imgs);
        } else if (state.simSubTab === "bulk") {
          handleBulkPhotoFiles(imgs);
        } else {
          handleOcrFiles(imgs);
        }
      }
    });
    $("btn-ocr-clear-all").addEventListener("click", handleClearAllOcrUploads);
    $("btn-ocr-reparse").addEventListener("click", handleOcrReparseText);
    $("btn-ocr-save-selected").addEventListener("click", handleOcrSaveSelected);
    $("btn-ocr-copy-to-sms").addEventListener("click", () => {
      const txt = $("ocr-raw-text-editor").value.trim();
      if (!txt) return;
      $("sms-text").value = txt;
      runSmsPreview();
      showToast("인식된 텍스트를 문자 입력 칸에 붙여넣었어요.");
    });

    // Simulator controls
    $("sms-text").addEventListener("input", scheduleSmsPreview);
    $("sms-sender").addEventListener("input", scheduleSmsPreview);
    $("btn-send-sms").addEventListener("click", handleSendSms);
    $("btn-clear-sms").addEventListener("click", () => {
      $("sms-text").value = "";
      $("sms-sender").value = "";
      state.selectedSampleIdx = -1;
      document.querySelectorAll(".sample-chip").forEach((b) => b.classList.remove("selected"));
      runSmsPreview();
    });

    // Setup controls
    $("btn-sync-now").addEventListener("click", () => attemptReconnectAndSync(true));
    $("btn-copy-install-cmd").addEventListener("click", () =>
      copyText($("install-cmd-display").textContent.trim(), "상시 실행 설치 명령")
    );
    $("btn-copy-webhook").addEventListener("click", () =>
      copyText($("webhook-url-display").textContent.trim(), "웹훅 주소")
    );
    $("btn-copy-token").addEventListener("click", () =>
      copyText($("webhook-token-display").textContent.trim(), "보안 토큰")
    );
    $("btn-save-budget").addEventListener("click", saveBudget);
    $("btn-gemini-save").addEventListener("click", handleGeminiKeySave);
    $("btn-gemini-clear").addEventListener("click", handleGeminiKeyClear);
    document.querySelectorAll(".preset-chip[data-budget]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("setting-budget").value = btn.dataset.budget;
        saveBudget();
      });
    });
    $("setting-require-token").addEventListener("change", toggleRequireToken);
    $("btn-demo-load").addEventListener("click", handleDemoLoad);
    $("btn-demo-clear").addEventListener("click", () => handleDemoClear(false));
    $("btn-data-clear-all").addEventListener("click", () => handleDemoClear(true));

    // Network & app visibility recovery listeners
    window.addEventListener("online", () => attemptReconnectAndSync(false));
    window.addEventListener("offline", () => enterOfflineMode());
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") {
        attemptReconnectAndSync(false);
      }
    });

    // Dismiss chart tooltip on scroll or tap outside SVG
    window.addEventListener("scroll", () => C.hideTooltip($("chart-tooltip")), { passive: true });
    document.addEventListener("touchstart", (e) => {
      if (!e.target.closest || !e.target.closest(".chart-svg")) {
        C.hideTooltip($("chart-tooltip"));
      }
    }, { passive: true });
  }

  /* ================= SERVICE WORKER ================= */
  function registerServiceWorker() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
  }

  /* ================= BOOTSTRAP ================= */
  async function init() {
    initTheme();
    bindEvents();
    registerServiceWorker();
    updateConnectionStatusUI();

    // Check auth status BEFORE fetching any financial data or opening SSE
    const authRes = await apiFetch("/api/auth/status", { skipWhenOffline: false, timeoutMs: 4000 });
    if (authRes.ok && authRes.data) {
      state.auth.pinEnabled = Boolean(authRes.data.pin_enabled);
      state.auth.pinLength = Number(authRes.data.pin_length || 4);
      state.auth.authenticated = Boolean(authRes.data.authenticated);
      state.auth.isCloud = Boolean(authRes.data.is_cloud);
      renderPinSecurityUI();

      if (state.auth.pinEnabled && !state.auth.authenticated) {
        lockApp("");
        return;
      }
    }

    connectSSE();

    await Promise.all([loadMeta(), loadDashboard()]);
    if (!state.isOffline) {
      if (Offline && Offline.getOutbox().length > 0) {
        await attemptReconnectAndSync(false);
      } else {
        scheduleSnapshotBackup();
      }
    }
    updateConnectionStatusUI();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
