#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MAIN_PY="$SCRIPT_DIR/main.py"
BUILD_ROOT="${HOME}/build"

echo "=== BabyTalk Offline STT Build & Flash (ESP32-S3 N16R8 + INMP441) ==="

for cmd in git python3 docker; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Error: '$cmd' is not installed or not in PATH."
    if [ "$cmd" = "docker" ]; then
      echo "Install Docker Desktop (or OrbStack) on your Mac first, then re-run."
    fi
    exit 1
  fi
done

if ! docker info >/dev/null 2>&1; then
  echo "Error: Docker daemon is not running. Start Docker Desktop/OrbStack and re-run."
  exit 1
fi

if ! python3 -m esptool version >/dev/null 2>&1 || ! python3 -m mpremote version >/dev/null 2>&1; then
  echo "Installing esptool and mpremote..."
  python3 -m pip install --user esptool mpremote
fi

mkdir -p "$BUILD_ROOT"
if [ ! -d "$BUILD_ROOT/babytalk/.git" ]; then
  echo "Cloning tlack/babytalk..."
  git clone https://github.com/tlack/babytalk.git "$BUILD_ROOT/babytalk"
fi

echo "Building firmware-stt.bin inside espressif/idf:v5.5.1 container..."
docker run --rm -it \
  -v "$BUILD_ROOT:/root/build" \
  -w /root/build/babytalk \
  espressif/idf:v5.5.1 \
  bash -c '
    set -euo pipefail
    if ! command -v uv >/dev/null 2>&1; then
      pip install --no-cache-dir uv
    fi
    if [ -f /opt/esp/idf/export.sh ]; then
      source /opt/esp/idf/export.sh
    elif [ -n "${IDF_PATH:-}" ] && [ -f "$IDF_PATH/export.sh" ]; then
      source "$IDF_PATH/export.sh"
    fi

    REPO=/root/build/babytalk
    mkdir -p /root/build/sentry-fw
    cd /root/build/sentry-fw

    if [ ! -d micropython/.git ]; then
      git clone --depth 1 -b v1.27.0 https://github.com/micropython/micropython
    fi
    if git -C micropython apply --check "$REPO/mpy/patches/micropython-i2s-mck.patch" >/dev/null 2>&1; then
      git -C micropython apply "$REPO/mpy/patches/micropython-i2s-mck.patch"
    fi
    make -C micropython/ports/esp32 submodules

    cd "$REPO"
    mpy/build.sh
  '

FW_BIN="$BUILD_ROOT/sentry-fw/out/firmware-stt.bin"
MODEL_BIN="$BUILD_ROOT/babytalk/models/citrinet256_int4.mmrt"
if [ ! -f "$FW_BIN" ] || [ ! -f "$MODEL_BIN" ]; then
  echo "Error: Expected build artifacts not found:"
  echo "  $FW_BIN"
  echo "  $MODEL_BIN"
  exit 1
fi

PORT="${1:-}"
if [ -z "$PORT" ]; then
  PORT="$(ls /dev/cu.usbmodem* /dev/cu.usbserial* 2>/dev/null | head -n 1 || true)"
fi
if [ -z "$PORT" ]; then
  echo "Plug in your ESP32-S3 N16R8 via USB and re-run with port:"
  echo "  bash \"$0\" /dev/cu.usbmodemXXXX"
  exit 1
fi

echo "Flashing ESP32-S3 N16R8 on port: $PORT"
python3 -m esptool --chip esp32s3 --port "$PORT" write_flash \
  0x0 "$FW_BIN" \
  0x410000 "$MODEL_BIN"

python3 -m esptool --chip esp32s3 --port "$PORT" erase_region 0xA10000 0x5F0000

echo "Uploading main.py and starting MicroPython REPL..."
sleep 1
python3 -m mpremote connect "$PORT" fs cp "$MAIN_PY" :main.py
python3 -m mpremote connect "$PORT" reset
python3 -m mpremote connect "$PORT" repl
