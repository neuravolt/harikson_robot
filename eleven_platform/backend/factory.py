"""Factory step: add robots to the inventory, print each one's factory secret
and save a pairing QR sticker for it.

  python3 factory.py PR-927A9808 [PR-XXXXXXXX ...]

The device ID is what the robot prints on Serial as "[ID] PR-...".
Flash the printed secret into that robot (Serial "F<secret>"). It is shown
only once; the database keeps only its hash.

stickers/<id>.svg opens the portal with the robot's ID filled in. It holds
no secret: the owner still needs the 6-digit code the robot speaks.
"""

import os
import sys

import qrcode
import qrcode.image.svg

import db

PORTAL = os.environ.get("HARIKSON_PORTAL", "https://harikson.neuravolt.in")
STICKERS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stickers")

if len(sys.argv) < 2:
    sys.exit(__doc__)
db.init_db()
os.makedirs(STICKERS, exist_ok=True)
for device_id in sys.argv[1:]:
    secret = db.add_inventory(device_id)
    url = f"{PORTAL}/app/?pair={device_id}"
    qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage).save(
        os.path.join(STICKERS, f"{device_id}.svg"))
    print(f"{device_id}\t{secret}\t{url}")
