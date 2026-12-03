from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import activity, audit_log, auth, chat, dashboards, findings, jobs, review, rules, sync, users

app = FastAPI(title="Virtual Accountant Office API", version="0.1.0")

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
app.include_router(jobs.router)


@app.get("/health", tags=["meta"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
