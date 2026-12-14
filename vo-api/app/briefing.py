"""The daily executive briefing (SOW S17, Al-Maharat-Virtual-Office-Scope-of-Work_december.html "Daily Executive Briefing"), first version:
the figures only. Every number comes from the chat's fixed metrics over the mirror (app/chat/metrics.py), so a briefing figure is the same number
as on the Overview and in the chat. No model writes or picks anything: the headlines are sentences filled in from these figures on the screen.

What the SOW's briefing has that this one cannot have yet, and the screen says so: containers (no shipments in the mirror), open missions (no
mission engine), the "decisions needed" owners and deadlines (decisions come from open findings, which have neither), the 07:30 delivery, the
voice brief, the messenger digest and the WhatsApp nudge. PDF: the page prints in either language.
"""

import datetime as dt
from typing import Any

from app.chat.mirror import Mirror
from app.dashboards_logic import _run, _span, change_percent, period_range

OVERDUE = ("1_30", "31_60", "61_90", "over_90")  # the aging buckets past their due date (metrics.AGING_BUCKETS)
TOP_DEBTORS = 10
TOLERANCE = 0.005 * (TOP_DEBTORS + 1)  # rows are rounded to two decimals


def number(today: dt.date) -> str:
    """The document number printed on the briefing, as the SOW writes it: EB-2026-12-08."""
    return f"EB-{today.isoformat()}"


def share(part: float, whole: float) -> float | None:
    """part of whole in percent; None when it means nothing (nothing to divide, or a part larger than the whole)."""
    if whole <= 0 or part < 0 or part > whole + TOLERANCE:
        return None
    return min(100.0, round(100 * part / whole, 1))


def figures(mirror: Mirror, today: dt.date) -> dict[str, Any]:
    """Month to date against the same days of last month (the Overview's "this month" period), and receivables now. Seven metric calls."""
    start, end, p_start, p_end = period_range("this_month", today)
    sales = _run(mirror, "sales", _span(start, end))
    sales_prev = _run(mirror, "sales", _span(p_start, p_end))
    collected = _run(mirror, "collections", _span(start, end))
    collected_prev = _run(mirror, "collections", _span(p_start, p_end))
    receivables = _run(mirror, "receivables", {})
    aging = _run(mirror, "receivables_aging", {"as_of": today.isoformat()})
    debtors = _run(mirror, "receivables_aging", {"group_by": "partner", "limit": TOP_DEBTORS, "as_of": today.isoformat()})

    def first(result: dict, key: str) -> float:
        return float(result["rows"][0][key]) if result["rows"] else 0.0

    s, s_prev, s_tax = first(sales, "before_tax"), first(sales_prev, "before_tax"), first(sales, "with_tax")
    c, c_prev = first(collected, "collected"), first(collected_prev, "collected")
    overdue = round(sum(float(r["open_amount"]) for r in aging["rows"] if r["group"] in OVERDUE), 2)
    top = round(sum(float(r["overdue_amount"]) for r in debtors["rows"]), 2)
    return {
        "from": start, "to": end, "previous_from": p_start, "previous_to": p_end,
        "sales": {"value": round(s, 2), "with_tax": round(s_tax, 2), "previous": round(s_prev, 2), "change_pct": change_percent(s, s_prev)},
        # collected against what was invoiced this month WITH VAT (a payment includes the VAT), the SOW's "94% of billed". Not capped: collecting
        # more than this month's invoices (older ones being paid) is a true and useful figure
        "collected": {"value": round(c, 2), "previous": round(c_prev, 2), "change_pct": change_percent(c, c_prev),
                      "of_invoiced_pct": round(100 * c / s_tax, 1) if s_tax > 0 else None},
        "receivables": {"open": round(first(receivables, "open_amount"), 2), "overdue": overdue,
                        "top_debtors": len(debtors["rows"]), "top_debtors_share_pct": share(top, overdue) if overdue > 0 else None,
                        "more_debtors": bool(debtors["truncated"])},
        "evidence": [sales, sales_prev, collected, collected_prev, receivables, aging, debtors],
    }
