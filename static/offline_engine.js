/* ==========================================================================
   카드한눈 (Card Glance) — 100% Offline-First Compute, Cache & Outbox Engine
   Zero external dependencies. Mirrors backend analytics, SMS parser & tax engine.
   ========================================================================== */

(function (global) {
  "use strict";

  const STORAGE_KEY = "cardglance_cache_v1";

  const DEFAULT_CATEGORIES = [
    "식비",
    "주거/통신",
    "구독",
    "교통/차량",
    "쇼핑/생활",
    "의료/건강",
    "여가/여행",
    "보험/금융",
    "경조사/선물",
    "기타"
  ];

  const DEFAULT_CARD_COMPANIES = [
    "신한카드",
    "삼성카드",
    "현대카드",
    "KB국민카드",
    "우리카드",
    "하나카드",
    "롯데카드",
    "NH농협카드",
    "BC카드",
    "카카오뱅크",
    "토스뱅크",
    "IBK기업은행",
    "씨티카드",
    "인천e음",
    "기타카드"
  ];

  const DEFAULT_SAMPLE_SMS = [
    {
      label: "신한카드 · 스타벅스 (일시불)",
      card_company: "신한카드",
      sender: "1544-7200",
      text: "[Web발신]\n신한카드승인 홍*동(1234) 12/28 09:15\n6,500원 일시불\n스타벅스코리아\n누적 342,500원"
    },
    {
      label: "삼성카드 · 쿠팡 (3개월 할부)",
      card_company: "삼성카드",
      sender: "1588-8700",
      text: "[Web발신]\n삼성카드승인 홍*동\n5*6*\n12/28 19:20\n쿠팡(주)\n129,000원 3개월할부"
    },
    {
      label: "KB국민체크 · 티머니 대중교통",
      card_company: "KB국민카드",
      sender: "1588-1688",
      text: "[Web발신]\nKB국민체크(8901) 승인\n12/29 08:30\n58,400원\n티머니 후불교통"
    },
    {
      label: "국세청 현금영수증 · 광장시장",
      card_company: "기타카드",
      sender: "126",
      text: "[Web발신]\n국세청 현금영수증 승인\n12/29 13:10\n24,000원\n광장시장 빈대떡"
    },
    {
      label: "현대카드 · 배달의민족 승인취소",
      card_company: "현대카드",
      sender: "1577-6200",
      text: "[Web발신]\n현대카드 승인취소 홍*동\n12/29 20:45\n28,500원 일시불\n배달의민족"
    }
  ];

  const DEFAULT_SETTINGS = {
    monthly_budget: 2000000,
    annual_salary: 60000000,
    children_count: 0,
    cash_receipt_extra: 0,
    webhook_token: "",
    require_token: false,
    policy_feed_url: ""
  };

  const BASE_BRACKETS = [
    { up_to: 14000000, rate: 0.06, progressive_deduction: 0, label: "과세표준 1,400만원 이하 (6.6%)" },
    { up_to: 50000000, rate: 0.15, progressive_deduction: 1260000, label: "과세표준 5,000만원 이하 (16.5%)" },
    { up_to: 88000000, rate: 0.24, progressive_deduction: 5760000, label: "과세표준 8,800만원 이하 (26.4%)" },
    { up_to: 150000000, rate: 0.35, progressive_deduction: 15440000, label: "과세표준 1.5억원 이하 (38.5%)" },
    { up_to: 300000000, rate: 0.38, progressive_deduction: 19940000, label: "과세표준 3억원 이하 (41.8%)" },
    { up_to: 500000000, rate: 0.40, progressive_deduction: 25940000, label: "과세표준 5억원 이하 (44.0%)" },
    { up_to: 1000000000, rate: 0.42, progressive_deduction: 35940000, label: "과세표준 10억원 이하 (46.2%)" },
    { up_to: null, rate: 0.45, progressive_deduction: 65940000, label: "과세표준 10억원 초과 (49.5%)" }
  ];

  function buildBuiltinPolicies() {
    const cloneB = () => BASE_BRACKETS.map((b) => Object.assign({}, b));
    return {
      "2024": {
        year: 2024,
        version: "2024.1",
        effective_date: "2024-01-01",
        updated_at: "2024-01-01T00:00:00",
        source_name: "2024년 귀속 조세특례제한법 (로컬 내장)",
        min_spend_ratio: 0.25,
        rates: { credit: 0.15, debit: 0.30, cash_receipt: 0.30, culture: 0.30, market: 0.40, transit: 0.40 },
        culture_salary_cap: 70000000,
        basic_limits: {
          salary_threshold: 70000000,
          under_or_equal: { base: 3000000, child_1_bonus: 0, child_2_plus_bonus: 0, extra_limit: 3000000 },
          over: { base: 2500000, child_1_bonus: 0, child_2_plus_bonus: 0, extra_limit: 2000000 }
        },
        local_tax_multiplier: 1.1,
        income_tax_brackets: cloneB(),
        changelog: [{ at: "2024-01-01", version: "2024.1", note: "2024년 귀속 법령 기본 프리셋" }]
      },
      "2025": {
        year: 2025,
        version: "2025.1",
        effective_date: "2025-01-01",
        updated_at: "2025-01-01T00:00:00",
        source_name: "2025년 귀속 조세특례제한법 (로컬 내장)",
        min_spend_ratio: 0.25,
        rates: { credit: 0.15, debit: 0.30, cash_receipt: 0.30, culture: 0.30, market: 0.40, transit: 0.40 },
        culture_salary_cap: 70000000,
        basic_limits: {
          salary_threshold: 70000000,
          under_or_equal: { base: 3000000, child_1_bonus: 0, child_2_plus_bonus: 0, extra_limit: 3000000 },
          over: { base: 2500000, child_1_bonus: 0, child_2_plus_bonus: 0, extra_limit: 2000000 }
        },
        local_tax_multiplier: 1.1,
        income_tax_brackets: cloneB(),
        changelog: [{ at: "2025-01-01", version: "2025.1", note: "2025년 귀속 법령 기본 프리셋" }]
      },
      "2026": {
        year: 2026,
        version: "2026.1",
        effective_date: "2026-01-01",
        updated_at: "2026-01-01T00:00:00",
        source_name: "2026년 귀속 조세특례제한법 (로컬 내장)",
        min_spend_ratio: 0.25,
        rates: { credit: 0.15, debit: 0.30, cash_receipt: 0.30, culture: 0.30, market: 0.40, transit: 0.40 },
        culture_salary_cap: 70000000,
        basic_limits: {
          salary_threshold: 70000000,
          under_or_equal: { base: 3000000, child_1_bonus: 500000, child_2_plus_bonus: 1000000, extra_limit: 3000000 },
          over: { base: 2500000, child_1_bonus: 250000, child_2_plus_bonus: 500000, extra_limit: 2000000 }
        },
        local_tax_multiplier: 1.1,
        income_tax_brackets: cloneB(),
        changelog: [{ at: "2026-01-01", version: "2026.1", note: "2026년 귀속 법령 프리셋 (자녀 가산한도 포함)" }]
      },
      "2027": {
        year: 2027,
        version: "2027.1",
        effective_date: "2027-01-01",
        updated_at: "2027-01-01T00:00:00",
        source_name: "2027년 귀속 일몰 가정 프리셋 (대중교통 30%)",
        min_spend_ratio: 0.25,
        rates: { credit: 0.15, debit: 0.30, cash_receipt: 0.30, culture: 0.30, market: 0.40, transit: 0.30 },
        culture_salary_cap: 70000000,
        basic_limits: {
          salary_threshold: 70000000,
          under_or_equal: { base: 3000000, child_1_bonus: 500000, child_2_plus_bonus: 1000000, extra_limit: 3000000 },
          over: { base: 2500000, child_1_bonus: 250000, child_2_plus_bonus: 500000, extra_limit: 2000000 }
        },
        local_tax_multiplier: 1.1,
        income_tax_brackets: cloneB(),
        changelog: [{ at: "2027-01-01", version: "2027.1", note: "2027년 일몰 가정 프리셋 (대중교통 40%→30%)" }]
      }
    };
  }

  const SALARY_TABLE_PRESETS = [
    [30000000, "3,000만원"],
    [50000000, "5,000만원"],
    [60000000, "6,000만원"],
    [70000000, "7,000만원"],
    [85000000, "8,500만원"],
    [100000000, "1억원"],
    [120000000, "1.2억원"],
    [150000000, "1.5억원"]
  ];

  function deepClone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function createEmptyStore() {
    return {
      transactions: [],
      settings: Object.assign({}, DEFAULT_SETTINGS),
      tax_policies: buildBuiltinPolicies(),
      meta: {
        categories: DEFAULT_CATEGORIES.slice(),
        card_companies: DEFAULT_CARD_COMPANIES.slice(),
        sample_sms: deepClone(DEFAULT_SAMPLE_SMS),
        webhook_url_local: "",
        demo_mode: false
      },
      outbox: [],
      last_synced_at: null
    };
  }

  let memStore = null;

  function loadStore() {
    if (memStore) return memStore;
    const base = createEmptyStore();
    try {
      if (typeof localStorage !== "undefined") {
        const raw = localStorage.getItem(STORAGE_KEY);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed && typeof parsed === "object") {
            if (Array.isArray(parsed.transactions)) base.transactions = parsed.transactions;
            if (parsed.settings && typeof parsed.settings === "object") {
              base.settings = Object.assign({}, base.settings, parsed.settings);
            }
            if (parsed.tax_policies && typeof parsed.tax_policies === "object") {
              base.tax_policies = Object.assign({}, base.tax_policies, parsed.tax_policies);
            }
            if (parsed.meta && typeof parsed.meta === "object") {
              base.meta = Object.assign({}, base.meta, parsed.meta);
            }
            if (Array.isArray(parsed.outbox)) base.outbox = parsed.outbox;
            if (parsed.last_synced_at) base.last_synced_at = parsed.last_synced_at;
          }
        }
      }
    } catch (_) {}
    memStore = base;
    return memStore;
  }

  function persistStore() {
    const s = loadStore();
    try {
      if (typeof localStorage !== "undefined") {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(s));
      }
    } catch (_) {}
  }

  function genClientId(prefix) {
    return `${prefix || "op"}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
  }

  function pad2(n) {
    return String(n).padStart(2, "0");
  }

  function nowIso() {
    const d = new Date();
    return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
  }

  function saveSnapshot(patch) {
    const s = loadStore();
    if (!patch || typeof patch !== "object") return;
    if (Array.isArray(patch.transactions)) {
      // Preserve any locally-created negative-ID transactions not yet synced
      const pendingLocalIds = new Set(
        s.outbox
          .filter((o) => o.op === "create_tx" || o.op === "sms")
          .map((o) => o.local_id)
          .filter((id) => id !== undefined && id !== null)
      );
      const pendingLocalRows = s.transactions.filter((t) => pendingLocalIds.has(t.id));
      s.transactions = pendingLocalRows.concat(patch.transactions);
    }
    if (patch.settings && typeof patch.settings === "object") {
      s.settings = Object.assign({}, s.settings, patch.settings);
    }
    if (patch.tax_policies && typeof patch.tax_policies === "object") {
      s.tax_policies = Object.assign({}, s.tax_policies, patch.tax_policies);
    }
    if (patch.meta && typeof patch.meta === "object") {
      s.meta = Object.assign({}, s.meta, patch.meta);
    }
    if (patch.last_synced_at !== undefined) {
      s.last_synced_at = patch.last_synced_at;
    }
    persistStore();
  }

  function getSettings() {
    return Object.assign({}, loadStore().settings);
  }

  function getOutbox() {
    return loadStore().outbox.slice();
  }

  function getLastSyncedAt() {
    return loadStore().last_synced_at;
  }

  function getMeta() {
    const s = loadStore();
    const yearsSet = new Set();
    let demoCount = 0;
    s.transactions.forEach((t) => {
      const y = Number(String(t.tx_datetime || "").slice(0, 4));
      if (y >= 2000) yearsSet.add(y);
      if (t.is_demo) demoCount += 1;
    });
    const curY = new Date().getFullYear();
    yearsSet.add(curY);
    const availableYears = Array.from(yearsSet).sort((a, b) => a - b);
    return {
      categories: s.meta.categories && s.meta.categories.length ? s.meta.categories : DEFAULT_CATEGORIES.slice(),
      card_companies: s.meta.card_companies && s.meta.card_companies.length ? s.meta.card_companies : DEFAULT_CARD_COMPANIES.slice(),
      available_years: availableYears,
      webhook_url_local: s.meta.webhook_url_local || (typeof location !== "undefined" ? `${location.origin}/api/sms` : "http://localhost:8080/api/sms"),
      webhook_token: s.settings.webhook_token || "",
      require_token: Boolean(s.settings.require_token),
      monthly_budget: Number(s.settings.monthly_budget || 0),
      demo_mode: demoCount > 0,
      demo_count: demoCount,
      total_count: s.transactions.length,
      sample_sms: s.meta.sample_sms && s.meta.sample_sms.length ? s.meta.sample_sms : deepClone(DEFAULT_SAMPLE_SMS)
    };
  }

  function getPoliciesResponse() {
    const s = loadStore();
    const years = Object.keys(s.tax_policies)
      .map(Number)
      .filter((n) => !Number.isNaN(n))
      .sort((a, b) => a - b);
    return {
      policies: deepClone(s.tax_policies),
      policy_feed_url: s.settings.policy_feed_url || "",
      available_years: years
    };
  }

  function getPolicy(year) {
    const s = loadStore();
    const yKey = String(year);
    if (s.tax_policies[yKey]) return deepClone(s.tax_policies[yKey]);
    const builtins = buildBuiltinPolicies();
    if (builtins[yKey]) return deepClone(builtins[yKey]);
    const fallback = deepClone(s.tax_policies["2026"] || builtins["2026"]);
    fallback.year = Number(year);
    return fallback;
  }

  /* ========================================================================
     1. MIRROR ANALYTICS SUMMARY ENGINE
     ======================================================================== */
  function calcPct(current, baseline) {
    if (baseline === 0) return current === 0 ? 0.0 : null;
    return Number((((current - baseline) / Math.abs(baseline)) * 100.0).toFixed(1));
  }

  function sharePct(part, whole) {
    if (whole <= 0 || part <= 0) return 0.0;
    return Number(((part / whole) * 100.0).toFixed(1));
  }

  function parseYmd(txDatetime) {
    if (!txDatetime || txDatetime.length < 10) return null;
    const y = Number(txDatetime.slice(0, 4));
    const m = Number(txDatetime.slice(5, 7));
    const d = Number(txDatetime.slice(8, 10));
    if (Number.isNaN(y) || Number.isNaN(m) || Number.isNaN(d)) return null;
    return [y, m, d];
  }

  function daysInMonth(year, month) {
    return new Date(year, month, 0).getDate();
  }

  function prevYearMonth(y, m) {
    return m === 1 ? [y - 1, 12] : [y, m - 1];
  }

  function prevYearQuarter(y, q) {
    return q === 1 ? [y - 1, 4] : [y, q - 1];
  }

  function buildBreakdowns(rows) {
    const cardTotals = {};
    const cardCounts = {};
    const catTotals = {};
    const catCounts = {};
    const merchTotals = {};
    const merchCounts = {};

    rows.forEach((r) => {
      const amt = Math.round(Number(r.amount) || 0);
      const isApp = r.tx_type !== "cancel";
      const card = r.card_company || "기타";
      const cat = r.category || "기타";
      const merch = r.merchant || "알 수 없음";

      cardTotals[card] = (cardTotals[card] || 0) + amt;
      catTotals[cat] = (catTotals[cat] || 0) + amt;
      merchTotals[merch] = (merchTotals[merch] || 0) + amt;

      if (isApp) {
        cardCounts[card] = (cardCounts[card] || 0) + 1;
        catCounts[cat] = (catCounts[cat] || 0) + 1;
        merchCounts[merch] = (merchCounts[merch] || 0) + 1;
      }
    });

    const cardPosSum = Object.values(cardTotals).reduce((a, v) => a + (v > 0 ? v : 0), 0);
    const by_card = Object.entries(cardTotals)
      .filter(([k, total]) => total !== 0 || (cardCounts[k] || 0) > 0)
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .map(([card_company, total]) => ({
        card_company,
        total,
        count: cardCounts[card_company] || 0,
        pct: sharePct(total, cardPosSum)
      }));

    const catPosSum = Object.values(catTotals).reduce((a, v) => a + (v > 0 ? v : 0), 0);
    const by_category = Object.entries(catTotals)
      .filter(([k, total]) => total !== 0 || (catCounts[k] || 0) > 0)
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .map(([category, total]) => ({
        category,
        total,
        count: catCounts[category] || 0,
        pct: sharePct(total, catPosSum)
      }));

    const top_merchants = Object.entries(merchTotals)
      .filter(([, total]) => total > 0)
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, 5)
      .map(([merchant, total]) => ({
        merchant,
        total,
        count: merchCounts[merchant] || 0
      }));

    return { by_card, by_category, top_merchants };
  }

  function computeAnalyticsSummary(year, month, quarter, card = "") {
    const today = new Date();
    const selYear = year !== undefined && year !== null ? Number(year) : today.getFullYear();
    const selMonth = Math.max(1, Math.min(12, month !== undefined && month !== null ? Number(month) : today.getMonth() + 1));
    const selQuarter =
      quarter !== undefined && quarter !== null
        ? Math.max(1, Math.min(4, Number(quarter)))
        : Math.floor((selMonth - 1) / 3) + 1;

    const s = loadStore();
    const budget = Number(s.settings.monthly_budget || 0);
    const cardFilter = card ? String(card).trim() : "";
    const rows = cardFilter
      ? (s.transactions || []).filter((r) => (r.card_company || "") === cardFilter)
      : (s.transactions || []);

    const ymRows = {};
    const yqRows = {};
    const yRows = {};
    const ymdTotals = {};
    const ymTotals = {};
    const ymCounts = {};
    const yqTotals = {};
    const yqCounts = {};
    const yTotals = {};
    const yCounts = {};

    rows.forEach((r) => {
      const ymd = parseYmd(r.tx_datetime);
      if (!ymd) return;
      const [ry, rm, rd] = ymd;
      const rq = Math.floor((rm - 1) / 3) + 1;
      const amt = Math.round(Number(r.amount) || 0);
      const isApp = r.tx_type !== "cancel";

      const ymK = `${ry}-${rm}`;
      const yqK = `${ry}-Q${rq}`;
      const ymdK = `${ry}-${rm}-${rd}`;

      (ymRows[ymK] || (ymRows[ymK] = [])).push(r);
      (yqRows[yqK] || (yqRows[yqK] = [])).push(r);
      (yRows[ry] || (yRows[ry] = [])).push(r);

      ymdTotals[ymdK] = (ymdTotals[ymdK] || 0) + amt;
      ymTotals[ymK] = (ymTotals[ymK] || 0) + amt;
      yqTotals[yqK] = (yqTotals[yqK] || 0) + amt;
      yTotals[ry] = (yTotals[ry] || 0) + amt;

      if (isApp) {
        ymCounts[ymK] = (ymCounts[ymK] || 0) + 1;
        yqCounts[yqK] = (yqCounts[yqK] || 0) + 1;
        yCounts[ry] = (yCounts[ry] || 0) + 1;
      }
    });

    // Monthly
    const curYmK = `${selYear}-${selMonth}`;
    const curMRows = ymRows[curYmK] || [];
    const mTotal = ymTotals[curYmK] || 0;
    const mCount = ymCounts[curYmK] || 0;
    const mCancelCount = curMRows.filter((r) => r.tx_type === "cancel").length;
    const mCancelTotal = curMRows
      .filter((r) => r.tx_type === "cancel")
      .reduce((acc, r) => acc + Math.abs(Math.round(Number(r.raw_amount ?? r.amount) || 0)), 0);

    const [pmY, pmM] = prevYearMonth(selYear, selMonth);
    const prevMonthTotal = ymTotals[`${pmY}-${pmM}`] || 0;
    const prevMonthDiff = mTotal - prevMonthTotal;
    const prevMonthPct = calcPct(mTotal, prevMonthTotal);

    const prevYSameMTotal = ymTotals[`${selYear - 1}-${selMonth}`] || 0;
    const prevYSameMDiff = mTotal - prevYSameMTotal;
    const prevYSameMPct = calcPct(mTotal, prevYSameMTotal);

    const dim = daysInMonth(selYear, selMonth);
    let dailyAvg = 0;
    let projectedTotal = mTotal;
    if (selYear === today.getFullYear() && selMonth === today.getMonth() + 1) {
      const elapsed = Math.max(1, today.getDate());
      dailyAvg = mTotal !== 0 ? Math.round(mTotal / elapsed) : 0;
      projectedTotal = mTotal !== 0 ? Math.round((mTotal / elapsed) * dim) : 0;
    } else {
      dailyAvg = mTotal !== 0 ? Math.round(mTotal / dim) : 0;
      projectedTotal = mTotal;
    }

    const budgetPct = budget > 0 ? Number(((mTotal / budget) * 100.0).toFixed(1)) : null;

    const dailySeries = [];
    let curCum = 0;
    let prevCum = 0;
    for (let day = 1; day <= dim; day++) {
      const curD = ymdTotals[`${selYear}-${selMonth}-${day}`] || 0;
      const prevD = ymdTotals[`${pmY}-${pmM}-${day}`] || 0;
      curCum += curD;
      prevCum += prevD;
      dailySeries.push({ day, current: curD, current_cum: curCum, prev: prevD, prev_cum: prevCum });
    }

    const recent6 = [];
    let ry = selYear;
    let rm = selMonth;
    for (let i = 0; i < 6; i++) {
      recent6.push({
        year: ry,
        month: rm,
        label: `${rm}월`,
        total: ymTotals[`${ry}-${rm}`] || 0,
        count: ymCounts[`${ry}-${rm}`] || 0
      });
      [ry, rm] = prevYearMonth(ry, rm);
    }
    recent6.reverse();

    const mBd = buildBreakdowns(curMRows);

    // Quarterly
    const curYqK = `${selYear}-Q${selQuarter}`;
    const curQRows = yqRows[curYqK] || [];
    const qTotal = yqTotals[curYqK] || 0;
    const qCount = yqCounts[curYqK] || 0;
    const qMonthlyAvg = qTotal !== 0 ? Math.round(qTotal / 3) : 0;

    const [pqY, pqQ] = prevYearQuarter(selYear, selQuarter);
    const prevQTotal = yqTotals[`${pqY}-Q${pqQ}`] || 0;
    const prevQDiff = qTotal - prevQTotal;
    const prevQPct = calcPct(qTotal, prevQTotal);

    const prevYSameQTotal = yqTotals[`${selYear - 1}-Q${selQuarter}`] || 0;
    const prevYSameQDiff = qTotal - prevYSameQTotal;
    const prevYSameQPct = calcPct(qTotal, prevYSameQTotal);

    const quartersComp = [];
    for (let q = 1; q <= 4; q++) {
      const curV = yqTotals[`${selYear}-Q${q}`] || 0;
      const prevV = yqTotals[`${selYear - 1}-Q${q}`] || 0;
      quartersComp.push({
        quarter: q,
        label: `${q}분기`,
        current_year: curV,
        prev_year: prevV,
        diff_pct: calcPct(curV, prevV),
        count: yqCounts[`${selYear}-Q${q}`] || 0
      });
    }

    const qStart = (selQuarter - 1) * 3 + 1;
    const monthsInQuarter = [];
    for (let m = qStart; m < qStart + 3; m++) {
      monthsInQuarter.push({
        month: m,
        label: `${m}월`,
        total: ymTotals[`${selYear}-${m}`] || 0,
        prev_year_total: ymTotals[`${selYear - 1}-${m}`] || 0,
        count: ymCounts[`${selYear}-${m}`] || 0
      });
    }
    const qBd = buildBreakdowns(curQRows);

    // Yearly
    const curYRows = yRows[selYear] || [];
    const yTotal = yTotals[selYear] || 0;
    const yCount = yCounts[selYear] || 0;
    const activeMonths = selYear === today.getFullYear() ? Math.max(1, today.getMonth() + 1) : 12;
    const yMonthlyAvg = yTotal !== 0 ? Math.round(yTotal / activeMonths) : 0;

    const prevYTotal = yTotals[selYear - 1] || 0;
    const prevYDiff = yTotal - prevYTotal;
    const prevYPct = calcPct(yTotal, prevYTotal);

    const monthlyComp = [];
    for (let m = 1; m <= 12; m++) {
      monthlyComp.push({
        month: m,
        label: `${m}월`,
        current_year: ymTotals[`${selYear}-${m}`] || 0,
        prev_year: ymTotals[`${selYear - 1}-${m}`] || 0,
        count: ymCounts[`${selYear}-${m}`] || 0
      });
    }

    const allYearsSet = new Set(Object.keys(yTotals).map(Number));
    allYearsSet.add(selYear);
    const yearlyTotals = Array.from(allYearsSet)
      .sort((a, b) => a - b)
      .map((y) => ({
        year: y,
        total: yTotals[y] || 0,
        count: yCounts[y] || 0
      }));
    const yBd = buildBreakdowns(curYRows);

    function computeEeumSummary(sliceRows, totalVal) {
      let eTotal = 0;
      let eCount = 0;
      (sliceRows || []).forEach((r) => {
        if (r.card_company === "인천e음") {
          eTotal += Math.round(Number(r.amount) || 0);
          if (r.tx_type !== "cancel") eCount += 1;
        }
      });
      const pct = totalVal > 0 ? Number(((eTotal / totalVal) * 100.0).toFixed(1)) : 0.0;
      return {
        total: eTotal,
        count: eCount,
        pct,
        other_cards_total: totalVal - eTotal
      };
    }

    return {
      period: { year: selYear, month: selMonth, quarter: selQuarter },
      monthly: {
        total: mTotal,
        count: mCount,
        cancel_count: mCancelCount,
        cancel_total: mCancelTotal,
        prev_month_total: prevMonthTotal,
        prev_month_diff: prevMonthDiff,
        prev_month_pct: prevMonthPct,
        prev_year_same_month_total: prevYSameMTotal,
        prev_year_same_month_diff: prevYSameMDiff,
        prev_year_same_month_pct: prevYSameMPct,
        daily_average: dailyAvg,
        projected_total: projectedTotal,
        budget,
        budget_pct: budgetPct,
        daily_series: dailySeries,
        recent_6_months: recent6,
        by_card: mBd.by_card,
        by_category: mBd.by_category,
        top_merchants: mBd.top_merchants,
        eeum_summary: computeEeumSummary(curMRows, mTotal)
      },
      quarterly: {
        quarter: selQuarter,
        total: qTotal,
        count: qCount,
        monthly_avg: qMonthlyAvg,
        prev_quarter_total: prevQTotal,
        prev_quarter_diff: prevQDiff,
        prev_quarter_pct: prevQPct,
        prev_year_same_quarter_total: prevYSameQTotal,
        prev_year_same_quarter_diff: prevYSameQDiff,
        prev_year_same_quarter_pct: prevYSameQPct,
        quarters_comparison: quartersComp,
        months_in_quarter: monthsInQuarter,
        by_card: qBd.by_card,
        by_category: qBd.by_category,
        top_merchants: qBd.top_merchants,
        eeum_summary: computeEeumSummary(curQRows, qTotal)
      },
      yearly: {
        year: selYear,
        total: yTotal,
        count: yCount,
        monthly_avg: yMonthlyAvg,
        prev_year_total: prevYTotal,
        prev_year_diff: prevYDiff,
        prev_year_pct: prevYPct,
        monthly_comparison: monthlyComp,
        yearly_totals: yearlyTotals,
        by_card: yBd.by_card,
        by_category: yBd.by_category,
        top_merchants: yBd.top_merchants,
        eeum_summary: computeEeumSummary(curYRows, yTotal)
      }
    };
  }

  /* ========================================================================
     2. MIRROR TRANSACTIONS LIST FILTERING
     ======================================================================== */
  function listTransactions(params = {}) {
    const s = loadStore();
    const year = params.year ? Number(params.year) : null;
    const month = params.month ? Number(params.month) : null;
    const quarter = params.quarter ? Number(params.quarter) : null;
    const dateFrom = params.date_from ? String(params.date_from).trim().slice(0, 10) : "";
    const dateTo = params.date_to ? String(params.date_to).trim().slice(0, 10) : "";
    const card = params.card ? String(params.card).trim() : "";
    const category = params.category ? String(params.category).trim() : "";
    const paymentMethod = params.payment_method ? String(params.payment_method).trim() : "";
    const q = params.q ? String(params.q).trim().toLowerCase() : "";
    const limit = params.limit !== undefined ? Number(params.limit) : 100;
    const offset = params.offset !== undefined ? Number(params.offset) : 0;

    const filtered = s.transactions
      .filter((tx) => {
        const ymdStr = String(tx.tx_datetime || "").slice(0, 10);
        const ymd = parseYmd(tx.tx_datetime);
        if (dateFrom && (!ymdStr || ymdStr < dateFrom)) return false;
        if (dateTo && (!ymdStr || ymdStr > dateTo)) return false;
        if (year && (!ymd || ymd[0] !== year)) return false;
        if (month && (!ymd || ymd[1] !== month)) return false;
        if (quarter && (!ymd || Math.floor((ymd[1] - 1) / 3) + 1 !== quarter)) return false;
        if (card && tx.card_company !== card) return false;
        if (category && tx.category !== category) return false;
        if (paymentMethod && (tx.payment_method || "credit") !== paymentMethod) return false;
        if (q) {
          const hay = `${tx.merchant || ""} ${tx.card_company || ""} ${tx.memo || ""} ${tx.category || ""}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => {
        const dtCmp = String(b.tx_datetime || "").localeCompare(String(a.tx_datetime || ""));
        if (dtCmp !== 0) return dtCmp;
        return Number(b.id || 0) - Number(a.id || 0);
      });

    const sum_amount = filtered.reduce((acc, t) => acc + Math.round(Number(t.amount) || 0), 0);
    return {
      items: filtered.slice(offset, offset + limit).map((t) => Object.assign({}, t)),
      total: filtered.length,
      sum_amount
    };
  }

  /* ========================================================================
     3. LIGHTWEIGHT KOREAN CARD SMS PARSER (OFFLINE FALLBACK)
     ======================================================================== */
  const SENDER_ISSUER_MAP = {
    "15447200": "신한카드",
    "15447000": "신한카드",
    "15888700": "삼성카드",
    "15888900": "삼성카드",
    "15776200": "현대카드",
    "15881688": "KB국민카드",
    "16449999": "KB국민카드",
    "15889955": "우리카드",
    "18001111": "하나카드",
    "15888100": "롯데카드",
    "16444000": "NH농협카드",
    "15884000": "BC카드",
    "15993333": "카카오뱅크",
    "16617654": "토스뱅크",
    "15662566": "IBK기업은행",
    "15661000": "씨티카드"
  };

  function classifyCategoryLocal(merchant, amount = null) {
    const m = String(merchant || "").toLowerCase();
    const absAmt = amount !== null && amount !== undefined ? Math.abs(Math.round(Number(amount) || 0)) : null;

    // Consensus amount_rules
    if (absAmt !== null) {
      if (absAmt >= 500000 && /현대해상화재보험|axa손해보험|메리츠화재/.test(m)) return "교통/차량";
      if ((absAmt === 4990 || absAmt === 7890) && /쿠팡\(쿠페이\)/.test(m)) return "구독";
    }

    // Specific overrides before broader keywords (e.g. 파리바게트(길병원점) -> 식비, 코레일유통 -> 식비)
    if (/파리바게뜨|파리바게트|써브웨이|코레일유통|스토리웨이/.test(m)) return "식비";
    if (/선물하기_카카오페이|카카오선물|카카오\(상품권\)|꽃물상|꽃과당|베네치아스튜디오|법원행정처|대법원|공공기관_fiserv|공공기관_kpn|경조사|축의금|부조금/.test(m)) return "경조사/선물";
    if (/관리비|도시가스|한국전력|수도요금|sk텔레콤|skt|케이티|\bkt\b|lg유플러스|lgu\+|통신요금|휴대폰요금|인터넷요금|쿠쿠홈시스|lg전자\s*(?:렌탈|구독료)|지오바스/.test(m)) return "주거/통신";
    if (/넷플릭스|netflix|유튜브|youtube|디즈니|disney|티빙|웨이브|왓챠|스포티파이|멜론|지니뮤직|쿠팡와우|로켓와우|네이버플러스|스마일클럽|gamsgo|chatgpt|openai|claude|anthropic|adobe|어도비|apple\.com\/bill|icloud|구글원|google\s*one|노션|밀리의서재|리디셀렉트|oracle|자동결제/.test(m)) return "구독";
    if (/손해보험|화재보험|생명보험|현대해상|삼성화재|db손해보험|메리츠화재|교원라이프|대명스테이션|axa\s*general\s*insurance|카드사용알림/.test(m)) return "보험/금융";
    if (/이니시스_취급수수료|vietjet|비엣젯|parata\s*air|대한항공|아시아나|진에어|제주항공|야놀자|여기어때|호텔|리조트|엘케이매니지먼트|에어비앤비|아고다|면세점|여행|외교부|cgv|롯데시네마|메가박스|씨제이올리브네트웍스|교보문고|예스24|알라딘|영풍문고|인터파크|한국민속촌|조원관광진흥|캘리클럽|에버랜드|공연|박물관|미술관|스팀|닌텐도|넥슨/.test(m)) return "여가/여행";
    if (/티머니|교통카드|후불교통|코레일|srt|지하철|버스|카카오t|우버|타다|grab|택시|주유|칼텍스|sk에너지|에쓰오일|s-oil|현대오일뱅크|서서울선학현대|하이패스|주차|인천국제공항공사|세외수입|강릉시청|공공서비스_모빌|플레이스월드|해명산업|정비|세차|소인카|오토오아시스|스피드메이트/.test(m)) return "교통/차량";
    if (/병원|의원|치과|약국|한의원|클리닉|안과|피부과|내과|정형외과|건강검진|영양제|헬스|필라테스|요가|피트니스|수영장|스포애니|체육시설|동물병원/.test(m)) return "의료/건강";
    if (/스타벅스|에스씨케이|투썸|메가커피|이디야|컴포즈|빽다방|할리스|카페|커피|뚜레쥬르|배스킨|설빙|공차|주식회사이학|이학갈비|쉐도우컴퍼니|죠죠|세교푸드|배달의민족|배민|쿠팡이츠|요기요|맥도날드|버거킹|롯데리아|김밥|식당|치킨|피자|족발|국밥|초밥|삼겹살|라멘|돈까스|빈대떡|분식|한식|gs25|cu|세븐일레븐|이마트24|이마트|홈플러스|롯데마트|트레이더스|코스트코|하나로마트|gs더프레시|마켓컬리|시장/.test(m)) return "식비";
    if (/다이소|올리브영|우정사업본부|우체국|남영판지|세탁|쿠팡|네이버|g마켓|gmarket|지마켓|스마일페이|gsshop|gs\s*shop|11번가|십일번가|홈쇼핑|쇼핑엔티|cj온스타일|롯데쇼핑|백화점|아울렛|서부티엔디|인터넷상거래|카카오_카카오페이|무신사|유니클로|자라|에이블리|윈썸|비알케이컴퍼니|솔드아웃|미용실|강아지왈츠|이케아|한샘|오늘의집|버킷플레이스|모던하우스|엠에이치앤코|애플스토어|앙츠|삼성전자서비스|엠포피|쿠쿠\s*연수점|기프트펫|펫츠플레이트|건강한\s*펫|펫월드|펫글로비즈|니즈더펫|오앤권|디팡|브릿지앤컴퍼니|빛돌커뮤니케이션|옥션|ssg/.test(m)) return "쇼핑/생활";
    return "기타";
  }

  function detectPaymentMethodLocal(text, cardCompany) {
    const t = String(text || "");
    if (/현금영수증/.test(t)) return "cash_receipt";
    if (/신용/.test(t)) return "credit";
    if (/(체크카드|직불|선불|(?<!체크인|체크아웃)체크(?!인|아웃))/.test(t)) return "debit";
    if (cardCompany === "카카오뱅크" || cardCompany === "토스뱅크" || cardCompany === "인천e음") return "debit";
    if (/인천e음|인천이음|이음카드|코나카드|코나아이|e음카드/i.test(t)) return "debit";
    return "credit";
  }

  function classifyTaxSpecialLocal(merchant) {
    const m = String(merchant || "");
    if (/티머니|교통카드|후불교통|코레일|SRT|지하철|버스|서울교통공사|철도/i.test(m) && !/택시|카카오T|주유|하이패스|주차/i.test(m)) {
      return "transit";
    }
    if (/전통시장|재래시장|광장시장|망원시장|남대문시장|통인시장|온누리/.test(m) && !/온누리약국/.test(m)) {
      return "market";
    }
    if (/교보문고|예스24|알라딘|영풍문고|CGV|롯데시네마|메가박스|인터파크|박물관|미술관|공연|헬스|필라테스|수영장|스포애니|체육시설/i.test(m)) {
      return "culture";
    }
    return "none";
  }

  function simpleHash(str) {
    let h1 = 0xdeadbeef;
    let h2 = 0x41c6ce57;
    for (let i = 0; i < str.length; i++) {
      const ch = str.charCodeAt(i);
      h1 = Math.imul(h1 ^ ch, 2654435761);
      h2 = Math.imul(h2 ^ ch, 1597334677);
    }
    h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
    h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
    return ("00000000" + (h2 >>> 0).toString(16)).slice(-8) + ("00000000" + (h1 >>> 0).toString(16)).slice(-8);
  }

  function parseCardSmsLocal(text, sender = "", receivedAt = null) {
    const raw = String(text || "").trim();
    const baseFail = (error) => ({
      parsed: false,
      card_company: "기타카드",
      card_last4: null,
      amount: 0,
      raw_amount: 0,
      currency: "KRW",
      merchant: "",
      category: "기타",
      tx_type: "approval",
      installment_months: 0,
      accumulated_amount: null,
      tx_datetime: nowIso(),
      raw_sms: raw,
      sender: String(sender || ""),
      dedup_hash: "",
      payment_method: detectPaymentMethodLocal(raw, ""),
      tax_special_type: "none",
      memo: "",
      confidence: 0,
      error
    });

    if (!raw || /승인거절|한도초과|인증번호|OTP|광고|무료거부/i.test(raw)) {
      return baseFail("카드 승인 문자가 아닙니다.");
    }
    if (/(?:자동충전|계좌충전|잔액충전|충전완료|캐시백\s*(?:적립|지급)|인센티브\s*지급)/.test(raw) && !/(?:결제|승인)/.test(raw)) {
      return baseFail("충전·적립 안내 문자는 지출 내역에서 제외됩니다.");
    }

    // Detect card issuer
    const issuerRules = [
      [/인천e음|인천이음|이음카드|코나카드|코나아이|e음카드/i, "인천e음"],
      [/신한/, "신한카드"],
      [/삼성/, "삼성카드"],
      [/현대/, "현대카드"],
      [/KB|국민/i, "KB국민카드"],
      [/우리/, "우리카드"],
      [/하나/, "하나카드"],
      [/롯데/, "롯데카드"],
      [/NH|농협/i, "NH농협카드"],
      [/BC|비씨/i, "BC카드"],
      [/카카오뱅크|카뱅/, "카카오뱅크"],
      [/토스뱅크|토스/, "토스뱅크"],
      [/IBK|기업은행/i, "IBK기업은행"],
      [/씨티|citi/i, "씨티카드"]
    ];
    let cardCompany = "";
    for (const [re, name] of issuerRules) {
      if (re.test(raw)) {
        cardCompany = name;
        break;
      }
    }
    if (!cardCompany) {
      const digits = String(sender || "").replace(/\D/g, "");
      if (SENDER_ISSUER_MAP[digits]) cardCompany = SENDER_ISSUER_MAP[digits];
    }
    if (!cardCompany) cardCompany = "기타카드";

    // Extract accumulated amount first so we don't confuse it with tx amount
    let accumulatedAmount = null;
    const accMatch = raw.match(/(?:누적|잔액)\s*([\d,]+)\s*원/);
    if (accMatch) {
      accumulatedAmount = Number(accMatch[1].replace(/,/g, "")) || null;
    }
    const strippedForAmt = raw
      .replace(/(?:누적|잔액)\s*[\d,]+\s*원/g, "")
      .replace(/캐시백\s*(?:적립|지급)\s*[\d,]+\s*원/g, "")
      .replace(/캐시백\s*[\d,]+\s*원\s*적립/g, "");

    const amtMatch = strippedForAmt.match(/(-?[\d,]+)\s*원/);
    if (!amtMatch) {
      return baseFail("결제 금액을 찾지 못했습니다.");
    }
    const signedRaw = Number(amtMatch[1].replace(/,/g, ""));
    let rawAmount = Math.abs(signedRaw);
    if (!rawAmount || Number.isNaN(rawAmount)) {
      return baseFail("올바른 금액 형식이 아닙니다.");
    }

    let memo = "";
    if (cardCompany === "인천e음") {
      const prepaidMatch = raw.match(/충전금\s*([\d,]+)\s*원/);
      const cbUseMatch = raw.match(/(?:캐시백\s*(?:사용|결제)|포인트\s*사용)\s*([\d,]+)\s*원/);
      if (prepaidMatch) {
        const prepaid = Number(prepaidMatch[1].replace(/,/g, "")) || 0;
        if (prepaid > 0 && prepaid < rawAmount) {
          memo = `인천e음 · 캐시백 ${(rawAmount - prepaid).toLocaleString("ko-KR")}원 차감 (총 ${rawAmount.toLocaleString("ko-KR")}원)`;
          rawAmount = prepaid;
        }
      } else if (cbUseMatch) {
        const cbUsed = Number(cbUseMatch[1].replace(/,/g, "")) || 0;
        if (cbUsed > 0 && cbUsed < rawAmount) {
          memo = `인천e음 · 캐시백 ${cbUsed.toLocaleString("ko-KR")}원 차감 (총 ${rawAmount.toLocaleString("ko-KR")}원)`;
          rawAmount = rawAmount - cbUsed;
        }
      }
    }

    const isCancel = /취소/.test(raw) || signedRaw < 0;
    const txType = isCancel ? "cancel" : "approval";
    const amount = isCancel ? -rawAmount : rawAmount;

    // Installments
    let installmentMonths = 0;
    const instMatch = raw.match(/(\d{1,2})\s*개월/);
    if (instMatch) installmentMonths = Number(instMatch[1]) || 0;

    // Card last4
    let cardLast4 = null;
    const last4Match = raw.match(/\(([0-9*]{4})\)/);
    if (last4Match) cardLast4 = last4Match[1];

    // Date/Time
    const refDate = receivedAt ? new Date(receivedAt) : new Date();
    let txDatetime = nowIso();
    const dtMatch = raw.match(/(?:(\d{4})[./-])?(\d{1,2})[./-](\d{1,2})\s+(\d{1,2}):(\d{2})/);
    if (dtMatch) {
      const y = dtMatch[1] ? Number(dtMatch[1]) : refDate.getFullYear();
      const m = Number(dtMatch[2]);
      const d = Number(dtMatch[3]);
      const hh = Number(dtMatch[4]);
      const mm = Number(dtMatch[5]);
      txDatetime = `${y}-${pad2(m)}-${pad2(d)}T${pad2(hh)}:${pad2(mm)}:00`;
    }

    // Merchant extraction (pick most merchant-like line or trailing token)
    const lines = raw
      .split(/\r?\n/)
      .map((l) => l.replace(/\[Web발신\]/g, "").trim())
      .filter(Boolean);
    let merchant = "";
    for (let i = lines.length - 1; i >= 0; i--) {
      const line = lines[i];
      if (/^(누적|잔액|일시불|\d+개월|승인|취소)/.test(line)) continue;
      if (/^[\d,*]+원(\s*(일시불|\d+개월\S*))?$/.test(line)) continue;
      if (/^\d{1,2}[./-]\d{1,2}\s+\d{1,2}:\d{2}$/.test(line)) continue;
      if (/^[0-9*]{4}$/.test(line)) continue;
      if (/(카드|은행|현금영수증).*(승인|취소)/.test(line) && lines.length > 1) continue;
      const cleaned = line
        .replace(/-?[\d,]+\s*원/g, "")
        .replace(/일시불|\d+개월\S*/g, "")
        .replace(/(?:신한|삼성(?!전자|화재)|현대(?!해상|오일|백화점|홈쇼핑)|KB국민|국민|우리(?!홈쇼핑)|하나(?!로)|롯데(?!마트|시네마|홈쇼핑|쇼핑|리아)|NH농협|농협|BC|카카오뱅크|토스뱅크|IBK|씨티)(?:카드|체크)?(?:\([0-9*]+\))?/gi, "")
        .replace(/승인취소|승인|취소|국세청|현금영수증/g, "")
        .replace(/\d{1,2}[./-]\d{1,2}\s+\d{1,2}:\d{2}/g, "")
        .trim();
      if (cleaned) {
        merchant = cleaned;
        break;
      }
    }
    if (!merchant) merchant = "카드 가맹점";

    const category = classifyCategoryLocal(merchant, rawAmount);
    const paymentMethod = detectPaymentMethodLocal(raw, cardCompany);
    const taxSpecial = classifyTaxSpecialLocal(merchant);
    const dedupHash = simpleHash(`${cardCompany}|${rawAmount}|${txType}|${merchant}|${txDatetime.slice(0, 16)}`);

    return {
      parsed: true,
      card_company: cardCompany,
      card_last4: cardLast4,
      amount,
      raw_amount: rawAmount,
      currency: "KRW",
      merchant,
      category,
      tx_type: txType,
      installment_months: installmentMonths,
      accumulated_amount: accumulatedAmount,
      tx_datetime: txDatetime,
      raw_sms: raw,
      sender: String(sender || ""),
      dedup_hash: dedupHash,
      payment_method: paymentMethod,
      tax_special_type: taxSpecial,
      memo,
      confidence: 0.85,
      error: null
    };
  }

  /* ========================================================================
     4. MIRROR YEAR-END TAX DEDUCTION & NEXT-YEAR SIMULATOR
     ======================================================================== */
  function computeEarnedIncomeDeduction(salary) {
    const s = Math.max(0, Math.round(Number(salary) || 0));
    if (s <= 5000000) return Math.round(s * 0.7);
    if (s <= 15000000) return 3500000 + Math.round((s - 5000000) * 0.4);
    if (s <= 45000000) return 7500000 + Math.round((s - 15000000) * 0.15);
    if (s <= 100000000) return 12000000 + Math.round((s - 45000000) * 0.05);
    return Math.min(20000000, 14750000 + Math.round((s - 100000000) * 0.02));
  }

  function estimateTaxBracket(salary, childrenCount, policy) {
    const s = Math.max(0, Math.round(Number(salary) || 0));
    const kids = Math.max(0, Math.round(Number(childrenCount) || 0));
    const earned = computeEarnedIncomeDeduction(s);
    const personal = 1500000 * (1 + kids);
    const pension = Math.round(Math.min(s, 74040000) * 0.045);
    const healthAndEmp = Math.round(s * 0.049);
    const otherStd = Math.min(2500000, Math.round(s * 0.1));
    const taxable = Math.max(0, s - earned - personal - pension - healthAndEmp - otherStd);

    const brackets = (policy && policy.income_tax_brackets) || BASE_BRACKETS;
    const localMult = Number((policy && policy.local_tax_multiplier) || 1.1);
    let selected = brackets[brackets.length - 1];
    for (const br of brackets) {
      if (br.up_to === null || br.up_to === undefined || taxable <= Number(br.up_to)) {
        selected = br;
        break;
      }
    }
    const incomeTaxRate = Number((selected && selected.rate) || 0.15);
    const effectiveRate = Number((incomeTaxRate * localMult).toFixed(4));
    const label = (selected && selected.label) || `지방소득세 포함 ${(effectiveRate * 100).toFixed(1)}%`;

    return {
      earned_income_deduction: earned,
      estimated_taxable_income: taxable,
      income_tax_rate: incomeTaxRate,
      effective_rate: effectiveRate,
      bracket_label: label
    };
  }

  function resolveLimits(salary, childrenCount, policy) {
    const bl = policy.basic_limits;
    const tier = salary <= Number(bl.salary_threshold) ? bl.under_or_equal : bl.over;
    const kids = Math.max(0, Math.round(Number(childrenCount) || 0));
    const bonus = kids >= 2 ? Number(tier.child_2_plus_bonus || 0) : kids === 1 ? Number(tier.child_1_bonus || 0) : 0;
    return [Math.max(0, Number(tier.base || 0) + bonus), Math.max(0, Number(tier.extra_limit || 0))];
  }

  function runDeductionMath({ baseCredit, baseDebit, baseCash, eligCulture, eligMarket, eligTransit, thresholdAmount, basicLimit, extraLimit, rates }) {
    let rem = Math.max(0, thresholdAmount);
    const usedCredit = Math.min(rem, baseCredit);
    const creditExcess = baseCredit - usedCredit;
    rem -= usedCredit;

    const rDebit = Number(rates.debit);
    const rCash = Number(rates.cash_receipt);
    let debitExcess = 0;
    let cashExcess = 0;
    if (rDebit <= rCash) {
      const ud = Math.min(rem, baseDebit);
      debitExcess = baseDebit - ud;
      rem -= ud;
      const uc = Math.min(rem, baseCash);
      cashExcess = baseCash - uc;
      rem -= uc;
    } else {
      const uc = Math.min(rem, baseCash);
      cashExcess = baseCash - uc;
      rem -= uc;
      const ud = Math.min(rem, baseDebit);
      debitExcess = baseDebit - ud;
      rem -= ud;
    }

    const usedCulture = Math.min(rem, eligCulture);
    const cultureExcess = eligCulture - usedCulture;
    rem -= usedCulture;

    const usedMarket = Math.min(rem, eligMarket);
    const marketExcess = eligMarket - usedMarket;
    rem -= usedMarket;

    const usedTransit = Math.min(rem, eligTransit);
    const transitExcess = eligTransit - usedTransit;
    rem -= usedTransit;

    const creditDeduction = Math.round(creditExcess * Number(rates.credit));
    const debitAndCashExcess = debitExcess + cashExcess;
    const debitAndCashDeduction = Math.round(debitExcess * rDebit + cashExcess * rCash);

    const cultureDeduction = Math.round(cultureExcess * Number(rates.culture));
    const marketDeduction = Math.round(marketExcess * Number(rates.market));
    const transitDeduction = Math.round(transitExcess * Number(rates.transit));

    const basicRaw = creditDeduction + debitAndCashDeduction;
    const basicApplied = Math.min(basicRaw, basicLimit);
    const basicPct = basicLimit > 0 ? Number(((basicApplied / basicLimit) * 100.0).toFixed(1)) : 0.0;

    const extraRaw = cultureDeduction + marketDeduction + transitDeduction;
    const extraApplied = Math.min(extraRaw, extraLimit);
    const extraPct = extraLimit > 0 ? Number(((extraApplied / extraLimit) * 100.0).toFixed(1)) : 0.0;

    return {
      credit_excess: creditExcess,
      debit_and_cash_excess: debitAndCashExcess,
      credit_deduction: creditDeduction,
      debit_and_cash_deduction: debitAndCashDeduction,
      basic_raw: basicRaw,
      basic_limit: basicLimit,
      basic_applied: basicApplied,
      basic_pct: basicPct,
      extra_raw: extraRaw,
      extra_limit: extraLimit,
      extra_applied: extraApplied,
      extra_pct: extraPct,
      total_applied: basicApplied + extraApplied,
      max_possible_basic: basicLimit,
      max_possible_total: basicLimit + extraLimit
    };
  }

  function fmtKrwShort(amt) {
    const a = Math.max(0, Math.round(Number(amt) || 0));
    if (a >= 10000 && a % 10000 === 0) return `${(a / 10000).toLocaleString("ko-KR")}만원`;
    return `${a.toLocaleString("ko-KR")}원`;
  }

  function computeTaxCore(year, transactions, salary, childrenCount, cashReceiptExtra, policy) {
    const selYear = Number(year);
    const annualSalary = Math.max(0, Math.round(Number(salary) || 0));
    const kids = Math.max(0, Math.round(Number(childrenCount) || 0));
    const extraCash = Math.max(0, Math.round(Number(cashReceiptExtra) || 0));
    const minRatio = Number(policy.min_spend_ratio || 0.25);
    const cultureCap = Number(policy.culture_salary_cap || 70000000);
    const cultureEligible = annualSalary <= cultureCap;
    const rates = policy.rates;

    let pmCredit = 0;
    let pmDebit = 0;
    let pmCash = extraCash;
    let spTransit = 0;
    let spCulture = 0;
    let spMarket = 0;

    let baseCredit = 0;
    let baseDebit = 0;
    let baseCash = extraCash;
    let eligCulture = 0;
    let eligMarket = 0;
    let eligTransit = 0;

    const yearPrefix = String(selYear).padStart(4, "0");
    (transactions || []).forEach((tx) => {
      const dt = String(tx.tx_datetime || "");
      if (dt && !dt.startsWith(yearPrefix)) return;
      const amt = Math.round(Number(tx.amount) || 0);
      const pm = ["credit", "debit", "cash_receipt"].includes(tx.payment_method) ? tx.payment_method : "credit";
      const sp = ["none", "transit", "culture", "market"].includes(tx.tax_special_type) ? tx.tax_special_type : "none";

      if (pm === "credit") pmCredit += amt;
      else if (pm === "debit") pmDebit += amt;
      else pmCash += amt;

      if (sp === "transit") spTransit += amt;
      else if (sp === "culture") spCulture += amt;
      else if (sp === "market") spMarket += amt;

      if (sp === "transit") eligTransit += amt;
      else if (sp === "market") eligMarket += amt;
      else if (sp === "culture" && cultureEligible) eligCulture += amt;
      else if (pm === "credit") baseCredit += amt;
      else if (pm === "debit") baseDebit += amt;
      else baseCash += amt;
    });

    pmCredit = Math.max(0, pmCredit);
    pmDebit = Math.max(0, pmDebit);
    pmCash = Math.max(0, pmCash);
    spTransit = Math.max(0, spTransit);
    spCulture = Math.max(0, spCulture);
    spMarket = Math.max(0, spMarket);
    baseCredit = Math.max(0, baseCredit);
    baseDebit = Math.max(0, baseDebit);
    baseCash = Math.max(0, baseCash);
    eligCulture = Math.max(0, eligCulture);
    eligMarket = Math.max(0, eligMarket);
    eligTransit = Math.max(0, eligTransit);

    const debitAndCash = pmDebit + pmCash;
    const totalSpent = pmCredit + debitAndCash;
    const creditRatioPct = totalSpent > 0 ? Number(((pmCredit / totalSpent) * 100.0).toFixed(1)) : 0.0;
    const debitRatioPct = totalSpent > 0 ? Number(((debitAndCash / totalSpent) * 100.0).toFixed(1)) : 0.0;

    const thresholdAmount = Math.round(annualSalary * minRatio);
    const isReached = thresholdAmount > 0 ? totalSpent >= thresholdAmount : totalSpent > 0;
    const thresholdRemaining = Math.max(0, thresholdAmount - totalSpent);
    const achievedPct = thresholdAmount > 0 ? Number(Math.min(999.9, (totalSpent / thresholdAmount) * 100.0).toFixed(1)) : 0.0;

    const [basicLimit, extraLimit] = resolveLimits(annualSalary, kids, policy);
    const deduction = runDeductionMath({
      baseCredit,
      baseDebit,
      baseCash,
      eligCulture,
      eligMarket,
      eligTransit,
      thresholdAmount,
      basicLimit,
      extraLimit,
      rates
    });

    const taxRate = estimateTaxBracket(annualSalary, kids, policy);
    const effRate = taxRate.effective_rate;
    const basicOnlyRefund = Math.round(deduction.basic_applied * effRate);
    const extraRefund = Math.round(deduction.extra_applied * effRate);
    const estimatedRefund = Math.round(deduction.total_applied * effRate);
    const maxBasicRefund = Math.round(basicLimit * effRate);
    const maxTotalRefund = Math.round((basicLimit + extraLimit) * effRate);
    const remainBasicPotential = Math.max(0, maxBasicRefund - basicOnlyRefund);

    const plusCredit = runDeductionMath({
      baseCredit: baseCredit + 1000000,
      baseDebit,
      baseCash,
      eligCulture,
      eligMarket,
      eligTransit,
      thresholdAmount,
      basicLimit,
      extraLimit,
      rates
    });
    const plusDebit = runDeductionMath({
      baseCredit,
      baseDebit: baseDebit + 1000000,
      baseCash,
      eligCulture,
      eligMarket,
      eligTransit,
      thresholdAmount,
      basicLimit,
      extraLimit,
      rates
    });
    const per1mCredit = Math.max(0, Math.round((plusCredit.total_applied - deduction.total_applied) * effRate));
    const per1mDebit = Math.max(0, Math.round((plusDebit.total_applied - deduction.total_applied) * effRate));

    const remBasicDed = Math.max(0, basicLimit - deduction.basic_applied);
    const rCredit = Number(rates.credit);
    const rDebit = Number(rates.debit);
    let neededDebit = 0;
    let neededCredit = 0;
    if (remBasicDed > 0) {
      if (!isReached) {
        neededDebit = rDebit > 0 ? thresholdRemaining + Math.ceil(basicLimit / rDebit) : 0;
        neededCredit = rCredit > 0 ? thresholdRemaining + Math.ceil(basicLimit / rCredit) : 0;
      } else {
        neededDebit = rDebit > 0 ? Math.ceil(remBasicDed / rDebit) : 0;
        neededCredit = rCredit > 0 ? Math.ceil(remBasicDed / rCredit) : 0;
      }
    }

    let phase = "basic_maxed";
    let headline = "기본 공제한도 100% 달성! 추가한도·카드 혜택을 활용하세요";
    let detail = `기본 환급 ${maxBasicRefund.toLocaleString("ko-KR")}원이 확보되었습니다.`;
    if (!isReached) {
      phase = "before_threshold";
      headline = `연봉 ${Math.round(minRatio * 100)}% 시작선까지 신용카드 혜택을 챙기세요`;
      detail = `혜택 시작선(${fmtKrwShort(thresholdAmount)})까지 ${fmtKrwShort(thresholdRemaining)} 남았습니다.`;
    } else if (deduction.basic_applied < basicLimit) {
      phase = "use_debit";
      headline = "문턱 돌파! 지금부터 체크카드·현금영수증이 2배 유리해요";
      detail = `체크카드·현금영수증으로 약 ${fmtKrwShort(neededDebit)} 쓰면 기본 최대 환급액을 채워요.`;
    }

    // Golden ratio
    const grCreditAnnual = Math.min(totalSpent, thresholdAmount);
    const grDebitAnnual = Math.max(0, totalSpent - thresholdAmount);
    const bestRate = Math.max(rDebit, rCredit);
    const grEstRefund = Math.round(Math.min(Math.round(grDebitAnnual * bestRate), basicLimit) * effRate);
    const allCreditRefund = Math.round(Math.min(Math.round(Math.max(0, totalSpent - thresholdAmount) * rCredit), basicLimit) * effRate);
    const golden_ratio = {
      credit_annual: grCreditAnnual,
      debit_annual: grDebitAnnual,
      credit_monthly: Math.round(grCreditAnnual / 12),
      debit_monthly: Math.round(grDebitAnnual / 12),
      estimated_refund: grEstRefund,
      all_credit_refund: allCreditRefund,
      extra_gain_vs_current: Math.max(0, grEstRefund - basicOnlyRefund),
      extra_gain_vs_all_credit: Math.max(0, grEstRefund - allCreditRefund)
    };

    const debit1mRule = Math.round(1000000 * rDebit * effRate);
    const kid_summary = {
      step1_status: isReached
        ? `혜택 시작선(${fmtKrwShort(thresholdAmount)})을 이미 넘겼어요!`
        : `혜택 시작선(${fmtKrwShort(thresholdAmount)})까지 ${fmtKrwShort(thresholdRemaining)} 남았어요`,
      step2_tip: isReached
        ? `이제부터 체크카드를 쓰면 100만원당 약 ${debit1mRule.toLocaleString("ko-KR")}원 돌려받아요 (신용카드의 2배!)`
        : `시작선까지는 어떤 카드를 써도 0원이라 혜택 좋은 신용카드를 쓰면 좋아요`,
      step3_status: `최대 ${maxBasicRefund.toLocaleString("ko-KR")}원 중 ${basicOnlyRefund.toLocaleString("ko-KR")}원 채웠어요`
    };

    // Salary table
    let closestIdx = 0;
    let bestDist = Infinity;
    SALARY_TABLE_PRESETS.forEach(([sal], i) => {
      const dist = Math.abs(sal - annualSalary);
      if (dist < bestDist) {
        bestDist = dist;
        closestIdx = i;
      }
    });
    const salary_table = SALARY_TABLE_PRESETS.map(([tSal, tLabel], i) => {
      const [tB, tE] = resolveLimits(tSal, kids, policy);
      const tRate = estimateTaxBracket(tSal, kids, policy);
      return {
        salary: tSal,
        label: tLabel,
        threshold: Math.round(tSal * minRatio),
        basic_limit: tB,
        extra_limit: tE,
        effective_rate: tRate.effective_rate,
        max_basic_refund: Math.round(tB * tRate.effective_rate),
        max_total_refund: Math.round((tB + tE) * tRate.effective_rate),
        is_current: i === closestIdx
      };
    });

    return {
      year: selYear,
      inputs: { annual_salary: annualSalary, children_count: kids, cash_receipt_extra: extraCash },
      policy,
      spending: {
        total: totalSpent,
        credit: pmCredit,
        debit: pmDebit,
        cash_receipt: pmCash,
        debit_and_cash: debitAndCash,
        transit: spTransit,
        culture: spCulture,
        market: spMarket,
        credit_ratio_pct: creditRatioPct,
        debit_and_cash_ratio_pct: debitRatioPct
      },
      threshold: {
        amount: thresholdAmount,
        current_spent: totalSpent,
        achieved_pct: achievedPct,
        remaining: thresholdRemaining,
        is_reached: isReached
      },
      deduction,
      tax_rate: taxRate,
      refund: {
        estimated_refund: estimatedRefund,
        basic_only_refund: basicOnlyRefund,
        extra_refund: extraRefund,
        max_basic_refund: maxBasicRefund,
        max_total_refund: maxTotalRefund,
        remaining_basic_refund_potential: remainBasicPotential,
        per_1m_credit_refund: per1mCredit,
        per_1m_debit_refund: per1mDebit
      },
      strategy: {
        phase,
        headline,
        detail,
        recommended_credit_target: thresholdAmount,
        needed_debit_for_basic_max: neededDebit,
        needed_credit_for_basic_max: neededCredit
      },
      golden_ratio,
      kid_summary,
      salary_table
    };
  }

  function computeTaxSummary(year, salary, children, cashReceipt) {
    const s = loadStore();
    const selYear = Number(year || new Date().getFullYear());
    const sal = salary !== undefined && salary !== null ? Number(salary) : Number(s.settings.annual_salary || 60000000);
    const kids = children !== undefined && children !== null ? Number(children) : Number(s.settings.children_count || 0);
    const cr = cashReceipt !== undefined && cashReceipt !== null ? Number(cashReceipt) : Number(s.settings.cash_receipt_extra || 0);
    const policy = getPolicy(selYear);
    return computeTaxCore(selYear, s.transactions, sal, kids, cr, policy);
  }

  function simulateTax(payload = {}) {
    const s = loadStore();
    const selYear = Number(payload.year || new Date().getFullYear() + 1);
    const sal = Number(payload.annual_salary ?? payload.salary ?? s.settings.annual_salary ?? 60000000);
    const kids = Number(payload.children_count ?? payload.children ?? s.settings.children_count ?? 0);
    const creditAnnual = Math.max(0, Math.round(Number(payload.credit_annual ?? (payload.credit_monthly || 0) * 12) || 0));
    const debitAnnual = Math.max(0, Math.round(Number(payload.debit_annual ?? (payload.debit_monthly || 0) * 12) || 0));
    const cashAnnual = Math.max(0, Math.round(Number(payload.cash_receipt_annual ?? (payload.cash_receipt_monthly || 0) * 12) || 0));
    const transitAnnual = Math.max(0, Math.round(Number(payload.transit_annual ?? (payload.transit_monthly || 0) * 12) || 0));
    const cultureAnnual = Math.max(0, Math.round(Number(payload.culture_annual ?? (payload.culture_monthly || 0) * 12) || 0));
    const marketAnnual = Math.max(0, Math.round(Number(payload.market_annual ?? (payload.market_monthly || 0) * 12) || 0));

    const policy = getPolicy(selYear);
    const txDt = `${String(selYear).padStart(4, "0")}-06-15T12:00:00`;
    const synth = [];
    if (creditAnnual > 0) synth.push({ tx_datetime: txDt, amount: creditAnnual, payment_method: "credit", tax_special_type: "none" });
    if (debitAnnual > 0) synth.push({ tx_datetime: txDt, amount: debitAnnual, payment_method: "debit", tax_special_type: "none" });
    if (cashAnnual > 0) synth.push({ tx_datetime: txDt, amount: cashAnnual, payment_method: "cash_receipt", tax_special_type: "none" });
    if (transitAnnual > 0) synth.push({ tx_datetime: txDt, amount: transitAnnual, payment_method: "debit", tax_special_type: "transit" });
    if (cultureAnnual > 0) synth.push({ tx_datetime: txDt, amount: cultureAnnual, payment_method: "debit", tax_special_type: "culture" });
    if (marketAnnual > 0) synth.push({ tx_datetime: txDt, amount: marketAnnual, payment_method: "debit", tax_special_type: "market" });

    const res = computeTaxCore(selYear, synth, sal, kids, 0, policy);
    const compareYear = Number(payload.compare_year || selYear - 1);
    const cmpPolicy = getPolicy(compareYear);
    const cmpSynth = synth.map((t) => Object.assign({}, t, { tx_datetime: `${String(compareYear).padStart(4, "0")}-06-15T12:00:00` }));
    const sameSpendPrev = computeTaxCore(compareYear, cmpSynth, sal, kids, 0, cmpPolicy);
    const actualPrev = computeTaxCore(compareYear, s.transactions, sal, kids, Number(s.settings.cash_receipt_extra || 0), cmpPolicy);

    const trNow = Math.round(Number(policy.rates.transit || 0) * 100);
    const trPrev = Math.round(Number(cmpPolicy.rates.transit || 0) * 100);
    const policyDiffNote =
      trNow !== trPrev
        ? `${selYear}년 대중교통 공제율은 ${trNow}%입니다 (${compareYear}년 ${trPrev}% 대비 변화)`
        : "";

    res.simulation = {
      is_simulation: true,
      monthly_inputs: {
        credit: Math.round(creditAnnual / 12),
        debit: Math.round(debitAnnual / 12),
        cash_receipt: Math.round(cashAnnual / 12),
        transit: Math.round(transitAnnual / 12),
        culture: Math.round(cultureAnnual / 12),
        market: Math.round(marketAnnual / 12)
      },
      policy_changes_note: policyDiffNote
    };
    res.comparison = {
      compare_year: compareYear,
      compare_policy_transit_rate: Number(cmpPolicy.rates.transit || 0),
      policy_diff_note: policyDiffNote,
      same_spend_prev_year_refund: sameSpendPrev.refund.estimated_refund,
      refund_diff_vs_prev_policy: res.refund.estimated_refund - sameSpendPrev.refund.estimated_refund,
      actual_prev_year_summary_refund: actualPrev.refund.estimated_refund,
      actual_prev_year_monthly_avg: {
        credit: Math.round(actualPrev.spending.credit / 12),
        debit: Math.round(actualPrev.spending.debit / 12),
        cash_receipt: Math.round(actualPrev.spending.cash_receipt / 12),
        transit: Math.round(actualPrev.spending.transit / 12),
        culture: Math.round(actualPrev.spending.culture / 12),
        market: Math.round(actualPrev.spending.market / 12)
      }
    };
    return res;
  }

  /* ========================================================================
     5. OFFLINE MUTATIONS & OUTBOX QUEUE
     ======================================================================== */
  function addTransaction(payload) {
    const s = loadStore();
    const rawAmt = Math.abs(Math.round(Number(payload.amount ?? payload.raw_amount) || 0));
    const txType = payload.tx_type === "cancel" || Number(payload.amount) < 0 ? "cancel" : "approval";
    const signedAmt = txType === "cancel" ? -rawAmt : rawAmt;
    const localId = -Math.floor(Date.now() + Math.random() * 1000);
    const clientId = genClientId("create");

    const tx = {
      id: localId,
      card_company: payload.card_company || "기타카드",
      card_last4: payload.card_last4 || null,
      amount: signedAmt,
      raw_amount: rawAmt,
      currency: payload.currency || "KRW",
      merchant: String(payload.merchant || "").trim() || "가맹점",
      category: payload.category || classifyCategoryLocal(payload.merchant, rawAmt),
      tx_type: txType,
      installment_months: Number(payload.installment_months || 0),
      accumulated_amount: payload.accumulated_amount || null,
      tx_datetime: payload.tx_datetime || nowIso(),
      memo: payload.memo || "",
      raw_sms: payload.raw_sms || "",
      sender: payload.sender || "",
      payment_method: payload.payment_method || "credit",
      tax_special_type: payload.tax_special_type || classifyTaxSpecialLocal(payload.merchant),
      dedup_hash: null,
      is_demo: 0,
      created_at: nowIso()
    };

    s.transactions.unshift(tx);
    s.outbox.push({
      client_id: clientId,
      local_id: localId,
      op: "create_tx",
      payload: Object.assign({}, payload, { amount: signedAmt, tx_type: txType }),
      created_at: nowIso()
    });
    persistStore();
    return { ok: true, transaction: Object.assign({}, tx) };
  }

  function updateTransaction(id, payload) {
    const s = loadStore();
    const numId = Number(id);
    const idx = s.transactions.findIndex((t) => Number(t.id) === numId);
    if (idx < 0) return { ok: false, error: "거래 내역을 찾을 수 없습니다." };

    const cur = s.transactions[idx];
    const nextType = payload.tx_type || cur.tx_type || "approval";
    const rawAmt =
      payload.amount !== undefined
        ? Math.abs(Math.round(Number(payload.amount) || 0))
        : Math.abs(Number(cur.raw_amount ?? cur.amount) || 0);
    const signedAmt = nextType === "cancel" ? -rawAmt : rawAmt;

    const updated = Object.assign({}, cur, payload, {
      id: cur.id,
      amount: signedAmt,
      raw_amount: rawAmt,
      tx_type: nextType
    });
    s.transactions[idx] = updated;

    // If this row is a local-only pending create_tx, update that pending payload directly
    const pendingCreate = s.outbox.find((o) => o.op === "create_tx" && Number(o.local_id) === numId);
    if (pendingCreate) {
      pendingCreate.payload = Object.assign({}, pendingCreate.payload, payload, { amount: signedAmt, tx_type: nextType });
    } else {
      s.outbox.push({
        client_id: genClientId("update"),
        op: "update_tx",
        payload: Object.assign({ id: numId }, payload, { amount: signedAmt, tx_type: nextType }),
        created_at: nowIso()
      });
    }
    persistStore();
    return { ok: true, transaction: Object.assign({}, updated) };
  }

  function deleteTransaction(id) {
    const s = loadStore();
    const numId = Number(id);
    const beforeLen = s.transactions.length;
    s.transactions = s.transactions.filter((t) => Number(t.id) !== numId);
    if (s.transactions.length === beforeLen) {
      return { ok: false, error: "삭제할 거래 내역을 찾을 수 없습니다." };
    }

    const hadPendingLocal = s.outbox.some((o) => (o.op === "create_tx" || o.op === "sms") && Number(o.local_id) === numId);
    if (hadPendingLocal) {
      s.outbox = s.outbox.filter((o) => Number(o.local_id) !== numId);
    } else {
      s.outbox.push({
        client_id: genClientId("delete"),
        op: "delete_tx",
        payload: { id: numId },
        created_at: nowIso()
      });
    }
    persistStore();
    return { ok: true, deleted_id: numId };
  }

  function submitSms(text, sender = "") {
    const parsed = parseCardSmsLocal(text, sender);
    if (!parsed.parsed) {
      return { ok: false, error: parsed.error || "카드 승인 문자를 인식하지 못했습니다.", parsed };
    }

    const s = loadStore();
    const existing = s.transactions.find((t) => t.dedup_hash && t.dedup_hash === parsed.dedup_hash);
    if (existing) {
      return { ok: true, duplicate: true, transaction: Object.assign({}, existing) };
    }

    const localId = -Math.floor(Date.now() + Math.random() * 1000);
    const tx = {
      id: localId,
      card_company: parsed.card_company,
      card_last4: parsed.card_last4,
      amount: parsed.amount,
      raw_amount: parsed.raw_amount,
      currency: parsed.currency,
      merchant: parsed.merchant,
      category: parsed.category,
      tx_type: parsed.tx_type,
      installment_months: parsed.installment_months,
      accumulated_amount: parsed.accumulated_amount,
      tx_datetime: parsed.tx_datetime,
      memo: parsed.memo || "",
      raw_sms: parsed.raw_sms,
      sender: parsed.sender,
      payment_method: parsed.payment_method,
      tax_special_type: parsed.tax_special_type,
      dedup_hash: parsed.dedup_hash,
      is_demo: 0,
      created_at: nowIso()
    };

    s.transactions.unshift(tx);
    s.outbox.push({
      client_id: genClientId("sms"),
      local_id: localId,
      op: "sms",
      payload: { text, sender },
      created_at: nowIso()
    });
    persistStore();
    return { ok: true, duplicate: false, transaction: Object.assign({}, tx) };
  }

  function updateSettings(patch) {
    const s = loadStore();
    s.settings = Object.assign({}, s.settings, patch);
    s.outbox.push({
      client_id: genClientId("settings"),
      op: "update_settings",
      payload: Object.assign({}, patch),
      created_at: nowIso()
    });
    persistStore();
    return Object.assign({ ok: true }, s.settings);
  }

  function updatePolicy(year, patch) {
    const s = loadStore();
    const yKey = String(year);
    const cur = getPolicy(year);
    const next = deepClone(cur);
    if (patch.min_spend_ratio !== undefined) next.min_spend_ratio = Number(patch.min_spend_ratio);
    if (patch.culture_salary_cap !== undefined) next.culture_salary_cap = Number(patch.culture_salary_cap);
    if (patch.rates) next.rates = Object.assign({}, next.rates, patch.rates);
    if (patch.basic_limits) {
      next.basic_limits = Object.assign({}, next.basic_limits, patch.basic_limits);
      if (patch.basic_limits.under_or_equal) {
        next.basic_limits.under_or_equal = Object.assign({}, cur.basic_limits.under_or_equal, patch.basic_limits.under_or_equal);
      }
      if (patch.basic_limits.over) {
        next.basic_limits.over = Object.assign({}, cur.basic_limits.over, patch.basic_limits.over);
      }
    }
    if (patch.source_name) next.source_name = patch.source_name;
    const parts = String(cur.version || `${year}.1`).split(".");
    next.version = parts.length === 2 ? `${parts[0]}.${Number(parts[1]) + 1}` : `${year}.2`;
    next.updated_at = nowIso();
    next.changelog = [{ at: next.updated_at, version: next.version, note: patch.note || "오프라인 정책 수정" }].concat(
      Array.isArray(cur.changelog) ? cur.changelog : []
    ).slice(0, 20);

    s.tax_policies[yKey] = next;
    s.outbox.push({
      client_id: genClientId("policy"),
      op: "update_policy",
      payload: { year: Number(year), patch: deepClone(patch) },
      created_at: nowIso()
    });
    persistStore();
    return { ok: true, policy: deepClone(next) };
  }

  async function flushOutbox(apiCallFn) {
    const s = loadStore();
    if (!s.outbox.length) {
      return { syncedCount: 0, remainingCount: 0, results: [] };
    }

    const batchOps = [];
    const policyOps = [];
    s.outbox.forEach((item) => {
      if (item.op === "update_policy") policyOps.push(item);
      else batchOps.push(item);
    });

    const succeededIds = new Set();
    let syncedCount = 0;
    let results = [];

    if (batchOps.length > 0) {
      const res = await apiCallFn("/api/sync/batch", {
        method: "POST",
        body: {
          operations: batchOps.map((o) => ({
            op: o.op,
            client_id: o.client_id,
            payload: o.payload
          }))
        }
      });

      if (res && res.ok && res.data && Array.isArray(res.data.results)) {
        results = res.data.results;
        res.data.results.forEach((r) => {
          if (r && (r.ok || r.status === "applied" || r.status === "duplicate")) {
            succeededIds.add(r.client_id);
            syncedCount += 1;
          }
        });
      }
    }

    for (const pOp of policyOps) {
      const res = await apiCallFn(`/api/tax/policy/${encodeURIComponent(pOp.payload.year)}`, {
        method: "PATCH",
        body: pOp.payload.patch
      });
      if (res && res.ok && res.data && res.data.ok) {
        succeededIds.add(pOp.client_id);
        syncedCount += 1;
      }
    }

    if (succeededIds.size > 0) {
      const syncedLocalIds = new Set(
        s.outbox.filter((o) => succeededIds.has(o.client_id) && o.local_id !== undefined).map((o) => o.local_id)
      );
      s.outbox = s.outbox.filter((o) => !succeededIds.has(o.client_id));
      if (syncedLocalIds.size > 0) {
        s.transactions = s.transactions.filter((t) => !syncedLocalIds.has(t.id));
      }
      s.last_synced_at = nowIso();
      persistStore();
    }

    return { syncedCount, remainingCount: s.outbox.length, results };
  }

  global.OfflineEngine = {
    STORAGE_KEY,
    saveSnapshot,
    getMeta,
    getSettings,
    getPoliciesResponse,
    getPolicy,
    getOutbox,
    getLastSyncedAt,
    computeAnalyticsSummary,
    listTransactions,
    parseCardSmsLocal,
    computeTaxSummary,
    simulateTax,
    addTransaction,
    updateTransaction,
    deleteTransaction,
    submitSms,
    updateSettings,
    updatePolicy,
    flushOutbox
  };
})(window);
