"""Analytics engine for monthly, quarterly, and yearly spending summaries."""

from __future__ import annotations

import calendar
import datetime as dt
from collections import defaultdict
from typing import Any

from backend.database import Database


def calc_pct(current: int | float, baseline: int | float) -> float | None:
    """Safely compute percentage change without zero-division errors.

    Returns 0.0 when both values are 0, and None when baseline is 0 while current is non-zero.
    """
    if baseline == 0:
        return 0.0 if current == 0 else None
    return round(((current - baseline) / abs(baseline)) * 100.0, 1)


def _share_pct(part: int, whole: int) -> float:
    if whole <= 0 or part <= 0:
        return 0.0
    return round((part / whole) * 100.0, 1)


def _parse_ymd(tx_datetime: str) -> tuple[int, int, int] | None:
    if not tx_datetime or len(tx_datetime) < 10:
        return None
    try:
        return int(tx_datetime[0:4]), int(tx_datetime[5:7]), int(tx_datetime[8:10])
    except ValueError:
        return None


def _build_eeum_summary(rows: list[dict[str, Any]], period_total: int) -> dict[str, Any]:
    """Compute 인천e음 spending breakdown alongside other cards for a period."""
    eeum_total = sum(int(r["amount"]) for r in rows if (r.get("card_company") or "") == "인천e음")
    eeum_count = sum(
        1
        for r in rows
        if (r.get("card_company") or "") == "인천e음" and r.get("tx_type") != "cancel"
    )
    pct = round((eeum_total / period_total) * 100.0, 1) if period_total > 0 else 0.0
    return {
        "total": eeum_total,
        "count": eeum_count,
        "pct": pct,
        "other_cards_total": period_total - eeum_total,
    }


