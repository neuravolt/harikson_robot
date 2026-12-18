# BabyTalk Offline English STT Setup (ESP32-S3 N16R8 + INMP441 on macOS)

> **Important:** `tlack/babytalk` is an **ESP-IDF v5.5.1 + MicroPython** firmware project, not an Arduino `.ino` library. Its official build environment is **Linux or WSL** (`x86_64`/`arm64`), so on macOS the cleanest way to compile `firmware-stt.bin` is inside an Ubuntu/ESP-IDF Docker container (via Docker Desktop or OrbStack), then flash over USB directly from your Mac.

## Quick One-Command Run (After Installing Docker Desktop)
Once **Docker Desktop** (or **OrbStack**) is open and your **ESP32-S3 N16R8** is plugged into USB, you can run:
```bash
bash "/Users/ajayprataptomar/Downloads/prabhu /babytalk_inmp441/build_and_flash.sh"
```
*(Before running, set `WIFI_SSID`, `WIFI_PASS`, and `SERVER_URL` in `main.py` if you want the ESP32 to POST recognized English text directly to your server API.)*

---

## Step 1: Install Prerequisites on Mac
1. Install **Docker Desktop** (or **OrbStack**) so the Linux ESP-IDF v5.5.1 build works cleanly without macOS toolchain errors.
2. Install **esptool** and **mpremote** on your Mac:
   ```bash
   python3 -m pip install --user esptool mpremote
   ```

## Step 2: Build `firmware-stt.bin` & Get `citrinet256_int4.mmrt`
Run this in Terminal on your Mac:

```bash
mkdir -p ~/build && cd ~/build
git clone https://github.com/tlack/babytalk.git
```

Now compile inside Espressif's official `ESP-IDF v5.5.1` Linux container:

```bash
docker run --rm -it \
  -v ~/build:/root/build \
  -w /root/build/babytalk \
  espressif/idf:v5.5.1 \
  bash -c '
    set -e
    pip install --no-cache-dir uv
    REPO=$PWD
    source /opt/esp/idf/export.sh
    mkdir -p ~/build/sentry-fw && cd ~/build/sentry-fw
    git clone --depth 1 -b v1.27.0 https://github.com/micropython/micropython
    git -C micropython apply "$REPO/mpy/patches/micropython-i2s-mck.patch"
    make -C micropython/ports/esp32 submodules
    cd "$REPO"
    mpy/build.sh
  '
```

*(Note: verify `/opt/esp/idf/export.sh` vs `$IDF_PATH/export.sh` inside the `espressif/idf:v5.5.1` image; the image usually exposes `IDF_PATH` automatically.)*

## Step 3: Flash ESP32-S3 N16R8 Over USB (from Mac)
1. Plug in your **ESP32-S3 N16R8** via USB and find its serial port:
   ```bash
   ls /dev/cu.usb*
   ```
2. Flash firmware (`0x0`) and the 6 MB English STT model (`0x410000`), then clear filesystem region (`0xA10000`):
   ```bash
   PORT=/dev/cu.usbmodem1101  # replace with your actual /dev/cu.usb* port

   python3 -m esptool --chip esp32s3 --port "$PORT" write_flash \
     0x0 ~/build/sentry-fw/out/firmware-stt.bin \
     0x410000 ~/build/babytalk/models/citrinet256_int4.mmrt

   python3 -m esptool --chip esp32s3 --port "$PORT" erase_region 0xA10000 0x5F0000
   ```

## Step 4: Upload `main.py` (INMP441 Pins `4, 5, 6`) & View Output
From this workspace folder, copy `main.py` to the ESP32-S3 and attach to the serial terminal:

```bash
python3 -m mpremote connect "$PORT" fs cp "/Users/ajayprataptomar/Downloads/prabhu /babytalk_inmp441/main.py" :main.py
python3 -m mpremote connect "$PORT" reset
python3 -m mpremote connect "$PORT" repl
```

Now speak English sentences clearly near the INMP441 mic — it will print:
```text
[Listening...]
[Transcribing offline...]
You said: ...
```

## Tuning Tips (in `main.py`)
- **`SHIFT_BITS`:** `14` = 4× boost, `15` = 2× boost, `16` = 1×.
- **`VAD_START_AVG` / `VAD_END_AVG`:** Raise to `250` / `140` if room background noise keeps triggering; lower to `90` / `50` for softer speech.
