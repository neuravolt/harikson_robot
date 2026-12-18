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
Prints the robot's factory secret once; flash it into that robot. The robot
calls `POST /v1/register` with `{device_id, factory_secret}` to get its own
`device_token`, then logs in with it. Until someone pairs it, the robot says a
6-digit code; the owner enters ID + code in the portal (code valid 10 min, 5 tries).

## 3. Enable HTTPS + WSS (`wss://harikson.neuravolt.in/v1/device`)
```bash
sudo cp ../Caddyfile /etc/caddy/Caddyfile
sudo systemctl reload caddy
```
- **Web App:** `https://harikson.neuravolt.in`
- **ESP32 WebSocket:** `wss://harikson.neuravolt.in/v1/device`

## Logs
Timestamped lines on stdout (`journalctl -u <service>` on the VPS). Logged: robot
login/register/pairing failures, robot online, lost/found changes. What users say
is NOT logged, only its length; `ELEVEN_LOG_LEVEL=DEBUG` adds the text (local testing only).

## Lost robot
Portal → Mark Lost (`POST /api/devices/<id>/lost {"lost": true}`): the robot goes
offline and cannot log in, register (even after a BOOT reset) or be paired until
the owner marks it found. Owner and data are kept.
