from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VO_", env_file=".env", extra="ignore")

    database_url: str
    jwt_secret: str
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cookie_secure: bool = True
    cors_origins: str = "http://localhost:3000"

    max_failed_logins: int = 5
    lockout_minutes: int = 15
    # A refresh token rotated this recently may be presented once more (two tabs refreshing
    # together). It then gets an access token only, no new refresh token.
    refresh_grace_seconds: int = 10

    # The sync worker (app/sync/worker.py). Empty source or mirror settings = the worker idles and says so.
    sync_source_url: str = ""
    sync_source_db: str = ""
    sync_source_key: SecretStr = SecretStr("")
    sync_mirror_url: str = ""
    sync_mirror_db: str = ""
    sync_mirror_key: SecretStr = SecretStr("")
    sync_light_minutes: int = 20
    sync_full_at: str = "02:00"  # local time of the nightly full pass (with the proof and the drift pass)
    sync_tz: str = "Asia/Riyadh"
    sync_full_window_hours: int = 6  # a full pass missed by more than this waits for the next night
    sync_retry_minutes: int = 10  # after a failed run
    sync_poll_seconds: int = 30
    sync_auto_bootstrap: bool = False  # false: the first load starts only when an ICX admin asks for it
    sync_activities: bool = False  # also copy the to-dos (mail.activity) on contacts, entries and payments; needs vo_core with import_activities

    # Ask the Accountant (app/chat). Off until a key is set AND chat_enabled is true. It reads the mirror only (VO_SYNC_MIRROR_*),
    # through read-only methods, and sends the question and the metric results to the model: grouped totals, and while
    # chat_documents_enabled is on also single documents (invoices and bills with their lines and payments, statement lines).
    chat_enabled: bool = False
    # The chat's document tools (find_invoices, invoice, statement; plans/invoices-design.md). Off by default (2026-12-18, review): they send
    # customer and supplier names, amounts and line descriptions to the model provider, which plans/close-owner-gap-plan.md S2 keeps off until
    # Ilham records his yes. While off the three tools are not offered and the model is told single invoices cannot be answered yet. The
    # Invoices screen does not depend on it: it uses no model.
    chat_documents_enabled: bool = False
    anthropic_api_key: SecretStr = SecretStr("")
    chat_model: str = "claude-sonnet-5-5"
    chat_max_steps: int = 6  # model calls per question
    # The chat's missions and reminders (app/chat/actions.py, 2026-12-18). Off: the propose tools are not offered and a card still on a screen
    # cannot be confirmed (dismissing one still works), while the chat itself keeps answering. Read by the api only.
    chat_actions_enabled: bool = True
    chat_max_tokens: int = 1500
    chat_timeout_seconds: float = 60.0
    demo_mode: bool = False  # a DEMO instance: the Office floor may animate clearly labelled sample activity. Never set on an instance with real data.
    chat_retention_days: int = 90  # a conversation idle this long is deleted (content and all); the audit log keeps only that it happened

    # The team messenger: a message is deleted this many days after it was sent, by the worker, once a day (D3, 2026-12-17: 365 until the client decides).
    messenger_retention_days: int = Field(365, ge=1)

    # The spend caps (app/spend.py), in Saudi riyals of model usage (Anthropic bills in dollars; app/chat/prices.py converts at the fixed 3.75).
    # The SOW (S15, "Spend this month, cap per department") asks for a monthly cap per department; the office-wide daily cap is a guard against a
    # runaway loop burning a month in an hour (decided 2026-12-14). Days and months follow sync_tz. A department not listed gets
    # spend_default_monthly_sar. A cap of 0 stops every paid call it covers. Env example: VO_SPEND_DEPARTMENT_MONTHLY_SAR='{"bi": 225}'.
    # The amounts are first defaults (2026-12-14: the earlier 60 / 20 / 10 US dollars in riyals), to be confirmed with the client.
    spend_department_monthly_sar: dict[str, float] = {"bi": 225.0}
    spend_default_monthly_sar: float = 75.0
    spend_office_daily_sar: float = 37.5

    # The alert path (app/alerts). Off until VO_ALERTS_ENABLED is true AND an SMTP host and a from address are set; nothing is queued while it is off,
    # so switching it on never sends old news. Email only for now (push is not built).
    alerts_enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = ""
    smtp_starttls: bool = True
    app_url: str = ""  # the link in the email, e.g. https://vo.al-maharat.com
    alerts_poll_seconds: int = 60
    alerts_worker_silent_minutes: int = 10  # the worker must be silent this long before anyone is told (the activity page says "silent" after 3)
    alerts_retry_minutes: int = 10
    alerts_max_attempts: int = 3
    alerts_expire_hours: int = 24  # a notice still unsent after this is dropped: old news is never sent
    alerts_backup_hours: int = 26  # the nightly backup (02:30 UTC) is overdue after this: one night plus two hours of slack (app/backups.py)

    # Routines (app/routines, plans/routines-design.md, 2026-12-18): the morning briefing and other office work a manager approved, run by the
    # api at their local time. Off by default: while false the scheduler does not start, nothing runs by itself and "Run now" answers 503.
    # Setting up and approving routines works either way. Needs the mirror (VO_SYNC_MIRROR_*) as well. No model, no cost.
    routines_enabled: bool = False

    @property
    def routines_ready(self) -> bool:
        """The scheduler may run: switched on and the mirror can be read."""
        return self.routines_enabled and self.mirror_ready

    @property
    def alerts_ready(self) -> bool:
        return self.alerts_enabled and bool(self.smtp_host and self.smtp_from)

    @property
    def mirror_ready(self) -> bool:
        """The mirror can be read (dashboards need no model and no key)."""
        return bool(self.sync_mirror_url and self.sync_mirror_db and self.sync_mirror_key.get_secret_value())

    @property
    def chat_ready(self) -> bool:
        return self.chat_enabled and bool(self.anthropic_api_key.get_secret_value()) and bool(
            self.sync_mirror_url and self.sync_mirror_db and self.sync_mirror_key.get_secret_value())

    @property
    def sync_configured(self) -> bool:
        return all([self.sync_source_url, self.sync_source_db, self.sync_source_key.get_secret_value(),
                    self.sync_mirror_url, self.sync_mirror_db, self.sync_mirror_key.get_secret_value()])

    @field_validator("jwt_secret")
    @classmethod
    def _secret_long_enough(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("VO_JWT_SECRET must be at least 32 characters")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
