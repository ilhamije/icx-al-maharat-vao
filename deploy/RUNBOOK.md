# Deploying the Virtual Office on DigitalOcean

One server, Docker Compose, Caddy for HTTPS. Everything below is done by you: nothing here has been
run against DigitalOcean, Cloudflare or GitHub. The stack itself was tested locally with Docker
(build, migrations, login through Caddy, cookie between the two subdomains, backup).

This runbook is generic: one deployment per client. The client's own values (domain, region, server IP,
names, backup space) are written in that client's folder, in `client/deploy-notes.md`
(template: `/Users/ilham/Runway/Work/al-maharat-vao/vao/client-template`). Below, `<app-host>` and `<api-host>` are
that client's two host names.

Folder: `/Users/ilham/Runway/Work/al-maharat-vao/vao/deploy`

## 0. Decide first

| Decision | Recommendation | Why |
|---|---|---|
| Domain | two subdomains of one parent domain, `<app-host>` and `<api-host>` | They share one site, which the refresh cookie (SameSite=Strict) needs. If the domain belongs to the client, keep the DNS access in your hands. |
| Region | Frankfurt (FRA1) or Bangalore (BLR1). DigitalOcean has no Middle East region. | Not measured. Pick one, test the speed from the client's city, move if bad. |
| Size | 2 vCPU / 4 GB RAM, regular droplet, Ubuntu 24.04 LTS | The Next.js build needs about 2 GB. Check current DigitalOcean prices yourself. |
| Repo | one product repo (`vao`) holding vo-api, vo-app and deploy | One tag deploys all three together. Client-specific files are never in it. |
| Off-site backups | a DigitalOcean Space (or any S3 storage) used through `rclone` | Lesson from the AWS suspension: a backup only on the server dies with the server. |

## 1. Create the droplet (DigitalOcean control panel)

1. Create droplet: Ubuntu 24.04, the size above, your region, **SSH key** login only (no root password).
2. Turn on **Monitoring** and **Backups** (weekly snapshots) for the droplet. Snapshots are not a
   replacement for step 9.
3. Create a **Cloud Firewall** and attach it: inbound TCP 22 from your own IP only, TCP 80 and 443 from
   anywhere, nothing else. Outbound: allow all.
   Docker publishes ports around `ufw`, so the cloud firewall is the real barrier. The compose file
   publishes only 80 and 443 (Caddy). Postgres, the API and the app are never published.

## 2. Prepare the server (SSH in as root once)

    adduser --disabled-password --gecos "" deploy
    usermod -aG sudo deploy
    mkdir -p /home/deploy/.ssh && cp ~/.ssh/authorized_keys /home/deploy/.ssh/ && \
      chown -R deploy:deploy /home/deploy/.ssh
    echo "deploy ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/deploy

    # swap, so the build cannot run out of memory
    fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
    echo "/swapfile none swap sw 0 0" >> /etc/fstab

    apt-get update && apt-get -y upgrade
    apt-get -y install unattended-upgrades git rclone
    # Docker: follow https://docs.docker.com/engine/install/ubuntu/ (apt repository method)
    usermod -aG docker deploy

    # then forbid root and password SSH login
    sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin no/; s/^#\?PasswordAuthentication.*/PasswordAuthentication no/' \
      /etc/ssh/sshd_config && systemctl reload ssh

Log in as `deploy` from now on.

## 3. Give the server read access to the private repo

On the server, as `deploy`, create a key (a deploy key is read-only and limited to one repo):

    ssh-keygen -t ed25519 -f ~/.ssh/vao -N "" -C "vao deploy"

On GitHub: the repo > Settings > Deploy keys > Add deploy key, paste `~/.ssh/vao.pub`, leave
"Allow write access" **off**. Then tell SSH to use it:

    cat >> ~/.ssh/config <<'EOF'
    Host gh-vao
      HostName github.com
      User git
      IdentityFile ~/.ssh/vao
      IdentitiesOnly yes
    EOF
    chmod 600 ~/.ssh/config

Clone (replace `<owner>` with the GitHub owner of the product repo):

    sudo mkdir -p /opt/vao && sudo chown deploy:deploy /opt/vao
    git clone git@gh-vao:<owner>/vao.git /opt/vao

## 4. DNS (Cloudflare)

