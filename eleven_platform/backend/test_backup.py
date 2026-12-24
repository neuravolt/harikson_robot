"""Backup to a second place, against a pretend storage server. Run: python3 test_backup.py"""
import http.server
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading

from cryptography.fernet import Fernet

store, bad = {}, set()


class H(http.server.BaseHTTPRequestHandler):
    def _do(self):
        n = int(self.headers.get("Content-Length") or 0)
        body, key = self.rfile.read(n), self.path
        code = 200 if self.headers.get("Authorization", "").startswith("AWS4-HMAC-SHA256 Credential=id/") and not any(b in key for b in bad) else 403
        if code == 200 and self.command == "PUT": store[key] = body
        if code == 200 and self.command == "DELETE": store.pop(key, None)
        out = store.get(key, b"") if self.command == "GET" else b""
        self.send_response(code); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
    do_PUT = do_GET = do_DELETE = _do
    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
t = tempfile.mkdtemp(); out = f"{t}/out"
env = {**os.environ, "ELEVEN_DB_PATH": f"{t}/t.db", "HARIKSON_VAULT_DIR": f"{t}/vault", "ELEVEN_BACKUP_KEEP": "1"}
for k in ("URL", "ID", "SECRET"): env.pop(f"HARIKSON_S3_{k}", None)
sqlite3.connect(f"{t}/t.db").executescript("create table x(a); insert into x values('PRIVATE-WORDS');")
os.makedirs(f"{t}/vault/c1"); open(f"{t}/vault/c1/a.jpg", "wb").write(b"PHOTO")
run = lambda *a, **e: subprocess.run([sys.executable, "backup.py", *a], env={**env, **e}, capture_output=True, text=True)  # noqa: E731
r = run(out); assert r.returncode == 0 and "second copy: off" in r.stdout and not store, r
s3 = {"HARIKSON_S3_URL": f"http://127.0.0.1:{srv.server_port}/bucket", "HARIKSON_S3_ID": "id", "HARIKSON_S3_SECRET": "sec", "HARIKSON_BACKUP_KEY": Fernet.generate_key().decode()}
assert "a setting is missing: HARIKSON_BACKUP_KEY" in run(out, **{**s3, "HARIKSON_BACKUP_KEY": ""}).stdout
r = run("--test", **s3); assert r.returncode == 0 and "read back" in r.stdout and not store, r
import time; time.sleep(1.1)
bad.add("a.jpg"); r = run(out, **s3); assert r.returncode == 1 and os.stat(f"{out}/offsite.txt").st_mtime == 0, r  # a failed night is not shown as good
bad.clear(); time.sleep(1.1); r = run(out, **s3); assert r.returncode == 0 and "0 failed" in r.stdout, r
assert "/bucket/vault/c1/a.jpg" in store and sum("/db/" in k for k in store) == 1, list(store)  # KEEP=1: the older one was removed there too
assert not any(b"PRIVATE" in v or b"PHOTO" in v for v in store.values())  # locked
name = next(k for k in store if "/db/" in k).replace("/bucket/", "")
r = run("--restore", name, f"{t}/back.db", **s3); assert r.returncode == 0, r
assert sqlite3.connect(f"{t}/back.db").execute("select a from x").fetchone()[0] == "PRIVATE-WORDS"
assert run("--restore", name, f"{t}/back.db", **s3).returncode != 0  # never over an existing file
print("all backup checks passed")
