"""Safe online backup of the database and vault (works while the server runs).

  python3 backup.py /var/backups/harikson      # keeps the newest 30 copies

Daily on the VPS (/etc/cron.d): 15 3 * * *  with /etc/harikson.env loaded.

Second copy outside the server (any S3 storage: Cloudflare R2, Backblaze B2, AWS). Files are locked with
HARIKSON_BACKUP_KEY before they leave, so the storage company cannot read them. The first two lines are set in the admin panel, under
Keys (or in /etc/harikson.env); the backup key only in /etc/harikson.env:
  HARIKSON_S3_URL     https://<storage address>/<bucket>
  HARIKSON_S3_ID, HARIKSON_S3_SECRET     (HARIKSON_S3_REGION, default auto)
  HARIKSON_BACKUP_KEY make one with: python3 backup.py --new-key
KEEP A COPY OF HARIKSON_BACKUP_KEY AWAY FROM THE SERVER: without it these copies cannot be opened.

  python3 backup.py --restore db/eleven-20261223-031502.db /tmp/restored.db
"""

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

from cryptography.fernet import Fernet

import settings

KEEP = int(os.environ.get("ELEVEN_BACKUP_KEEP", "30"))
S3 = {**{k: settings.get(f"HARIKSON_{k}") for k in ("S3_URL", "S3_ID", "S3_SECRET")}, "BACKUP_KEY": os.environ.get("HARIKSON_BACKUP_KEY", "")}


def s3(name: str, *args: str) -> None:
    """One request, signed by curl. The secret goes in through stdin, so it never shows in the process list."""
    subprocess.run(["curl", "-sS", "--fail", "--retry", "3", "--max-time", "900", "-K", "-", "--aws-sigv4",
                    f"aws:amz:{settings.get('HARIKSON_S3_REGION')}:s3", *args, f"{S3['S3_URL'].rstrip('/')}/{name}"],
                   input=f'user = "{S3["S3_ID"]}:{S3["S3_SECRET"]}"\n', text=True, check=True)


def send(path: str, name: str) -> None:
    # ponytail: the whole file in memory while it is locked; vault files are 50 MB at most, split the database when it nears 1 GB
    with tempfile.NamedTemporaryFile() as tmp:
        with open(path, "rb") as f:
            tmp.write(Fernet(S3["BACKUP_KEY"]).encrypt(f.read()))
        tmp.flush()
        s3(name, "-T", tmp.name)


def restore(name: str, out: str) -> None:
    with tempfile.NamedTemporaryFile() as tmp:
        s3(name, "-o", tmp.name)
        with open(tmp.name, "rb") as f:
            data = Fernet(S3["BACKUP_KEY"]).decrypt(f.read())
    with open(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:  # never over an existing file
        f.write(data)
    print(f"restored: {out}")


def main(out_dir: str) -> None:
    import db
    os.makedirs(out_dir, exist_ok=True)
    dest = os.path.join(out_dir, time.strftime("eleven-%Y%m%d-%H%M%S.db"))
    src = sqlite3.connect(db.DB_PATH)
    dst = sqlite3.connect(dest)
    src.backup(dst)  # consistent copy even during writes
    dst.close()
    src.close()
    os.chmod(dest, 0o600)  # holds password hashes
    print(f"backup: {dest}")

    copies = sorted(f for f in os.listdir(out_dir) if f.startswith("eleven-") and f.endswith(".db"))
    for f in copies[:-KEEP]:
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

    if not all(S3.values()):
        print("second copy: off (no storage set)" if not any(S3.values()) else "second copy: OFF, a setting is missing: " + ", ".join(f"HARIKSON_{k}" for k, v in S3.items() if not v))
        return
    # What is already outside, one name per line. Its time is the last night everything got through (shown in admin).
    log = os.path.join(out_dir, "offsite.txt")
    have = set(open(log).read().split("\n")) - {""} if os.path.exists(log) else set()
    want = {f"db/{f}": os.path.join(out_dir, f) for f in copies[-KEEP:]}
    for root, _, files in os.walk(vault_out):
        for f in files:
            p = os.path.join(root, f)
            want["vault/" + os.path.relpath(p, vault_out)] = p
    failed = 0
    for name, path in sorted(want.items()):
        if name not in have:
            try:
                send(path, name)
                have.add(name)
            except subprocess.CalledProcessError:
                failed += 1
    for name in sorted(n for n in have if n.startswith("db/") and n not in want):
        try:
            s3(name, "-X", "DELETE")
            have.discard(name)
        except subprocess.CalledProcessError:
            failed += 1
    last = os.stat(log).st_mtime if os.path.exists(log) else 0
    with open(log + ".new", "w") as f:
        f.write("\n".join(sorted(have)))
    if failed:
        os.utime(log + ".new", (last, last))
    os.replace(log + ".new", log)
    print(f"second copy: {len(have)} files outside, {failed} failed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--new-key"]:
        print(Fernet.generate_key().decode())
    elif a == ["--test"]:  # the admin panel's Test button: write, read back, delete
        missing = [k for k, v in S3.items() if not v]
        if missing:
            print("still missing: " + ", ".join(f"HARIKSON_{k}" for k in missing))
            sys.exit(1)
        with tempfile.TemporaryDirectory() as t:
            with open(f"{t}/a", "w") as f:
                f.write("ok")
            send(f"{t}/a", "test.txt")
            restore("test.txt", f"{t}/b")
        s3("test.txt", "-X", "DELETE")
        print("saved, read back and deleted a test file")
    elif len(a) == 3 and a[0] == "--restore":
        restore(a[1], a[2])
    elif len(a) == 1 and not a[0].startswith("-"):
        main(a[0])
    else:
        sys.exit(__doc__)
