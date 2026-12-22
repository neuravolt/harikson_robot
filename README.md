# Harikson robot

| Folder | What |
|---|---|
| `firmware/` | ESP32-S3 robot firmware (Arduino), see `firmware/README.md` |
| `eleven_platform/backend/` | FastAPI + SQLite server: robot WebSocket, portal API, registration, pairing |
| `eleven_platform/frontend/` | Website `/`, customer app `/app`, super admin panel `/admin` (React + Vite) |
| `eleven_platform/DEPLOY_HARIKSON.md` | VPS setup, env vars, factory step, backups |
| `test_server.py` | Older single-file local test server |
| `babytalk_inmp441/` | Early MicroPython mic experiment |

Server checks: `cd eleven_platform/backend && python3 test_security.py` (also runs in CI on every push).
