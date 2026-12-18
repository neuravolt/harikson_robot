"""
Offline English Speech-to-Text for ESP32-S3 N16R8 + INMP441 using tlack/babytalk.

Wiring (matches your existing INMP441 setup):
  INMP441 SCK/BCLK -> GPIO 4
  INMP441 WS       -> GPIO 5
  INMP441 SD       -> GPIO 6
  INMP441 L/R      -> GND
  INMP441 VDD      -> 3.3V
  INMP441 GND      -> GND

Flash firmware-stt.bin + citrinet256_int4.mmrt first (see SETUP_MAC.md).
"""

import array
import struct
import time
import network
from machine import I2S, Pin
import stt
import urequests

# ===================== Wi-Fi & Your Server API Config =====================
# Leave placeholder to print locally on REPL only; fill both to POST text to your server
WIFI_SSID = "YOUR_WIFI_SSID"
WIFI_PASS = "YOUR_WIFI_PASSWORD"
SERVER_URL = "YOUR_SERVER_URL"  # e.g. "https://example.com/api/voice" or "http://192.168.1.50:3000/api/voice"
SERVER_TOKEN = ""               # Optional Bearer token for your server ("" if none)

# I2S Microphone pins (INMP441)
MIC_SCK = 4
MIC_WS = 5
MIC_SD = 6

# Unused MAX98357A Speaker pins (driven LOW so speaker does not hum "bhoo bho")
SPK_PINS = (15, 16, 17)

SAMPLE_RATE = 16000
CHUNK_SAMPLES = 256          # 16 ms per chunk at 16 kHz
PRE_ROLL_CHUNKS = 12         # ~192 ms pre-roll so first syllable is not cut
SILENCE_CHUNKS = 44          # ~700 ms silence stops recording
MIN_CHUNKS = 32              # ~512 ms minimum audio before transcribing
MAX_SECONDS = 5              # Max utterance length
MAX_SAMPLES = SAMPLE_RATE * MAX_SECONDS

# Gain & Voice Activity Detection (VAD) tuning
# INMP441 sends 24-bit in 32-bit frame: >> 16 is 1x, >> 14 is 4x boost
SHIFT_BITS = 14
VAD_START_AVG = 160          # Raise (e.g. 250) in noisy room, lower (e.g. 90) if soft
VAD_END_AVG = 90


def init_mic():
    return I2S(
        0,
        sck=Pin(MIC_SCK),
        ws=Pin(MIC_WS),
        sd=Pin(MIC_SD),
        mode=I2S.RX,
        bits=32,
        format=I2S.MONO,
        rate=SAMPLE_RATE,
        ibuf=16384,
    )


def process_chunk(raw_buf, pcm_chunk, prev_x, prev_y):
    """Scale 32-bit INMP441 samples to 16-bit PCM with DC-offset removal (~80 Hz HPF)."""
    samples32 = struct.unpack("<%di" % CHUNK_SAMPLES, raw_buf)
    energy_sum = 0

    for i in range(CHUNK_SAMPLES):
        x = samples32[i] >> SHIFT_BITS
        y = x - prev_x + int(prev_y * 0.96875)
        prev_x = x
        prev_y = y

        if y > 32767:
            y = 32767
        elif y < -32768:
            y = -32768

        pcm_chunk[i] = y
        energy_sum += y if y >= 0 else -y

    return energy_sum // CHUNK_SAMPLES, prev_x, prev_y


def drain_mic(audio_in, raw_buf, pcm_chunk, n_chunks, prev_x, prev_y):
    """Discard stale DMA chunks while keeping DC blocker state settled."""
    for _ in range(n_chunks):
        if audio_in.readinto(raw_buf) == len(raw_buf):
            _, prev_x, prev_y = process_chunk(raw_buf, pcm_chunk, prev_x, prev_y)
    return prev_x, prev_y


def connect_wifi():
    if WIFI_SSID == "YOUR_WIFI_SSID" or SERVER_URL == "YOUR_SERVER_URL":
        return None
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        print("Connecting Wi-Fi...")
        wlan.connect(WIFI_SSID, WIFI_PASS)
        deadline = time.ticks_add(time.ticks_ms(), 15000)
        while not wlan.isconnected() and time.ticks_diff(deadline, time.ticks_ms()) > 0:
            time.sleep_ms(300)
    if wlan.isconnected():
        print("Wi-Fi connected:", wlan.ifconfig()[0])
        return wlan
    print("Wi-Fi connect failed; running offline-only.")
    return None


def send_text_to_server(wlan, text):
    if wlan is None or SERVER_URL == "YOUR_SERVER_URL":
        return
    if not wlan.isconnected():
        wlan = connect_wifi()
        if wlan is None:
            return
    headers = {"Content-Type": "application/json"}
    if SERVER_TOKEN:
        headers["Authorization"] = "Bearer " + SERVER_TOKEN
    resp = None
    try:
        resp = urequests.post(SERVER_URL, json={"text": text}, headers=headers)
        print("Server API status:", resp.status_code)
    except Exception as exc:
        print("Server API error:", exc)
    finally:
        if resp is not None:
            resp.close()


def mute_speaker_pins():
    for pin_num in SPK_PINS:
        Pin(pin_num, Pin.OUT, value=0)


def main():
    mute_speaker_pins()
    wlan = connect_wifi()
    audio_in = init_mic()
    raw_buf = bytearray(CHUNK_SAMPLES * 4)
    pcm_chunk = array.array("h", [0] * CHUNK_SAMPLES)

    pre_roll = []
    recorded = bytearray()
    is_recording = False
    recorded_chunks = 0
    silent_chunks = 0

    prev_x, prev_y = drain_mic(audio_in, raw_buf, pcm_chunk, 8, 0, 0)

    print("BabyTalk Offline English STT ready! Speak into INMP441...")

    try:
        while True:
            nbytes = audio_in.readinto(raw_buf)
            if nbytes != len(raw_buf):
                continue

            avg_level, prev_x, prev_y = process_chunk(
                raw_buf, pcm_chunk, prev_x, prev_y
            )
            chunk_bytes = bytes(pcm_chunk)

            if not is_recording:
                pre_roll.append(chunk_bytes)
                if len(pre_roll) > PRE_ROLL_CHUNKS:
                    pre_roll.pop(0)

                if avg_level >= VAD_START_AVG:
                    is_recording = True
                    recorded = bytearray()
                    for b in pre_roll:
                        recorded.extend(b)
                    pre_roll.clear()
                    recorded_chunks = len(recorded) // (CHUNK_SAMPLES * 2)
                    silent_chunks = 0
                    print("\n[Listening...]")
            else:
                recorded.extend(chunk_bytes)
                recorded_chunks += 1

                if avg_level < VAD_END_AVG:
                    silent_chunks += 1
                else:
                    silent_chunks = 0

                if (
                    silent_chunks >= SILENCE_CHUNKS
                    or (len(recorded) // 2) >= MAX_SAMPLES
                ):
                    if recorded_chunks >= MIN_CHUNKS:
                        print("[Transcribing offline...]")
                        text = stt.transcribe(recorded)
                        if text:
                            print("You said:", text)
                            send_text_to_server(wlan, text)
                        else:
                            print("(no speech recognized)")

                    is_recording = False
                    recorded = bytearray()
                    recorded_chunks = 0
                    silent_chunks = 0
                    prev_x, prev_y = drain_mic(
                        audio_in, raw_buf, pcm_chunk, 4, prev_x, prev_y
                    )

    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        audio_in.deinit()


if __name__ == "__main__":
    main()
