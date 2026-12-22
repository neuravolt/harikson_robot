#!/usr/bin/env bash
# Installed on the VPS as /usr/local/bin/harikson-deploy. The GitHub deploy key
# can run only this (forced command in /root/.ssh/authorized_keys).
set -euo pipefail
APP=/var/www/fastuser/data/www/neuravolt.in/harikson
cd "$APP"
git fetch -q origin main
git reset -q --hard origin/main
install -m 755 deploy/deploy.sh /usr/local/bin/harikson-deploy  # next deploy uses this version
INC=/etc/nginx/fastpanel2-sites/fastuser/harikson.neuravolt.in.includes
if ! cmp -s deploy/nginx-harikson.includes "$INC"; then
  cp "$INC" /root/harikson.includes.bak
  cp deploy/nginx-harikson.includes "$INC"
  if nginx -t 2>/dev/null; then systemctl reload nginx; echo "nginx rules updated"
  else cp /root/harikson.includes.bak "$INC"; echo "new nginx rules rejected by nginx -t - kept old" >&2; exit 1; fi
fi
/var/lib/harikson/venv/bin/pip install -q -r eleven_platform/backend/requirements.txt
(cd eleven_platform/frontend && npm ci --silent --no-audit --no-fund && npm run build --silent)
pm2 restart harikson --update-env >/dev/null
for i in $(seq 1 20); do
  if curl -fs -o /dev/null http://127.0.0.1:8765/; then
    # Through nginx too: portal 200, robot registration refuses a bad secret (401)
    portal=$(curl -s -o /dev/null -w "%{http_code}" --resolve harikson.neuravolt.in:443:187.127.148.197 https://harikson.neuravolt.in/app/)
    reg=$(curl -s -o /dev/null -w "%{http_code}" --resolve harikson.neuravolt.in:443:187.127.148.197 -X POST \
      -H "Content-Type: application/json" -d '{"device_id":"PR-CI","factory_secret":"x"}' https://harikson.neuravolt.in/v1/register)
    [ "$portal" = 200 ] && [ "$reg" = 401 ] || { echo "live check failed: portal $portal, register $reg" >&2; exit 1; }
    echo "deployed $(git rev-parse --short HEAD): portal $portal, register $reg"
    exit 0
  fi
  sleep 1
done
echo "server did not come up - check: pm2 logs harikson" >&2
exit 1
