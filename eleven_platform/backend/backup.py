"""Safe online backup of the database (works while the server runs).

  python3 backup.py /var/backups/harikson      # keeps the newest 30 copies

Daily on the VPS (crontab -e):
  15 3 * * * cd /path/to/eleven_platform/backend && python3 backup.py /var/backups/harikson
"""

import os
import shutil
import sqlite3
import sys
import time

import db

KEEP = int(os.environ.get("ELEVEN_BACKUP_KEEP", "30"))

if len(sys.argv) != 2:
    sys.exit(__doc__)
out_dir = sys.argv[1]
os.makedirs(out_dir, exist_ok=True)
dest = os.path.join(out_dir, time.strftime("eleven-%Y%m%d-%H%M%S.db"))

src = sqlite3.connect(db.DB_PATH)
dst = sqlite3.connect(dest)
src.backup(dst)  # consistent copy even during writes
dst.close()
src.close()
os.chmod(dest, 0o600)  # holds password hashes
print(f"backup: {dest}")

old = sorted(f for f in os.listdir(out_dir) if f.startswith("eleven-") and f.endswith(".db"))
for f in old[:-KEEP]:
    os.remove(os.path.join(out_dir, f))

# Vault files never change once written (an id is never reused), so copy only new ones.
# ponytail: one mirror that also keeps purged files; prune it by hand if the disk fills.
vault_out = os.path.join(out_dir, "vault")
copied = 0
for root, _, files in os.walk(db.VAULT_DIR):
    for f in files:
        if f.endswith(".part"):
            continue
        src_f = os.path.join(root, f)
        dst_f = os.path.join(vault_out, os.path.relpath(src_f, db.VAULT_DIR))
        if not os.path.exists(dst_f):
            os.makedirs(os.path.dirname(dst_f), mode=0o700, exist_ok=True)
            shutil.copy2(src_f, dst_f)
            copied += 1
print(f"vault: {copied} new files")