In the client's zone add two **A** records pointing to the droplet's IP: the `<app-host>` and `<api-host>` names.
First check that no Cloudflare Worker route on that zone is a wildcard such as `*.example.com/*`;
it would catch these hosts before they reach the droplet. Set them to **DNS only** (grey
cloud) for the first deploy so Caddy can get its Let's Encrypt certificate. Afterwards you may turn the
orange proxy on; if you do, set Cloudflare SSL/TLS mode to **Full (strict)**.

## 5. Configure

    cd /opt/vao/deploy
    cp .env.example .env && chmod 600 .env
    nano .env

Fill in: two generated secrets (the command is in the file), the two host names, the two full URLs
(`https://<app-host>` and `https://<api-host>`), the optional client name for the login page, and
`VO_COOKIE_SECURE=true`. Never commit `.env`. A copy of the finished values (without the secrets) goes in the
client's `client/deploy-notes.md`.

## 6. Release and deploy

Deploys use git tags only. On your Mac, after your own commit and push:

    git tag v0.1.0 && git push origin v0.1.0

On the server:

    cd /opt/vao/deploy
    ./scripts/deploy.sh v0.1.0

The script takes a backup, checks out the tag (the whole repo, so API and app move together), builds,
starts (the migration runs first), waits for both services to report healthy and appends the tag to
`DEPLOYED`. The first Next.js build takes a few minutes.

Caddy fetches the certificates on the first request to each host name. If it fails, check that DNS is
grey-cloud and that ports 80 and 443 are open: `docker compose logs --tail=50 caddy`.

## 7. Create the first ICX admin

    cd /opt/vao/deploy
    docker compose run --rm api python -m app.cli create-user \
      --email you@your-domain --name "Your Name" --role icx_admin

It asks for the password on the terminal (12 characters minimum). Then open `https://<app-host>`,
sign in, and create the other users in the Admin screen.

## 8. Verify

- `https://<api-host>/health` returns `{"status":"ok"}`.
- Sign in, reload the page: you stay signed in. Switch Arabic/English.
- From your Mac: `nc -z <droplet-ip> 5432` and `nc -z <droplet-ip> 8000` must both **fail**.
- After a login, check the recorded IP is yours, not a 172.x address:
  `docker compose exec -T postgres psql -U vo -d vo -c "select event, ip from audit_events order by id desc limit 3"`

## 9. Backups (do this before real data goes in)

Off-site target: create a DigitalOcean Space, make an access key, then on the server:

    rclone config        # new remote, type s3, provider DigitalOcean Spaces, name it "vospace"
    echo 'VO_BACKUP_REMOTE=vospace:your-space-name/vao' >> /opt/vao/deploy/.env
    sudo mkdir -p /var/backups/vo && sudo chown deploy:deploy /var/backups/vo
    /opt/vao/deploy/scripts/backup.sh          # run once by hand, check it says "copied off-site"

Nightly at 02:30 server time:

    ( crontab -l 2>/dev/null; echo '30 2 * * * /opt/vao/deploy/scripts/backup.sh >> /var/log/vo-backup.log 2>&1' ) | crontab -
    sudo touch /var/log/vo-backup.log && sudo chown deploy:deploy /var/log/vo-backup.log

The script keeps 14 days on the server and copies every dump to the Space. Dumps are not encrypted by
the script; enable server-side encryption on the Space or encrypt with `rclone crypt`.

Each finished backup is also recorded in the office's own database (`scripts/record-backup.sql`, key
`last_backup` in `app_settings`: time, file, size, copied off-site or not). The control tower's
"Database backup" line reads it: green when copied off the server, amber when it stays on the server,
red when the last one is older than `VO_ALERTS_BACKUP_HOURS` (26). When the alert path is on, the ICX
admin gets one email per missed stretch. The script ends with exit code 1 when the
off-site copy or that record fails (the dump itself is kept); the cron log shows which.

**Test a restore once** on a scratch machine or a scratch compose project:

    gunzip -c vo-XXXX.sql.gz | docker compose exec -T postgres psql -U vo -d vo

A backup you never restored is a hope, not a backup.

## 10. Monitoring (minimum)

- An uptime check on `https://<api-host>/health` (DigitalOcean Uptime, or any free monitor)
  alerting your email.
- DigitalOcean Monitoring alerts on disk above 80% and CPU above 90% for 10 minutes.
- Logs: `docker compose logs --tail=100 api` (rotated: 10 MB x 3 per container).

