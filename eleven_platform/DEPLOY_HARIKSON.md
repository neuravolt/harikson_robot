# Deploy Harikson (`harikson.neuravolt.in`)

## 1. Point DNS
Add an `A` record for `harikson.neuravolt.in` pointing to your VPS public IP.

## 2. Install & Run Backend on VPS
```bash
sudo apt update && sudo apt install -y python3-pip ffmpeg caddy
cd eleven_platform/backend
pip3 install -r requirements.txt
export ELEVEN_JWT_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"  # generate once, keep it
export GEMINI_API_KEY="your-gemini-key"   # required; no key is stored in the code
# Never set ELEVEN_ALLOW_TEST_TOKEN on this server (dev-only shortcut for "test-token" robots)
python3 -m uvicorn server:app --host 127.0.0.1 --port 8765 --ws-max-size 65536
```

Local development with a robot still flashed with `DEVICE_TOKEN "test-token"`:
register an account in the portal first, then run:
```bash
ELEVEN_ALLOW_TEST_TOKEN=1 python3 -m uvicorn server:app --host 0.0.0.0 --port 8765 --ws-max-size 65536
```

## Adding robots (factory step)
```bash
cd eleven_platform/backend
python3 factory.py PR-927A9808   # ID from the robot's Serial "[ID] PR-..."
```
Prints the robot's factory secret once; flash it into that robot. Also saves
`stickers/<ID>.svg`, the pairing QR for the box (no secret in it). The robot
calls `POST /v1/register` with `{device_id, factory_secret}` to get its own
`device_token`, then logs in with it. Until someone pairs it, the robot says a
6-digit code; the owner enters ID + code in the portal (code valid 10 min, 5 tries).

## 3. Enable HTTPS + WSS (`wss://harikson.neuravolt.in/v1/device`)
```bash
sudo cp ../Caddyfile /etc/caddy/Caddyfile
sudo systemctl reload caddy
```
- **Website:** `https://harikson.neuravolt.in`
- **Customer app:** `https://harikson.neuravolt.in/app`
- **Super admin:** `https://harikson.neuravolt.in/admin` (own login, 2 hours)
- **ESP32 WebSocket:** `wss://harikson.neuravolt.in/v1/device`

## Logs
Timestamped lines on stdout (`journalctl -u <service>` on the VPS). Logged: robot
login/register/pairing failures, robot online, lost/found changes. What users say
is NOT logged, only its length; `ELEVEN_LOG_LEVEL=DEBUG` adds the text (local testing only).

## Lost robot
Portal → Mark Lost (`POST /api/devices/<id>/lost {"lost": true}`): the robot goes
offline and cannot log in, register (even after a BOOT reset) or be paired until
the owner marks it found. Owner and data are kept.

## Firmware updates (OTA)
1. Raise `FW_VERSION` in `Prabhu_WS_Client.ino` (e.g. 0.1.0 -> 0.2.0).
2. Arduino IDE -> Sketch -> Export Compiled Binary; take `build/.../Prabhu_WS_Client.ino.bin`
   (the app image, not `.merged.bin`).
3. On the server:
   ```bash
   cd eleven_platform/backend
   python3 release.py Prabhu_WS_Client.ino.bin 0.2.0
   ```
   Stored in `backend/releases/` (not in git). Version must be higher than the last one.
4. Each robot on an older version gets an `ota` message when it logs in, downloads the
   image when idle (robot token required), checks the SHA-256, installs and restarts.
   The new firmware must log in to the server within 5 minutes, otherwise the robot
   rolls back to the old version by itself.

Rollout is to every robot at once. Test on one robot first (release to a local server).

## AI provider (super admin)
Robots' replies come from one AI provider for all robots, chosen in the portal's
**AI Provider** page (shown only to super admins): Google Gemini, Anthropic Claude,
OpenAI, or a custom OpenAI-compatible server (Ollama, vLLM: give its base URL, e.g.
`http://127.0.0.1:11434/v1`). **Check All Providers** sends one short real question
to each provider that has a key and shows time to first word and total time.

