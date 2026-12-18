"""Factory step: add robots to the inventory and print each one's factory secret.

  python3 factory.py PR-927A9808 [PR-XXXXXXXX ...]

The device ID is what the robot prints on Serial as "[ID] PR-...".
Flash the printed secret into that robot. It is shown only once; the
database keeps only its hash.
"""

import sys

import db

if len(sys.argv) < 2:
    sys.exit(__doc__)
db.init_db()
for device_id in sys.argv[1:]:
    print(f"{device_id}\t{db.add_inventory(device_id)}")
