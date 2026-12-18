#!/usr/bin/env bash
# Installed on the VPS as /usr/local/bin/harikson-deploy. The GitHub deploy key
# can run only this (forced command in /root/.ssh/authorized_keys).
set -euo pipefail
APP=/var/www/fastuser/data/www/neuravolt.in/harikson
cd "$APP"
git fetch -q origin main
git reset -q --hard origin/main
/var/lib/harikson/venv/bin/pip install -q -r eleven_platform/backend/requirements.txt
(cd eleven_platform/frontend && npm ci --silent --no-audit --no-fund && npm run build --silent)
pm2 restart harikson --update-env >/dev/null
for i in $(seq 1 20); do
  curl -fsS -o /dev/null http://127.0.0.1:8765/ && { echo "deployed $(git rev-parse --short HEAD)"; exit 0; }
  sleep 1
done
echo "server did not come up - check: pm2 logs harikson" >&2
exit 1
