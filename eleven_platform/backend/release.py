"""Publish a firmware build for OTA.

  python3 release.py Prabhu_WS_Client.ino.bin 0.2.0

The .bin is Arduino IDE's Sketch -> Export Compiled Binary output (the app
image, not the merged one). The version must equal FW_VERSION in that build
and be higher than the last release. Robots on an older version update the
next time they connect while idle; one that fails to reach the server after
updating rolls back to its old firmware by itself.
"""

import hashlib
import os
import shutil
import sys

import db

if len(sys.argv) != 3:
    sys.exit(__doc__)
src, version = sys.argv[1], sys.argv[2].strip()
if not db.version_key(version):
    sys.exit(f"bad version {version!r}, use numbers like 0.2.0")
data = open(src, "rb").read()
if not data or data[0] != 0xE9:
    sys.exit("not an ESP32 app image (first byte must be 0xE9) - use the app .bin, not merged/bootloader")
if len(data) > 0x600000:
    sys.exit("image bigger than the 6 MB app slot")

db.init_db()
latest = db.latest_release()
if latest and db.version_key(version) <= db.version_key(latest["version"]):
    sys.exit(f"version must be higher than {latest['version']}")
os.makedirs(db.RELEASES_DIR, exist_ok=True)
shutil.copyfile(src, os.path.join(db.RELEASES_DIR, f"{version}.bin"))
sha = hashlib.sha256(data).hexdigest()
db.add_release(version, sha, len(data))
print(f"released {version}: {len(data)} bytes, sha256 {sha}")