def _build_breakdowns(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Compute by_card, by_category, and top_merchants breakdowns for a slice of rows."""
    card_totals: dict[str, int] = defaultdict(int)
    card_counts: dict[str, int] = defaultdict(int)
    cat_totals: dict[str, int] = defaultdict(int)
    cat_counts: dict[str, int] = defaultdict(int)
    merch_totals: dict[str, int] = defaultdict(int)
    merch_counts: dict[str, int] = defaultdict(int)

    for r in rows:
        amt = int(r["amount"])
        is_approval = r["tx_type"] != "cancel"
        card = r["card_company"] or "기타"
        cat = r["category"] or "기타"
        merch = r["merchant"] or "알 수 없음"

        card_totals[card] += amt
        cat_totals[cat] += amt
        merch_totals[merch] += amt

        if is_approval:
            card_counts[card] += 1
            cat_counts[cat] += 1
            merch_counts[merch] += 1

    card_pos_sum = sum(v for v in card_totals.values() if v > 0)
    by_card = [
        {
            "card_company": card,
            "total": total,
            "count": card_counts[card],
            "pct": _share_pct(total, card_pos_sum),
        }
        for card, total in sorted(card_totals.items(), key=lambda kv: (-kv[1], kv[0]))
        if total != 0 or card_counts[card] > 0
    ]

    cat_pos_sum = sum(v for v in cat_totals.values() if v > 0)
    by_category = [
        {
            "category": cat,
            "total": total,
            "count": cat_counts[cat],
            "pct": _share_pct(total, cat_pos_sum),
        }
        for cat, total in sorted(cat_totals.items(), key=lambda kv: (-kv[1], kv[0]))
        if total != 0 or cat_counts[cat] > 0
    ]

    top_merchants = [
        {
            "merchant": merch,
            "total": total,
            "count": merch_counts[merch],
        }
        for merch, total in sorted(merch_totals.items(), key=lambda kv: (-kv[1], kv[0]))
        if total > 0
    ][:5]

    return by_card, by_category, top_merchants


def _prev_year_month(year: int, month: int) -> tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


def _prev_year_quarter(year: int, quarter: int) -> tuple[int, int]:
    if quarter == 1:
        return year - 1, 4
    return year, quarter - 1


def _recent_n_months(year: int, month: int, n: int = 6) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    y, m = year, month
    for _ in range(n):
        result.append((y, m))
        y, m = _prev_year_month(y, m)
    result.reverse()
    return result


def compute_analytics_summary(
    db: Database,
    year: int | None = None,
    month: int | None = None,
    quarter: int | None = None,
    card: str | None = None,
) -> dict[str, Any]:
    """Compute monthly, quarterly, and yearly analytics matching the exact API contract."""
    today = dt.date.today()
    sel_year = int(year) if year is not None else today.year
    sel_month = max(1, min(12, int(month) if month is not None else today.month))
    if quarter is not None:
        sel_quarter = max(1, min(4, int(quarter)))
    else:
        sel_quarter = (sel_month - 1) // 3 + 1

    settings = db.get_settings()
    budget = int(settings.get("monthly_budget", 0))

    # Fetch all transactions once (fast in-memory aggregation for thousands of rows).
    all_rows = db.fetch_transactions_for_years(years=None)
    card_filter = (card or "").strip()
    if card_filter:
        all_rows = [r for r in all_rows if (r.get("card_company") or "") == card_filter]

    # Index rows by (year, month), (year, quarter), year, and (year, month, day).
    ym_rows: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    yq_rows: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    y_rows: dict[int, list[dict[str, Any]]] = defaultdict(list)
    ymd_totals: dict[tuple[int, int, int], int] = defaultdict(int)

    ym_totals: dict[tuple[int, int], int] = defaultdict(int)
    ym_counts: dict[tuple[int, int], int] = defaultdict(int)
    yq_totals: dict[tuple[int, int], int] = defaultdict(int)
    yq_counts: dict[tuple[int, int], int] = defaultdict(int)
    y_totals: dict[int, int] = defaultdict(int)
    y_counts: dict[int, int] = defaultdict(int)

    for row in all_rows:
        ymd = _parse_ymd(row["tx_datetime"])
        if not ymd:
            continue
        ry, rm, rd = ymd
        rq = (rm - 1) // 3 + 1
        amt = int(row["amount"])
        is_approval = row["tx_type"] != "cancel"

        ym_rows[(ry, rm)].append(row)
        yq_rows[(ry, rq)].append(row)
        y_rows[ry].append(row)
        ymd_totals[(ry, rm, rd)] += amt

        ym_totals[(ry, rm)] += amt
        yq_totals[(ry, rq)] += amt
        y_totals[ry] += amt
        if is_approval:
            ym_counts[(ry, rm)] += 1
            yq_counts[(ry, rq)] += 1
            y_counts[ry] += 1

    # ------------------------------------------------------------------
    # 1. MONTHLY ANALYTICS
    # ------------------------------------------------------------------
    cur_m_rows = ym_rows[(sel_year, sel_month)]
    m_total = ym_totals[(sel_year, sel_month)]
    m_count = ym_counts[(sel_year, sel_month)]
    m_cancel_count = sum(1 for r in cur_m_rows if r["tx_type"] == "cancel")
    m_cancel_total = sum(int(r["raw_amount"]) for r in cur_m_rows if r["tx_type"] == "cancel")

    pm_year, pm_month = _prev_year_month(sel_year, sel_month)
    prev_month_total = ym_totals[(pm_year, pm_month)]
    prev_month_diff = m_total - prev_month_total
    prev_month_pct = calc_pct(m_total, prev_month_total)

    prev_y_same_m_total = ym_totals[(sel_year - 1, sel_month)]
    prev_y_same_m_diff = m_total - prev_y_same_m_total
    prev_y_same_m_pct = calc_pct(m_total, prev_y_same_m_total)

    days_in_month = calendar.monthrange(sel_year, sel_month)[1]
    if sel_year == today.year and sel_month == today.month:
        elapsed_days = max(1, today.day)
        daily_average = round(m_total / elapsed_days) if m_total != 0 else 0
        projected_total = round((m_total / elapsed_days) * days_in_month) if m_total != 0 else 0
    elif (sel_year, sel_month) < (today.year, today.month):
        daily_average = round(m_total / days_in_month) if m_total != 0 else 0
        projected_total = m_total
    else:
        daily_average = round(m_total / days_in_month) if m_total != 0 else 0
        projected_total = m_total

    budget_pct = round((m_total / budget) * 100.0, 1) if budget > 0 else None

    daily_series: list[dict[str, Any]] = []
    cur_cum = 0
    prev_cum = 0
    for day in range(1, days_in_month + 1):
        cur_day = ymd_totals[(sel_year, sel_month, day)]
        prev_day = ymd_totals[(pm_year, pm_month, day)]
        cur_cum += cur_day
        prev_cum += prev_day
        daily_series.append(
            {
                "day": day,
                "current": cur_day,
                "current_cum": cur_cum,
                "prev": prev_day,
                "prev_cum": prev_cum,
            }
        )

    recent_6_months = [
        {
            "year": ry,
            "month": rm,
            "label": f"{rm}월",
            "total": ym_totals[(ry, rm)],
            "count": ym_counts[(ry, rm)],
        }
        for ry, rm in _recent_n_months(sel_year, sel_month, 6)
    ]

    m_by_card, m_by_category, m_top_merchants = _build_breakdowns(cur_m_rows)
    m_eeum_summary = _build_eeum_summary(cur_m_rows, m_total)

    monthly_data = {
        "total": m_total,
        "count": m_count,
        "cancel_count": m_cancel_count,
        "cancel_total": m_cancel_total,
        "prev_month_total": prev_month_total,
        "prev_month_diff": prev_month_diff,
        "prev_month_pct": prev_month_pct,
        "prev_year_same_month_total": prev_y_same_m_total,
        "prev_year_same_month_diff": prev_y_same_m_diff,
        "prev_year_same_month_pct": prev_y_same_m_pct,
        "daily_average": daily_average,
        "projected_total": projected_total,
        "budget": budget,
        "budget_pct": budget_pct,
        "daily_series": daily_series,
        "recent_6_months": recent_6_months,
        "by_card": m_by_card,
        "by_category": m_by_category,
        "top_merchants": m_top_merchants,
        "eeum_summary": m_eeum_summary,
    }

    # ------------------------------------------------------------------
    # 2. QUARTERLY ANALYTICS
    # ------------------------------------------------------------------
    cur_q_rows = yq_rows[(sel_year, sel_quarter)]
    q_total = yq_totals[(sel_year, sel_quarter)]
    q_count = yq_counts[(sel_year, sel_quarter)]
    q_monthly_avg = round(q_total / 3) if q_total != 0 else 0

    pq_year, pq_quarter = _prev_year_quarter(sel_year, sel_quarter)
    prev_quarter_total = yq_totals[(pq_year, pq_quarter)]
    prev_quarter_diff = q_total - prev_quarter_total
    prev_quarter_pct = calc_pct(q_total, prev_quarter_total)

    prev_y_same_q_total = yq_totals[(sel_year - 1, sel_quarter)]
    prev_y_same_q_diff = q_total - prev_y_same_q_total
    prev_y_same_q_pct = calc_pct(q_total, prev_y_same_q_total)

    quarters_comparison = []
    for q in range(1, 5):
        cur_val = yq_totals[(sel_year, q)]
        prev_val = yq_totals[(sel_year - 1, q)]
        quarters_comparison.append(
            {
                "quarter": q,
                "label": f"{q}분기",
                "current_year": cur_val,
                "prev_year": prev_val,
                "diff_pct": calc_pct(cur_val, prev_val),
                "count": yq_counts[(sel_year, q)],
            }
        )

    q_start_month = (sel_quarter - 1) * 3 + 1
    months_in_quarter = [
        {
            "month": m,
            "label": f"{m}월",
            "total": ym_totals[(sel_year, m)],
            "prev_year_total": ym_totals[(sel_year - 1, m)],
            "count": ym_counts[(sel_year, m)],
        }
        for m in range(q_start_month, q_start_month + 3)
    ]

    q_by_card, q_by_category, q_top_merchants = _build_breakdowns(cur_q_rows)
    q_eeum_summary = _build_eeum_summary(cur_q_rows, q_total)

    quarterly_data = {
        "quarter": sel_quarter,
        "total": q_total,
        "count": q_count,
        "monthly_avg": q_monthly_avg,
        "prev_quarter_total": prev_quarter_total,
        "prev_quarter_diff": prev_quarter_diff,
        "prev_quarter_pct": prev_quarter_pct,
        "prev_year_same_quarter_total": prev_y_same_q_total,
        "prev_year_same_quarter_diff": prev_y_same_q_diff,
        "prev_year_same_quarter_pct": prev_y_same_q_pct,
        "quarters_comparison": quarters_comparison,
        "months_in_quarter": months_in_quarter,
        "by_card": q_by_card,
        "by_category": q_by_category,
        "top_merchants": q_top_merchants,
        "eeum_summary": q_eeum_summary,
    }

    # ------------------------------------------------------------------
    # 3. YEARLY ANALYTICS
    # ------------------------------------------------------------------
    cur_y_rows = y_rows[sel_year]
    y_total = y_totals[sel_year]
    y_count = y_counts[sel_year]
    active_months = today.month if sel_year == today.year else 12
    y_monthly_avg = round(y_total / max(1, active_months)) if y_total != 0 else 0

    prev_year_total = y_totals[sel_year - 1]
    prev_year_diff = y_total - prev_year_total
    prev_year_pct = calc_pct(y_total, prev_year_total)

    monthly_comparison = [
        {
            "month": m,
            "label": f"{m}월",
            "current_year": ym_totals[(sel_year, m)],
            "prev_year": ym_totals[(sel_year - 1, m)],
            "count": ym_counts[(sel_year, m)],
        }
        for m in range(1, 13)
    ]

    all_years = sorted(set(y_totals.keys()) | {sel_year})
    yearly_totals = [
        {
            "year": y,
            "total": y_totals[y],
            "count": y_counts[y],
        }
        for y in all_years
    ]

    y_by_card, y_by_category, y_top_merchants = _build_breakdowns(cur_y_rows)
    y_eeum_summary = _build_eeum_summary(cur_y_rows, y_total)

    yearly_data = {
        "year": sel_year,
        "total": y_total,
        "count": y_count,
        "monthly_avg": y_monthly_avg,
        "prev_year_total": prev_year_total,
        "prev_year_diff": prev_year_diff,
        "prev_year_pct": prev_year_pct,
        "monthly_comparison": monthly_comparison,
        "yearly_totals": yearly_totals,
        "by_card": y_by_card,
        "by_category": y_by_category,
        "top_merchants": y_top_merchants,
        "eeum_summary": y_eeum_summary,
    }

    return {
        "period": {
            "year": sel_year,
            "month": sel_month,
            "quarter": sel_quarter,
        },
        "monthly": monthly_data,
        "quarterly": quarterly_data,
        "yearly": yearly_data,
    }
