"""What is worth telling a person, and how it is worded. Pure functions: no database, no network.

Rules of the alert path (decided 2026-12-03 with the plan's wording "immediate email, push later"):
  * Who: sync trouble (stale copy, silent worker) goes to the ICX admin; a new HIGH finding goes to management and reviewers.
  * Once per episode: the same trouble is told once to each person. A new stale streak, a new silence or a new finding is a new episode.
  * Demo findings never trigger an alert. Findings older than FINDING_FRESH_HOURS are not news.
  * The email carries no figure, no name and no amount: only what kind of trouble, how many, and a link to the screen that handles it.
"""

import datetime as dt
from dataclasses import dataclass

from app.permissions import Role

FINDING_FRESH_HOURS = 24

AUDIENCE: dict[str, tuple[Role, ...]] = {
    "stale": (Role.ICX_ADMIN,),
    "worker_silent": (Role.ICX_ADMIN,),
    "finding_high": (Role.MANAGEMENT, Role.REVIEWER),
}
PATH = {"stale": "/sync", "worker_silent": "/sync", "finding_high": "/alerts"}


@dataclass(frozen=True)
class Condition:
    kind: str
    episode: str  # what makes it a NEW trouble: the start of the stale streak, the last heartbeat, the finding id

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.episode}"


def conditions(*, stale_since: dt.datetime | None, stale: bool, heartbeat_at: dt.datetime | None, now: dt.datetime,
               silent_minutes: int, high_finding_ids: list[str]) -> list[Condition]:
    out: list[Condition] = []
    if stale and stale_since is not None:
        out.append(Condition("stale", stale_since.isoformat()))
    if heartbeat_at is not None and now - heartbeat_at > dt.timedelta(minutes=silent_minutes):
        out.append(Condition("worker_silent", heartbeat_at.isoformat()))
    out += [Condition("finding_high", fid) for fid in high_finding_ids]
    return out


TEXT = {
    "en": {
        "subject": "Virtual Office: {n} alert(s) need a person",
        "intro": "Something needs a person.",
        "stale": "The copy of the books does not match the source. Writes are paused.",
        "worker_silent": "The sync worker has not reported for a while.",
        "finding_high": "{n} new high-priority finding(s) wait for a decision.",
        "open": "Open:",
        "footer": "This message holds no figures. Sign in to see the details.",
    },
    "ar": {
        "subject": "المكتب الافتراضي: {n} تنبيه يحتاج إلى شخص",
        "intro": "هناك ما يحتاج إلى شخص.",
        "stale": "نسخة الدفاتر لا تطابق المصدر. الكتابة متوقفة.",
        "worker_silent": "لم يُبلّغ عامل المزامنة منذ فترة.",
        "finding_high": "{n} ملاحظة عالية الأولوية جديدة تنتظر قراراً.",
        "open": "افتح:",
        "footer": "هذه الرسالة لا تحتوي أي أرقام. سجّل الدخول لرؤية التفاصيل.",
    },
}


def render(kinds: list[str], lang: str, app_url: str) -> tuple[str, str]:
    """(subject, body) for one person: one line per kind, findings counted. Arabic is a draft until a native reads it."""
    t = TEXT.get(lang, TEXT["ar"])
    counts: dict[str, int] = {}
    for k in kinds:
        counts[k] = counts.get(k, 0) + 1
    lines = [t["intro"], ""]
    base = app_url.rstrip("/")
    for kind in ("stale", "worker_silent", "finding_high"):
        if kind in counts:
            lines.append("- " + t[kind].format(n=counts[kind]))
            if base:
                lines.append(f"  {t['open']} {base}{PATH[kind]}")
    lines += ["", t["footer"]]
    return t["subject"].format(n=len(kinds)), "\n".join(lines)
