"""Safe online backup of the database (works while the server runs).

  python3 backup.py /var/backups/harikson      # keeps the newest 30 copies

Daily on the VPS (crontab -e):
  15 3 * * * cd /path/to/eleven_platform/backend && python3 backup.py /var/backups/harikson
"""

import os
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
