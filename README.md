# VAO: Virtual Office (product repo)

One codebase, one deployment per client. Nothing in this repo is specific to a client.

| Folder | What |
|---|---|
| `vo-api/` | FastAPI backend (PostgreSQL, JWT auth, roles). See its README. |
| `vo-app/` | Next.js web app, Arabic (RTL) default, English switch. See its README. |
| `deploy/` | Docker Compose, Caddy, deploy and backup scripts, RUNBOOK.md. |
| `client-template/` | The empty folder skeleton to copy for each new client (the cookie cutter). |

## Rules that keep it replicable

- No client name, domain, company detail or business rule in the code. Per-client values are
  environment variables (`deploy/.env.example`, `vo-app/.env.example`) or database content.
- Releases are git tags (`v0.1.0`). One tag deploys API, app and deploy files together.
- The client's material (their scope documents, notes, chosen domain, server details, rules and
  knowledge content) lives in that client's own folder, not here.

## New client

1. Copy `client-template/` to `/Users/ilham/Runway/Work/<client>-vao/` and fill in `client/client.md`.
2. Create the server and DNS following `deploy/RUNBOOK.md`; record the values in `client/deploy-notes.md`.
3. Deploy a tag. Create the first admin with the CLI.
4. Anything the client needs that the product cannot yet do becomes a product change, made here
   for everyone, not a fork.

Not built yet (add when client two shows what actually varies): per-client language-pack overrides,
a second ERP connector, any multi-tenant feature.

## Run it in Docker (local, plain http)

Postgres, migrations, the API (http://localhost:8000) and the web app (http://localhost:3000), nothing to install but Docker.
The first build takes about 4 minutes.

    cd /Users/ilham/Runway/Work/al-maharat-vao/vao/deploy
    docker compose -f docker-compose.local.yml -p vo-local up -d --build
    docker compose -f docker-compose.local.yml -p vo-local exec api python -m app.cli create-user \
      --email you@example.com --name "Your Name" --role reviewer
    # then open http://localhost:3000

Other roles: run `create-user` again with `--role management`, `auditor`, `staff` (the team messenger and My settings only) or `icx_admin` (only the ICX admin sees "Sync status").
After a code change: the same `up -d --build`. Stop: `down` (keeps the data) or `down -v` (deletes it).
Ports busy? Set `VO_LOCAL_APP_PORT` and `VO_LOCAL_API_PORT` in the shell before `up` (rebuild with `--build`).
Ask the Accountant is off locally until you fill `deploy/.env` (copy `deploy/.env.example` with `cp -n`; git-ignored): `VO_CHAT_ENABLED=true`, `VO_ANTHROPIC_API_KEY` and the three `VO_SYNC_MIRROR_*` values (a local mirror is the Odoo stack in `vo-core/dev`: database `demo_mirror`, URL `http://host.docker.internal:8169`, a one-day key from `scripts/demo_apikey.py`). Then recreate the api: `docker compose -f docker-compose.local.yml -p vo-local up -d --force-recreate api`. `create-user` rejects reserved domains such as `.test`; use `example.com`.
This stack has fixed dev secrets and no HTTPS: it is for your machine only, never a server (see `deploy/RUNBOOK.md`).
