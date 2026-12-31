"""Korean Year-End Tax Deduction (연말정산 소득공제) and Refund Calculator."""

from __future__ import annotations

import math
from typing import Any

SALARY_TABLE_PRESETS: list[tuple[int, str]] = [
    (30_000_000, "3,000만원"),
    (50_000_000, "5,000만원"),
    (60_000_000, "6,000만원"),
    (70_000_000, "7,000만원"),
    (85_000_000, "8,500만원"),
    (100_000_000, "1억원"),
    (120_000_000, "1.2억원"),
    (150_000_000, "1.5억원"),
]


def compute_earned_income_deduction(salary: int) -> int:
    """Compute Korean statutory earned income deduction (근로소득공제, 소득세법 제47조)."""
    s = max(0, int(salary))
    if s <= 5_000_000:
        return int(round(s * 0.70))
    if s <= 15_000_000:
        return 3_500_000 + int(round((s - 5_000_000) * 0.40))
    if s <= 45_000_000:
        return 7_500_000 + int(round((s - 15_000_000) * 0.15))
    if s <= 100_000_000:
        return 12_000_000 + int(round((s - 45_000_000) * 0.05))
    return min(20_000_000, 14_750_000 + int(round((s - 100_000_000) * 0.02)))


def estimate_tax_bracket(
    salary: int,
    children_count: int,
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Estimate taxable income and marginal income tax bracket (incl. 10% 지방소득세)."""
    s = max(0, int(salary))
    kids = max(0, int(children_count))

    earned_deduction = compute_earned_income_deduction(s)
    # Standard personal deduction (본인 150만 + 부양자녀 150만 * 자녀수)
    personal_deduction = 1_500_000 * (1 + kids)
    # Approximate mandatory 4대보험 deductions (국민연금 4.5% cap + 건보/장기요양 ~4.0% + 고용 0.9%)
    pension = int(round(min(s, 74_040_000) * 0.045))
    health_and_emp = int(round(s * 0.049))
    # Approximate standard/other deductions (주택/보험/기타 등 보수적 표준 추정)
    other_std_deduction = min(2_500_000, int(round(s * 0.10)))

    taxable_income = max(0, s - earned_deduction - personal_deduction - pension - health_and_emp - other_std_deduction)

    brackets = policy.get("income_tax_brackets") or []
    local_mult = float(policy.get("local_tax_multiplier", 1.1))

    selected_bracket: dict[str, Any] | None = None
    for br in brackets:
        up_to = br.get("up_to")
        if up_to is None or taxable_income <= int(up_to):
            selected_bracket = br
            break
    if selected_bracket is None and brackets:
        selected_bracket = brackets[-1]

    income_tax_rate = float(selected_bracket["rate"]) if selected_bracket else 0.15
    effective_rate = round(income_tax_rate * local_mult, 4)
    bracket_label = (
        str(selected_bracket.get("label") or "").strip()
        if selected_bracket
        else f"{round(effective_rate * 100, 1)}%"
    )
    if not bracket_label:
        bracket_label = f"지방소득세 포함 {round(effective_rate * 100, 1)}%"

    return {
        "earned_income_deduction": earned_deduction,
        "estimated_taxable_income": taxable_income,
        "income_tax_rate": income_tax_rate,
        "effective_rate": effective_rate,
        "bracket_label": bracket_label,
    }


def _resolve_limits(salary: int, children_count: int, policy: dict[str, Any]) -> tuple[int, int]:
    bl = policy["basic_limits"]
    salary_threshold = int(bl["salary_threshold"])
    tier = bl["under_or_equal"] if salary <= salary_threshold else bl["over"]

    kids = max(0, int(children_count))
    if kids >= 2:
        child_bonus = int(tier.get("child_2_plus_bonus", 0))
    elif kids == 1:
        child_bonus = int(tier.get("child_1_bonus", 0))
    else:
        child_bonus = 0

    basic_limit = max(0, int(tier["base"]) + child_bonus)
    extra_limit = max(0, int(tier["extra_limit"]))
    return basic_limit, extra_limit


def _run_deduction_math(
    *,
    base_credit: int,
    base_debit: int,
    base_cash: int,
    elig_culture: int,
    elig_market: int,
    elig_transit: int,
    threshold_amount: int,
    basic_limit: int,
    extra_limit: int,
    rates: dict[str, float],
) -> dict[str, int | float]:
    """Execute Korean statutory threshold ordering and basic/extra deduction capping."""
    rem = max(0, threshold_amount)

    # Statutory ordering (lowest rate consumed by 25% threshold first):
    # credit -> debit + cash_receipt -> culture (if salary <= cap) -> market -> transit
    used_credit = min(rem, base_credit)
    credit_excess = base_credit - used_credit
    rem -= used_credit

    # Between debit and cash_receipt, consume lower-rate one first if rates differ
    r_debit = float(rates["debit"])
    r_cash = float(rates["cash_receipt"])
    if r_debit <= r_cash:
        used_debit = min(rem, base_debit)
        debit_excess = base_debit - used_debit
        rem -= used_debit

        used_cash = min(rem, base_cash)
        cash_excess = base_cash - used_cash
        rem -= used_cash
    else:
        used_cash = min(rem, base_cash)
        cash_excess = base_cash - used_cash
        rem -= used_cash

        used_debit = min(rem, base_debit)
        debit_excess = base_debit - used_debit
        rem -= used_debit

    used_culture = min(rem, elig_culture)
    culture_excess = elig_culture - used_culture
    rem -= used_culture

    used_market = min(rem, elig_market)
    market_excess = elig_market - used_market
    rem -= used_market

    used_transit = min(rem, elig_transit)
    transit_excess = elig_transit - used_transit
    rem -= used_transit

    credit_deduction = int(round(credit_excess * float(rates["credit"])))
    debit_and_cash_excess = debit_excess + cash_excess
    debit_and_cash_deduction = int(round(debit_excess * r_debit + cash_excess * r_cash))

    culture_deduction = int(round(culture_excess * float(rates["culture"])))
    market_deduction = int(round(market_excess * float(rates["market"])))
    transit_deduction = int(round(transit_excess * float(rates["transit"])))

    basic_raw = credit_deduction + debit_and_cash_deduction
    basic_applied = min(basic_raw, basic_limit)
    basic_pct = round((basic_applied / basic_limit) * 100.0, 1) if basic_limit > 0 else 0.0

    extra_raw = culture_deduction + market_deduction + transit_deduction
    extra_applied = min(extra_raw, extra_limit)
    extra_pct = round((extra_applied / extra_limit) * 100.0, 1) if extra_limit > 0 else 0.0

    total_applied = basic_applied + extra_applied

    return {
        "credit_excess": credit_excess,
        "debit_and_cash_excess": debit_and_cash_excess,
        "credit_deduction": credit_deduction,
        "debit_and_cash_deduction": debit_and_cash_deduction,
        "basic_raw": basic_raw,
        "basic_limit": basic_limit,
        "basic_applied": basic_applied,
        "basic_pct": basic_pct,
        "extra_raw": extra_raw,
        "extra_limit": extra_limit,
        "extra_applied": extra_applied,
        "extra_pct": extra_pct,
        "total_applied": total_applied,
        "max_possible_basic": basic_limit,
        "max_possible_total": basic_limit + extra_limit,
    }


def _fmt_krw_short(amount: int) -> str:
    """Format KRW cleanly in plain Korean (e.g., 1,500만원, 420만원, 250,000원)."""
    amt = max(0, int(amount))
    if amt >= 10_000 and amt % 10_000 == 0:
        return f"{amt // 10_000:,}만원"
    return f"{amt:,}원"


def _compute_golden_ratio(
    total_spend: int,
    threshold: int,
    basic_limit: int,
    effective_rate: float,
    policy: dict[str, Any],
    current_refund: int,
) -> dict[str, int]:
    """Compute optimal credit (up to 25% threshold) + debit (above threshold) split."""
    spend = max(0, int(total_spend))
    thresh = max(0, int(threshold))
    limit = max(0, int(basic_limit))
    rates = policy["rates"]
    r_credit = float(rates["credit"])
    r_debit = float(rates["debit"])

    credit_annual = min(spend, thresh)
    debit_annual = max(0, spend - thresh)
    credit_monthly = int(round(credit_annual / 12))
    debit_monthly = int(round(debit_annual / 12))

    # Optimal refund for the exact same total_spend
    best_excess_rate = max(r_debit, r_credit)
    golden_deduction = min(int(round(debit_annual * best_excess_rate)), limit)
    estimated_refund = int(round(golden_deduction * effective_rate))

    # Baseline if 100% of the exact same total_spend was put on credit card
    all_credit_excess = max(0, spend - thresh)
    all_credit_deduction = min(int(round(all_credit_excess * r_credit)), limit)
    all_credit_refund = int(round(all_credit_deduction * effective_rate))

    return {
        "credit_annual": credit_annual,
        "debit_annual": debit_annual,
        "credit_monthly": credit_monthly,
        "debit_monthly": debit_monthly,
        "estimated_refund": estimated_refund,
        "all_credit_refund": all_credit_refund,
        "extra_gain_vs_current": max(0, estimated_refund - int(current_refund)),
        "extra_gain_vs_all_credit": max(0, estimated_refund - all_credit_refund),
    }


def _build_kid_summary(
    *,
    threshold_amount: int,
    threshold_remaining: int,
    is_reached: bool,
    basic_applied: int,
    basic_limit: int,
    basic_only_refund: int,
    extra_refund: int,
    max_basic_refund: int,
    max_total_refund: int,
    per_1m_credit_refund: int,
    per_1m_debit_refund: int,
    effective_rate: float,
    rates: dict[str, float],
) -> dict[str, str]:
    """Generate plain-Korean, 12-year-old friendly 3-step summary strings."""
    if is_reached:
        step1_status = f"혜택 시작선({_fmt_krw_short(threshold_amount)})을 이미 넘겼어요!"
    else:
        step1_status = f"혜택 시작선({_fmt_krw_short(threshold_amount)})까지 {_fmt_krw_short(threshold_remaining)} 남았어요"

    post_credit_1m = int(round(1_000_000 * float(rates["credit"]) * effective_rate))
    post_debit_1m = int(round(1_000_000 * float(rates["debit"]) * effective_rate))
    ratio_str = (
        f"{round(float(rates['debit']) / float(rates['credit']), 1):g}배"
        if float(rates["credit"]) > 0
        else "2배"
    )

    if not is_reached:
        step2_tip = (
            f"시작선 전에는 돌려받는 돈이 0원! 시작선을 넘긴 뒤 체크카드를 쓰면 "
            f"100만원당 {post_debit_1m:,}원 돌려받아요 (신용카드 {post_credit_1m:,}원의 {ratio_str}!)"
        )
    elif basic_applied < basic_limit:
        shown_debit = per_1m_debit_refund if per_1m_debit_refund > 0 else post_debit_1m
        step2_tip = (
            f"이제부터 체크카드를 쓰면 100만원당 {shown_debit:,}원 돌려받아요 "
            f"(신용카드의 {ratio_str}!)"
        )
    else:
        step2_tip = (
            f"기본 환급 한도를 100% 채웠어요! 대중교통·전통시장·문화비로 "
            f"최대 {max_total_refund:,}원까지 더 챙길 수 있어요"
        )

    if extra_refund > 0:
        step3_status = (
            f"기본 최대 {max_basic_refund:,}원 중 {basic_only_refund:,}원 + "
            f"추가 혜택 {extra_refund:,}원 채웠어요"
        )
    else:
        step3_status = f"최대 {max_basic_refund:,}원 중 {basic_only_refund:,}원 채웠어요"

    return {
        "step1_status": step1_status,
        "step2_tip": step2_tip,
        "step3_status": step3_status,
    }


def compute_tax_summary(
    year: int,
    transactions: list[dict[str, Any]],
    salary: int,
    children_count: int,
    cash_receipt_extra: int,
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Compute complete Korean Year-End Tax Deduction & Refund summary."""
    sel_year = int(year)
    annual_salary = max(0, int(salary))
    kids = max(0, int(children_count))
    extra_cash = max(0, int(cash_receipt_extra))

    min_spend_ratio = float(policy.get("min_spend_ratio", 0.25))
    culture_cap = int(policy.get("culture_salary_cap", 70_000_000))
    culture_eligible = annual_salary <= culture_cap
    rates = policy["rates"]

    # Gross payment-method & special-category totals for display
    pm_credit = 0
    pm_debit = 0
    pm_cash = extra_cash
    sp_transit = 0
    sp_culture = 0
    sp_market = 0

    # Mutually-exclusive deduction buckets (no double-counting!)
    base_credit = 0
    base_debit = 0
    base_cash = extra_cash
    elig_culture = 0
    elig_market = 0
    elig_transit = 0

    year_prefix = f"{sel_year:04d}"
    for tx in transactions:
        tx_dt = str(tx.get("tx_datetime") or "")
        if tx_dt and not tx_dt.startswith(year_prefix):
            continue

        amt = int(tx.get("amount") or 0)
        pm = str(tx.get("payment_method") or "credit").strip().lower()
        if pm not in ("credit", "debit", "cash_receipt"):
            pm = "credit"

        sp = str(tx.get("tax_special_type") or "none").strip().lower()
        if sp not in ("none", "transit", "culture", "market"):
            sp = "none"

        # 1) Display totals by payment method
        if pm == "credit":
            pm_credit += amt
        elif pm == "debit":
            pm_debit += amt
        else:
            pm_cash += amt

        # 2) Display totals by special type
        if sp == "transit":
            sp_transit += amt
        elif sp == "culture":
            sp_culture += amt
        elif sp == "market":
            sp_market += amt

        # 3) Mutually-exclusive statutory deduction buckets
        if sp == "transit":
            elig_transit += amt
        elif sp == "market":
            elig_market += amt
        elif sp == "culture" and culture_eligible:
            elig_culture += amt
        else:
            # Includes 'none' AND 'culture' when salary > culture_salary_cap!
            if pm == "credit":
                base_credit += amt
            elif pm == "debit":
                base_debit += amt
            else:
                base_cash += amt

    # Clamp buckets >= 0 in case of standalone refunds/cancellations
    pm_credit = max(0, pm_credit)
    pm_debit = max(0, pm_debit)
    pm_cash = max(0, pm_cash)
    sp_transit = max(0, sp_transit)
    sp_culture = max(0, sp_culture)
    sp_market = max(0, sp_market)

    base_credit = max(0, base_credit)
    base_debit = max(0, base_debit)
    base_cash = max(0, base_cash)
    elig_culture = max(0, elig_culture)
    elig_market = max(0, elig_market)
    elig_transit = max(0, elig_transit)

    debit_and_cash = pm_debit + pm_cash
    total_spent = pm_credit + debit_and_cash

    if total_spent > 0:
        credit_ratio_pct = round((pm_credit / total_spent) * 100.0, 1)
        debit_and_cash_ratio_pct = round(100.0 - credit_ratio_pct, 1)
    else:
        credit_ratio_pct = 0.0
        debit_and_cash_ratio_pct = 0.0

    # Threshold
    threshold_amount = int(round(annual_salary * min_spend_ratio))
    threshold_remaining = max(0, threshold_amount - total_spent)
    is_reached = total_spent >= threshold_amount and threshold_amount > 0
    if threshold_amount == 0:
        is_reached = total_spent > 0
        achieved_pct = 100.0 if total_spent > 0 else 0.0
    else:
        achieved_pct = round(min(100.0, (total_spent / threshold_amount) * 100.0), 1)

    basic_limit, extra_limit = _resolve_limits(annual_salary, kids, policy)

    deduction = _run_deduction_math(
        base_credit=base_credit,
        base_debit=base_debit,
        base_cash=base_cash,
        elig_culture=elig_culture,
        elig_market=elig_market,
        elig_transit=elig_transit,
        threshold_amount=threshold_amount,
        basic_limit=basic_limit,
        extra_limit=extra_limit,
        rates=rates,
    )

    tax_rate = estimate_tax_bracket(annual_salary, kids, policy)
    eff_rate = float(tax_rate["effective_rate"])

    basic_applied = int(deduction["basic_applied"])
    extra_applied = int(deduction["extra_applied"])
    total_applied = int(deduction["total_applied"])

    estimated_refund = int(round(total_applied * eff_rate))
    basic_only_refund = int(round(basic_applied * eff_rate))
    extra_refund = int(round(extra_applied * eff_rate))
    max_basic_refund = int(round(basic_limit * eff_rate))
    max_total_refund = int(round((basic_limit + extra_limit) * eff_rate))
    remaining_basic_refund_potential = max(0, max_basic_refund - basic_only_refund)

    # Incremental refund of spending an extra 1,000,000 KRW via credit vs debit right now
    sim_plus_credit = _run_deduction_math(
        base_credit=base_credit + 1_000_000,
        base_debit=base_debit,
        base_cash=base_cash,
        elig_culture=elig_culture,
        elig_market=elig_market,
        elig_transit=elig_transit,
        threshold_amount=threshold_amount,
        basic_limit=basic_limit,
        extra_limit=extra_limit,
        rates=rates,
    )
    sim_plus_debit = _run_deduction_math(
        base_credit=base_credit,
        base_debit=base_debit + 1_000_000,
        base_cash=base_cash,
        elig_culture=elig_culture,
        elig_market=elig_market,
        elig_transit=elig_transit,
        threshold_amount=threshold_amount,
        basic_limit=basic_limit,
        extra_limit=extra_limit,
        rates=rates,
    )
    per_1m_credit_refund = max(0, int(round((int(sim_plus_credit["total_applied"]) - total_applied) * eff_rate)))
    per_1m_debit_refund = max(0, int(round((int(sim_plus_debit["total_applied"]) - total_applied) * eff_rate)))

    # Strategy Coach
    remaining_basic_deduction = max(0, basic_limit - basic_applied)
    r_credit = float(rates["credit"])
    r_debit = float(rates["debit"])

    if remaining_basic_deduction <= 0:
        needed_debit_for_basic_max = 0
        needed_credit_for_basic_max = 0
    elif not is_reached:
        needed_debit_for_basic_max = (
            threshold_remaining + math.ceil(basic_limit / r_debit) if r_debit > 0 else 0
        )
        needed_credit_for_basic_max = (
            threshold_remaining + math.ceil(basic_limit / r_credit) if r_credit > 0 else 0
        )
    else:
        needed_debit_for_basic_max = math.ceil(remaining_basic_deduction / r_debit) if r_debit > 0 else 0
        needed_credit_for_basic_max = math.ceil(remaining_basic_deduction / r_credit) if r_credit > 0 else 0

    if not is_reached:
        phase = "before_threshold"
        headline = f"총급여 {int(round(min_spend_ratio * 100))}% 문턱까지 신용카드 혜택을 챙기세요"
        detail = (
            f"소득공제 시작 기준({threshold_amount:,}원)까지 {threshold_remaining:,}원 남았습니다. "
            f"문턱 미만 구간은 공제액이 0원이므로 할인·적립 혜택이 큰 신용카드 사용이 유리합니다."
        )
    elif basic_applied < basic_limit:
        phase = "use_debit"
        saved_spend = max(0, needed_credit_for_basic_max - needed_debit_for_basic_max)
        headline = "문턱 돌파! 지금부터 체크카드·현금영수증이 2배 유리해요"
        detail = (
            f"기본 공제한도({basic_limit:,}원)까지 {remaining_basic_deduction:,}원 남았습니다. "
            f"체크카드·현금영수증으로 약 {needed_debit_for_basic_max:,}원 사용하면 한도를 채울 수 있어요 "
            f"(신용카드 대비 소비 약 {saved_spend:,}원 절약)."
        )
    else:
        phase = "basic_maxed"
        headline = "기본 공제한도 100% 달성! 추가한도·카드 혜택을 활용하세요"
        detail = (
            f"기본 공제한도({basic_limit:,}원)를 모두 채워 기본 환급 {max_basic_refund:,}원이 확보되었습니다. "
            f"대중교통·전통시장·문화비 추가한도({extra_limit:,}원) 또는 혜택 높은 신용카드를 사용하세요."
        )

    # Salary comparison table (marking the closest/matching row)
    closest_idx = min(
        range(len(SALARY_TABLE_PRESETS)),
        key=lambda i: abs(SALARY_TABLE_PRESETS[i][0] - annual_salary),
    )
    salary_table: list[dict[str, Any]] = []
    for idx, (tier_salary, tier_label) in enumerate(SALARY_TABLE_PRESETS):
        t_threshold = int(round(tier_salary * min_spend_ratio))
        t_basic_limit, t_extra_limit = _resolve_limits(tier_salary, kids, policy)
        t_rate_info = estimate_tax_bracket(tier_salary, kids, policy)
        t_eff = float(t_rate_info["effective_rate"])
        salary_table.append(
            {
                "salary": tier_salary,
                "label": tier_label,
                "threshold": t_threshold,
                "basic_limit": t_basic_limit,
                "extra_limit": t_extra_limit,
                "effective_rate": t_eff,
                "max_basic_refund": int(round(t_basic_limit * t_eff)),
                "max_total_refund": int(round((t_basic_limit + t_extra_limit) * t_eff)),
                "is_current": idx == closest_idx,
            }
        )

    golden_ratio = _compute_golden_ratio(
        total_spend=total_spent,
        threshold=threshold_amount,
        basic_limit=basic_limit,
        effective_rate=eff_rate,
        policy=policy,
        current_refund=basic_only_refund,
    )

    kid_summary = _build_kid_summary(
        threshold_amount=threshold_amount,
        threshold_remaining=threshold_remaining,
        is_reached=is_reached,
        basic_applied=basic_applied,
        basic_limit=basic_limit,
        basic_only_refund=basic_only_refund,
        extra_refund=extra_refund,
        max_basic_refund=max_basic_refund,
        max_total_refund=max_total_refund,
        per_1m_credit_refund=per_1m_credit_refund,
        per_1m_debit_refund=per_1m_debit_refund,
        effective_rate=eff_rate,
        rates=rates,
    )

    return {
        "year": sel_year,
        "inputs": {
            "annual_salary": annual_salary,
            "children_count": kids,
            "cash_receipt_extra": extra_cash,
        },
        "policy": policy,
        "spending": {
            "total": total_spent,
            "credit": pm_credit,
            "debit": pm_debit,
            "cash_receipt": pm_cash,
            "debit_and_cash": debit_and_cash,
            "transit": sp_transit,
            "culture": sp_culture,
            "market": sp_market,
            "credit_ratio_pct": credit_ratio_pct,
            "debit_and_cash_ratio_pct": debit_and_cash_ratio_pct,
        },
        "threshold": {
            "amount": threshold_amount,
            "current_spent": total_spent,
            "achieved_pct": achieved_pct,
            "remaining": threshold_remaining,
            "is_reached": is_reached,
        },
        "deduction": deduction,
        "tax_rate": tax_rate,
        "refund": {
            "estimated_refund": estimated_refund,
            "basic_only_refund": basic_only_refund,
            "extra_refund": extra_refund,
            "max_basic_refund": max_basic_refund,
            "max_total_refund": max_total_refund,
            "remaining_basic_refund_potential": remaining_basic_refund_potential,
            "per_1m_credit_refund": per_1m_credit_refund,
            "per_1m_debit_refund": per_1m_debit_refund,
        },
        "strategy": {
            "phase": phase,
            "headline": headline,
            "detail": detail,
            "recommended_credit_target": threshold_amount,
            "needed_debit_for_basic_max": needed_debit_for_basic_max,
            "needed_credit_for_basic_max": needed_credit_for_basic_max,
        },
        "golden_ratio": golden_ratio,
        "kid_summary": kid_summary,
        "salary_table": salary_table,
    }


def simulate_tax_deduction(
    year: int,
    salary: int,
    children_count: int,
    credit_annual: int,
    debit_annual: int,
    cash_receipt_annual: int,
    transit_annual: int,
    culture_annual: int,
    market_annual: int,
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Run next-year (or arbitrary year) spending & refund simulation using live policy."""
    sel_year = int(year)
    c_amt = max(0, int(credit_annual))
    d_amt = max(0, int(debit_annual))
    cr_amt = max(0, int(cash_receipt_annual))
    tr_amt = max(0, int(transit_annual))
    cu_amt = max(0, int(culture_annual))
    mk_amt = max(0, int(market_annual))

    tx_dt = f"{sel_year:04d}-06-15T12:00:00"
    synthetic_txs: list[dict[str, Any]] = []
    if c_amt > 0:
        synthetic_txs.append(
            {"amount": c_amt, "payment_method": "credit", "tax_special_type": "none", "tx_datetime": tx_dt}
        )
    if d_amt > 0:
        synthetic_txs.append(
            {"amount": d_amt, "payment_method": "debit", "tax_special_type": "none", "tx_datetime": tx_dt}
        )
    if cr_amt > 0:
        synthetic_txs.append(
            {"amount": cr_amt, "payment_method": "cash_receipt", "tax_special_type": "none", "tx_datetime": tx_dt}
        )
    if tr_amt > 0:
        synthetic_txs.append(
            {"amount": tr_amt, "payment_method": "credit", "tax_special_type": "transit", "tx_datetime": tx_dt}
        )
    if cu_amt > 0:
        synthetic_txs.append(
            {"amount": cu_amt, "payment_method": "credit", "tax_special_type": "culture", "tx_datetime": tx_dt}
        )
    if mk_amt > 0:
        synthetic_txs.append(
            {"amount": mk_amt, "payment_method": "debit", "tax_special_type": "market", "tx_datetime": tx_dt}
        )

    result = compute_tax_summary(
        year=sel_year,
        transactions=synthetic_txs,
        salary=salary,
        children_count=children_count,
        cash_receipt_extra=0,
        policy=policy,
    )

    changelog = policy.get("changelog") or []
    policy_note = str(changelog[0].get("note") or policy.get("source_name") or "") if changelog else str(policy.get("source_name") or "")

    result["simulation"] = {
        "is_simulation": True,
        "monthly_inputs": {
            "credit": int(round(c_amt / 12)),
            "debit": int(round(d_amt / 12)),
            "cash_receipt": int(round(cr_amt / 12)),
            "transit": int(round(tr_amt / 12)),
            "culture": int(round(cu_amt / 12)),
            "market": int(round(mk_amt / 12)),
        },
        "policy_changes_note": policy_note,
    }
    return result
