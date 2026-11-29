# vo-api

Virtual Accountant Office API. FastAPI, PostgreSQL, JWT auth with four roles.

## Run locally

Easiest: everything in Docker (Postgres, migrations, API and web app), see "Run it in Docker" in the repo README
(`/Users/ilham/Runway/Work/al-maharat-vao/vao/README.md`). Without Docker:

    cd /Users/ilham/Runway/Work/al-maharat-vao/vao/vo-api
    cp .env.example .env        # then fill VO_JWT_SECRET (see the comment in the file)
    uv sync
    uv run alembic upgrade head
    uv run python -m app.cli create-user --email you@example.com --name "Your Name" --role icx_admin
    uv run uvicorn app.main:app --reload

For plain http on localhost set `VO_COOKIE_SECURE=false`.
If `uv run` says "Failed to spawn: uvicorn" or `alembic` finds no tables, the `.venv` was made before the folder moved (its scripts
point at the old path): `rm -rf .venv && uv sync`.

## Tests

    uv run pytest

Tests use in-memory SQLite and never reach Postgres, the network or a model.

## Ask the Accountant (app/chat)

`POST /chat` and `GET /chat/status`. Off unless `VO_CHAT_ENABLED=true`, `VO_ANTHROPIC_API_KEY` and `VO_SYNC_MIRROR_*` are all set (else 503).
One agent calls fixed metrics (app/chat/metrics.py) over the mirror, read-only, and returns the answer with each metric's source query.
Question text is never audited (counts only). Design and state: `plans/chat-design.md` in the client folder. Tests use a fake model and mirror.

## Auth design

- Login returns a short access token (15 min) in the JSON body. Keep it in memory in the web app.
- The refresh token (7 days) is an httpOnly, SameSite=Strict cookie scoped to `/auth`. It rotates on
  every refresh. Replaying a used one ends every session of that user.
- The role is read from the database on each request, so a role change or deactivation applies at once.
- 5 failed logins lock the account for 15 minutes. Unknown email and wrong password give the same answer.
- No open sign-up. Users are created by an ICX admin (`/admin/users`) or by the CLI.
- API and web app must share the same site (for example `vo-api.example.com` and `vo.example.com`),
  otherwise the SameSite=Strict refresh cookie is not sent.

## Roles

See `progress/notes/roles-from-plan-v2.1.md` in the client folder and `app/permissions.py`.