### Two settings added on 2026-11-30
- `VO_CHAT_RETENTION_DAYS` (default 90): chat conversations idle this long are deleted. Conversations are private to each user; the vendor sees counts only.
- `VO_DEMO_MODE` (default false): DEMO INSTANCES ONLY. When true the Office page opens on a clearly labelled sample office. Never leave it on where real data is connected.
Migrations 0007 (chat tables) and 0008 (users.theme) only add, so rolling back to the previous tag stays safe.

### The team messenger (added 2026-12-17, migration 0013)
- `VO_MESSENGER_RETENTION_DAYS` (default 365): a message is deleted this many days after it was sent, by the `worker` (profile "sync"), once a day. Without the worker nothing is deleted.
- Off switch: Admin page, "Team messenger", ICX admin only. It hides the messenger and stops reading and writing for everyone; the switch deletes no message,
  but the retention above keeps running while it is off. It is the first answer to a messenger problem; when the Admin page itself is broken, roll back (section 11).
- The ICX admin may use the messenger but cannot join an open channel by itself: management adds it where it is needed (SOW section 9).
- Going back to the release before it: section 11, "a release with a migration". The downgrade to 0012 DELETES ALL MESSAGES and switches every account with the
  role "staff" off (the older version does not know that role; they become switched-off auditors, so give each one the right role before switching it on again).

### Chat actions (added 2026-12-18, v0.1.13, migration 0016)
- The chat may PROPOSE a mission or a reminder; only the person's Confirm on the card makes it. Nothing is written to Odoo or sent.
- `VO_CHAT_ACTIONS_ENABLED` (default true) is the off switch for this alone: when false the chat still answers, but it is offered no
  propose tool, and a card still on a screen cannot be confirmed (the person sees "switched off"; dismissing still works). The control
  tower row "Create missions and reminders from the chat" then says off. It is read by the api only; after changing it recreate the api
  (`docker compose up -d --force-recreate api`, and the worker too if you changed anything else in `.env`).
