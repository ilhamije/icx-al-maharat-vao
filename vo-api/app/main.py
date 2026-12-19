import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import activity, audit_log, auth, boards, briefing, chat, control, dashboards, executive, findings, invoices, jobs, kpis, messenger, missions, opens, permissions, pulse, receivables, review, rules, spend, sync, users

log = logging.getLogger("vo.alerts")


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Starts the alert loop only when the alert path is switched on and configured (VO_ALERTS_ENABLED + SMTP); otherwise nothing runs."""
    from app.alerts.mail import build_mailer
    from app.alerts.service import run_forever
    from app.db import get_sessionmaker

    mailer = build_mailer(get_settings())
    stop, task = asyncio.Event(), None
    if mailer is not None:
        log.info("alert path on: email")
        task = asyncio.create_task(run_forever(get_sessionmaker(), get_settings(), mailer, stop))
    yield
    stop.set()
    if task is not None:
        await task


app = FastAPI(title="Virtual Office API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(findings.router)
app.include_router(review.router)
app.include_router(rules.router)
app.include_router(audit_log.router)
app.include_router(sync.router)
app.include_router(activity.router)
app.include_router(chat.router)
app.include_router(dashboards.router)
app.include_router(executive.router)
app.include_router(pulse.router)
app.include_router(boards.router)
app.include_router(briefing.router)
app.include_router(receivables.router)
app.include_router(invoices.router)
app.include_router(jobs.router)
app.include_router(spend.router)
app.include_router(control.router)
app.include_router(kpis.router)
app.include_router(opens.router)
app.include_router(permissions.router)
app.include_router(missions.router)
app.include_router(messenger.router)


@app.get("/health", tags=["meta"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
