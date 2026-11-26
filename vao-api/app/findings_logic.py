"""Severity from the risk score. Defaults are the plan's "Alert handling" table (v2.1): high 75+,
medium 40-74, low under 40. The Knowledge and Rules screen can change them (stored in app_settings);
every caller reads them through load_thresholds so a change applies at once."""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

Severity = Literal["high", "medium", "low"]
DEFAULT_HIGH_MIN = 75
DEFAULT_MEDIUM_MIN = 40
THRESHOLDS_KEY = "severity_thresholds"

DECISIONS = ("valid", "error", "fraud")  # valid = the entry is fine, the alert was a false alarm


@dataclass(frozen=True)
class Thresholds:
    high_min: int = DEFAULT_HIGH_MIN
    medium_min: int = DEFAULT_MEDIUM_MIN

    def valid(self) -> bool:
        return 1 <= self.medium_min < self.high_min <= 100


DEFAULT_THRESHOLDS = Thresholds()


async def load_thresholds(session: AsyncSession) -> Thresholds:
    from app.models import AppSetting  # local import: models import nothing from here, keep it that way

    row = (await session.execute(select(AppSetting).where(AppSetting.key == THRESHOLDS_KEY))).scalar_one_or_none()
    if row is None:
        return DEFAULT_THRESHOLDS
    th = Thresholds(int(row.value["high_min"]), int(row.value["medium_min"]))
    return th if th.valid() else DEFAULT_THRESHOLDS


def severity_of(score: int, th: Thresholds = DEFAULT_THRESHOLDS) -> Severity:
    if score >= th.high_min:
        return "high"
    if score >= th.medium_min:
        return "medium"
    return "low"


def score_range(severity: Severity, th: Thresholds = DEFAULT_THRESHOLDS) -> tuple[int, int]:
    """Inclusive (low, high) bounds of the score for a severity."""
    return {
        "high": (th.high_min, 100),
        "medium": (th.medium_min, th.high_min - 1),
        "low": (0, th.medium_min - 1),
    }[severity]
