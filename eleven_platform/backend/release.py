"""Publish a firmware build for OTA.

  python3 release.py Prabhu_WS_Client.ino.bin 0.2.0

The .bin is Arduino IDE's Sketch -> Export Compiled Binary output (the app
image, not the merged one). The version must equal FW_VERSION in that build
and be higher than the last release. Robots on an older version update the
next time they connect while idle (the portal's Admin page can upload too); one that fails to reach the server after
updating rolls back to its old firmware by itself.
"""

import sys

import db

if len(sys.argv) != 3:
    sys.exit(__doc__)
db.init_db()
try:
    r = db.publish_release(open(sys.argv[1], "rb").read(), sys.argv[2])
except ValueError as exc:
    sys.exit(str(exc))
print(f"released {r['version']}: {r['size']} bytes, sha256 {r['sha256']}")