Service keys can be typed in the admin panel under Keys (stored encrypted, work at once); a key there wins over the same one in `/etc/harikson.env`. Only in the file: `ELEVEN_JWT_SECRET` (the panel's keys are locked with it: change it and they must be typed again), `HARIKSON_ADMIN_EMAILS` and `HARIKSON_BACKUP_KEY`:
```bash
HARIKSON_ADMIN_EMAILS=you@example.com      # comma-separated portal accounts
GEMINI_API_KEY=...       ANTHROPIC_API_KEY=...
OPENAI_API_KEY=...       CUSTOM_LLM_API_KEY=...   # custom: only if it needs one
```
Then `pm2 restart harikson --update-env`. Default provider is Gemini. Claude
defaults to `claude-opus-5-5` at low effort with refusal fallbacks on; set
`claude-haiku-5-5` in the Model box for the fastest and cheapest replies.

## Live server (harikson.neuravolt.in)
| What | Where |
|---|---|
| Code (git checkout) | `/var/www/fastuser/data/www/neuravolt.in/harikson` |
| Settings and secrets | `/etc/harikson.env` (root only): JWT secret, DB path, AI keys, `HARIKSON_ADMIN_EMAILS` |
| Database | `/var/lib/harikson/eleven.db`, daily backup to `/var/backups/harikson` (`/etc/cron.d/harikson-backup`) |
| Python | `/var/lib/harikson/venv` |
| Process | PM2 `harikson` -> `deploy/start.sh` -> uvicorn on 127.0.0.1:8765 |
| nginx | `/etc/nginx/fastpanel2-sites/fastuser/harikson.neuravolt.in.includes` (copy of `deploy/nginx-harikson.includes`) |

Every push to `main` that passes CI deploys automatically: GitHub logs in with the
`VPS_DEPLOY_KEY` secret, which may only run `/usr/local/bin/harikson-deploy`
(git pull, pip install, portal build, `pm2 restart harikson`).
Manual deploy: `ssh root@187.127.148.197 harikson-deploy`. Logs: `pm2 logs harikson`.
After editing `/etc/harikson.env`: `pm2 restart harikson --update-env`.

## Speech providers (super admin)

Admin page → Speech. Google listening and Edge voices are free and stay the default.
Paid options need a key in `/etc/harikson.env`, then `pm2 restart harikson`:

- `DEEPGRAM_API_KEY`: Deepgram listening (faster). `DEEPGRAM_MODEL` optional, default `nova-2`.
- `OPENAI_API_KEY`: OpenAI listening and/or OpenAI voice (`OPENAI_STT_MODEL`, `OPENAI_TTS_MODEL` optional).

A paid provider that fails falls back to the free one. Hindi: an owner who picks a Hindi voice
(Swara or Madhur) in Personalize is heard and answered in Hindi.

## Password reset email

"Forgot password?" emails a one-use link (valid 30 minutes). Add an SMTP account to
`/etc/harikson.env`, then `pm2 restart harikson`:

```
SMTP_HOST=smtp.hostinger.com
SMTP_PORT=587
SMTP_USER=no-reply@neuravolt.in
SMTP_PASS=...
SMTP_FROM=Harikson <no-reply@neuravolt.in>
```

Without it, reset requests are logged and no email goes out. Changing or resetting a password
signs that account out everywhere. After this release everyone signs in once more.

## Payments (Cashfree)

Plan & Billing tab: prepaid plans paid through Cashfree (UPI, cards, net banking). Prices include
18% GST; each paid order gets a GST invoice (CGST+SGST inside your state, IGST outside).

1. Cashfree dashboard → Developers → API keys (start with **Test** keys).
2. Whitelist the domain `harikson.neuravolt.in` in Cashfree (required for checkout).
3. Add to `/etc/harikson.env`, then `pm2 restart harikson`:

```
CASHFREE_APP_ID=...
CASHFREE_SECRET=...
CASHFREE_ENV=sandbox          # production when going live, with live keys
HARIKSON_BILLING_NAME=NeuraVolt Technology
HARIKSON_BILLING_ADDRESS=...
HARIKSON_BILLING_STATE=Delhi  # your registered state, decides CGST+SGST vs IGST
HARIKSON_GSTIN=...
```

Each order sends Cashfree `notify_url = https://harikson.neuravolt.in/v1/cashfree/webhook`.
A payment counts only when the server confirms it (signed webhook or Cashfree says PAID, and the
amount matches). Admin → Billing: edit plans and prices, give free days, refund (through Cashfree).
Plans do not auto-renew (Cashfree Subscriptions/autopay can come later).

## Shared Memory Vault

Files are stored in `/var/lib/harikson/vault/<circle>/` (next to the database; include it in
backups). Up to 50 MB a file (nginx: `/api/vault/upload/` allows 55m), 1 GB per circle by
default: set `HARIKSON_VAULT_MB` in `/etc/harikson.env` to change it. Deleted items can be
restored for 30 days, then the 9 am daily job removes them. That job also announces circle
birthdays and anniversaries, and time capsules that opened.

## Voice messages and family

Recordings are in `/var/lib/harikson/voice` (2 minutes at most). They are deleted after 90 days
(`HARIKSON_VOICE_DAYS` changes it); the transcript stays. They are not in the nightly backup, so a
deleted recording is really gone. nginx allows 5 MB on `/api/messages/voice`.
Transcripts go to the speech provider and summaries to the AI provider chosen in Admin.

## Notifications, support and admin

- Notifications need no account or key. The signing key is made on first use: `/var/lib/harikson/vapid.pem` (root only).
  It is not in the backup; if it is lost, people turn notifications on again.
- Warranty is 365 days from the first pairing; `HARIKSON_WARRANTY_DAYS` in `/etc/harikson.env` changes it.
- AI prices and the rupee rate start as defaults. Check them in Admin → AI → Prices.
- The audit log keeps one year, with IP addresses. Admin → Overview → Health shows the last backup.
- An update that fails or rolls back on 3 robots pauses by itself (Admin → Robots → Continue).

## Robot calls

Live audio passes through this server (nothing is stored; only who, when and how long). One call uses about
256 kbit/s in and 256 kbit/s out per listener while someone talks. A restart or deploy ends running calls.
`HARIKSON_CALL_RMS` (default 150) is how loud a voice must be to count as talking.
`HARIKSON_DUPLEX=0` makes every call one side at a time, if the robots echo. Robots with Opus firmware use about
30 kbit/s instead of 256; the server needs `libopus0` (installed with ffmpeg) and falls back to raw audio without it.
