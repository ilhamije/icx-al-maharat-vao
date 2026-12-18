"""Is the app database being backed up? Read from what the backup itself writes, never guessed from a schedule.

deploy/scripts/backup.sh records each finished backup in app_settings["last_backup"] = {"at", "file", "bytes", "offsite"} (the SQL is
deploy/scripts/record-backup.sql). The API cannot see the backup folder on the host, so this row is the only proof it has.
Watching starts at app_settings["backup_watch_since"] (written by migration 0015): until a backup is recorded, "no backup" only counts as
trouble once the deploy is older than the allowed age, so the first night after a deploy is not an alarm.

States: ok (recent, copied off the server) | warn (recent, on this server only) | bad (too old, or none since watching began past the allowed
age) | unknown (none recorded yet, still within the allowed age, or watching has not begun).
"""

import datetime as dt
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppSetting, as_utc

KEY = "last_backup"
WATCH_KEY = "backup_watch_since"


@dataclass(frozen=True)
class Backup:
    state: str
    at: dt.datetime | None = None  # the last recorded backup
    offsite: bool = False
    watch_since: dt.datetime | None = None

    @property
    def episode(self) -> str | None:
        """What makes a NEW trouble for the alert path: the last good backup it is measured from (or the start of watching). None = no trouble."""
        if self.state != "bad":
            return None
        return self.at.isoformat() if self.at else f"none:{self.watch_since.isoformat() if self.watch_since else ''}"


def _time(row: AppSetting | None) -> dt.datetime | None:
    if row is None or not isinstance(row.value, dict):
        return None
    try:
        return as_utc(dt.datetime.fromisoformat(str(row.value.get("at"))))
    except (TypeError, ValueError):
        return None


def judge(*, at: dt.datetime | None, offsite: bool, watch_since: dt.datetime | None, now: dt.datetime, max_age_hours: int) -> Backup:
    limit = dt.timedelta(hours=max_age_hours)
    if at is not None:
        if now - at > limit:
            return Backup("bad", at, offsite, watch_since)
        return Backup("ok" if offsite else "warn", at, offsite, watch_since)
    if watch_since is not None and now - watch_since > limit:
        return Backup("bad", None, False, watch_since)
    return Backup("unknown", None, False, watch_since)


async def read(session: AsyncSession, now: dt.datetime, max_age_hours: int) -> Backup:
    last = await session.get(AppSetting, KEY)
    watch = await session.get(AppSetting, WATCH_KEY)
    offsite = bool(last.value.get("offsite")) if last is not None and isinstance(last.value, dict) else False
    return judge(at=_time(last), offsite=offsite, watch_since=_time(watch), now=now, max_age_hours=max_age_hours)