- The control tower's pause and `VO_CHAT_ENABLED=false` stop NEW proposals (no question is answered), but they do NOT stop a person
  confirming a card already on the screen (up to 7 days old). That is by design (a confirm is a person's act, not a paid call); use
  `VO_CHAT_ACTIONS_ENABLED=false` to stop confirms too.
- Going back to v0.1.12: section 11, "a release with a migration", downgrade to 0015. It drops only the `chat_actions` table: every card
  (waiting, confirmed or dismissed) is lost, but the missions and reminders already made from cards stay.

### Routines (added 2026-12-18, the release after v0.1.13, migrations 0017 and 0018)
- A routine is office work that runs by itself at its local time, for example the morning briefing at 07:30 (Saturday to Thursday). It is
  delivered in the app only (Reports > Delivered and "Needs you"): no model, no cost, nothing sent outside the app, nothing written to Odoo.
- Every routine starts as a draft. Management or the ICX admin sets it up; only a **management** account can approve it, resume it or press
  Run now. Before the first routine can be approved, create the management accounts for the people who will approve (Admin screen, or
  section 7's command with `--role management`): production has none until then.
- **Switch on:** put `VO_ROUTINES_ENABLED=true` in `.env` (the `VO_SYNC_MIRROR_*` values must be set too), then
  `docker compose up -d --force-recreate api`. Within a minute the control tower shows "Routines" as ok (the scheduler writes a heartbeat
  every 30 seconds) and the autonomy row "Run routines" says act. While it is false nothing runs by itself and Run now answers "switched off";
  drafting and approving still work.
- **Pause:** the control tower's switch stops every routine run, also the ones that call no model. A slot that falls due while paused is
  recorded as skipped "paused" (it is not run later), and Run now answers "paused". One routine alone: Pause on Reports > Routines.
- A slot missed by more than 6 hours (the api was down) is recorded as skipped "missed" and not run. A deploy that restarts the api in the
  middle of a run marks that run failed ("Interrupted") at start; the next slot runs as usual.
- **Collections follow-up** (the second kind, 09:30 by default): it reads the customers more than 30 days overdue (at least 200 SAR, held
  back when a payment of 200 SAR or more seems unmatched) and opens one follow-up mission per customer for the owner named on it, at most
  10 a run. It is created in **shadow** mode: it only reports what it would make. A management account switches it to act on Reports >
  Routines; the control tower's "Routine missions" row then says act and counts the missions made in 7 days. Nothing is ever sent to a
  customer. A customer never has two open follow-ups of one routine: reopening an old one while a newer one is open is refused ("an open
  follow-up for this customer already exists"). An owner who may no longer own missions sends the routine back to draft at its next run.
  While the copy of Odoo is stale (its latest proof failed), an act run is recorded as skipped "data_stale" and opens nothing; a shadow run
  still reports. The guard is per routine: a second collections routine, or a new one set up after a cancel, does not see the follow-ups
  the first one left open.
- A run is checked again just before it keeps anything: a pause pressed, the routine paused or cancelled, or its approver or owner
  switched off while it was reading Odoo ends it as skipped ("paused", "not_active", "approver_not_allowed", "owner_not_allowed"), and it
  delivers and makes nothing. Run now works inside the request: on a slow mirror it may take minutes to answer (the heartbeat goes on).
- **Switch off:** `VO_ROUTINES_ENABLED=false` and recreate the api. The routines and the delivered reports stay.
- Going back to v0.1.13: section 11, "a release with a migration", downgrade to 0016, then `./scripts/deploy.sh v0.1.13`. The downgrade
  DELETES every routine, its run history and every delivered report; the missions a routine made stay, as manual ones.

## 11. Rollback

Look at `DEPLOYED` for the previous tag. Then on the server, in `/opt/vao/deploy`:

**No migration between the two tags:** `./scripts/deploy.sh <old tag>`. That is all.

**A release with a migration** (v0.1.7 brought 0012, v0.1.9 brought 0013, v0.1.13 brought 0016, the routines release brought 0017 and 0018): the older code CANNOT start on the newer
database (its `migrate` step fails and the api never starts). Undo the migration first, while the newer tag is still
checked out, in this order:

    VO_BACKUP_DIR=/home/deploy/backups/vo ./scripts/backup.sh       # the downgrade deletes data; must say "backup written"
    docker compose stop api worker                                   # nothing may hold the tables the downgrade drops
    docker compose run --rm migrate alembic downgrade <revision>     # routines release -> 0016 (deletes routines, runs and delivered reports;
                                                                     #   the routine's missions stay, as manual)
                                                                     # v0.1.13 -> 0015 (deletes the chat's cards; missions and reminders stay)
                                                                     # v0.1.9 -> 0012 (deletes all messages)
                                                                     # v0.1.7 -> 0011 (deletes all missions and reminders)
    ./scripts/deploy.sh <old tag>
    docker compose run --rm migrate alembic current                  # must show the old tag's revision

The revision a tag ends at: `git -C /opt/vao show <tag>:vo-api/alembic/versions` (the highest number).
Going back more than one release: still ONE downgrade, straight to the target revision, run while the newest
tag is checked out (only its image knows every migration to undo).

Already ran `./scripts/deploy.sh <old tag>` first and the api does not start? Put the newer tag's code and
image back, then continue from the `stop` line above:

    git -C /opt/vao checkout --detach <newer tag> && docker compose build migrate

Backups: until section 9 is done on the server, `/var/backups/vo` does not exist (only `sudo` can create it), so
the backup taken by `deploy.sh` is skipped (it says "backup skipped") and there is NO scheduled backup either.
Give `VO_BACKUP_DIR` as above.
Restoring a dump is a last resort, not a rollback: it also takes the synced books and every user's changes
back to the moment of the dump.

## 12. Not covered yet

- CI (tests on push) and building images in GitHub Actions: today the server builds from source.
- Push notifications (the app has no service worker yet) and email sending (no mail provider chosen).
- A staging server. Until there is one, test releases locally with the compose file and plain-http host
  names (see the local test below).
- Content-Security-Policy header (Next.js needs a nonce setup first).
- Per-IP rate limit on login (only the per-account lockout exists).

## Local test of this exact stack

(For everyday local work use `docker-compose.local.yml` instead, see the repo README: no env file is needed, no host names; an optional git-ignored `deploy/.env` only switches on the chat and the mirror values.)

    cd /opt-or-local/deploy
    # an env file outside the repo, with plain-http host names and spare ports:
    #   VO_APP_HOST=http://vo.localhost      VO_API_HOST=http://api.vo.localhost
    #   VO_APP_URL=http://vo.localhost:8080  VO_API_URL=http://api.vo.localhost:8080
    #   VO_COOKIE_SECURE=false  VO_HTTP_PORT=8080  VO_HTTPS_PORT=8443  (+ the two secrets)
    # (the local stack uses the same compose file and the same images as a client deployment)
    docker compose --env-file /path/to/local.env -p votest up -d --build
    # open http://vo.localhost:8080
    docker compose --env-file /path/to/local.env -p votest down -v
