#!/usr/bin/env bash
# PM2 runs this. Secrets and the database live outside the web folder:
#   /etc/harikson.env (chmod 600), /var/lib/harikson/eleven.db
set -a; . /etc/harikson.env; set +a
cd "$(dirname "$0")/../eleven_platform/backend"
exec /var/lib/harikson/venv/bin/uvicorn server:app \
  --host 127.0.0.1 --port 8765 --ws-max-size 65536 --proxy-headers
