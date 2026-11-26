# VAO: Virtual Accountant Office (product repo)

One codebase, one deployment per client. Nothing in this repo is specific to a client.

| Folder | What |
|---|---|
| `vao-api/` | FastAPI backend (PostgreSQL, JWT auth, roles). See its README. |
| `vao-app/` | Next.js web app, Arabic (RTL) default, English switch. See its README. |
| `deploy/` | Docker Compose, Caddy, deploy and backup scripts, RUNBOOK.md. |
| `client-template/` | The empty folder skeleton to copy for each new client (the cookie cutter). |

## Rules that keep it replicable

- No client name, domain, company detail or business rule in the code. Per-client values are
  environment variables (`deploy/.env.example`, `vao-app/.env.example`) or database content.
- Releases are git tags (`v0.1.0`). One tag deploys API, app and deploy files together.
- The client's material (their scope documents, notes, chosen domain, server details, rules and
  knowledge content) lives in that client's own folder, not here.

## New client

1. Copy `client-template/` to `/Users/ilham/Runway/Work/<Client>-VAO/` and fill in `client/client.md`.
2. Create the server and DNS following `deploy/RUNBOOK.md`; record the values in `client/deploy-notes.md`.
3. Deploy a tag. Create the first admin with the CLI.
4. Anything the client needs that the product cannot yet do becomes a product change, made here
   for everyone, not a fork.

Not built yet (add when client two shows what actually varies): per-client language-pack overrides,
a second ERP connector, any multi-tenant feature.
