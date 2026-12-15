"""The pulse of the day on the Dashboard (the design handoff's home screen, "pulse of the day"): sales and money collected today, each with
yesterday beside it. Same fixed metrics as every other figure (app/chat/metrics.py), no model. The handoff's other two pulse figures (open
customer conversations, shipments on the road) have no data in the office, so they are left out."""

import datetime as dt
from typing import Any

from app.chat.mirror import Mirror
from app.dashboards_logic import _run, _span


def _first(result: dict[str, Any], key: str) -> float:
    return float(result["rows"][0][key]) if result["rows"] else 0.0


def figures(mirror: Mirror, today: dt.date) -> dict[str, Any]:
    """Four metric calls: sales (before tax, posted invoices less credit notes) and money collected (with tax), today and yesterday."""
    yesterday = today - dt.timedelta(days=1)
    sales, sales_y = _run(mirror, "sales", _span(today, today)), _run(mirror, "sales", _span(yesterday, yesterday))
    paid, paid_y = _run(mirror, "collections", _span(today, today)), _run(mirror, "collections", _span(yesterday, yesterday))

    def day(cur: dict, prev: dict, key: str, count: str) -> dict[str, Any]:
        return {"value": round(_first(cur, key), 2), "count": int(_first(cur, count)),
                "yesterday": round(_first(prev, key), 2), "yesterday_count": int(_first(prev, count))}

    return {
        "date": today, "yesterday": yesterday,
        "sales": day(sales, sales_y, "before_tax", "documents"),
        "collected": day(paid, paid_y, "collected", "payments"),
    }
