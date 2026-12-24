# Harikson robot firmware

Sketch: `Prabhu_WS_Client/Prabhu_WS_Client.ino` (Arduino needs the folder name
to match the .ino name; open the .ino from inside that folder).

## Board settings (Arduino IDE → Tools)
- Board: ESP32S3 Dev Module, ESP32 core 3.3.12
- Flash Size: 16MB, PSRAM: OPI PSRAM
- Partition Scheme: **ESP SR 16M** (keep it; `partitions.csv` next to the sketch overrides the layout)
- Erase All Flash: **Disabled** (NVS holds the factory secret and token)
- Library: ArduinoJson v7 (Benoit Blanchon). The WebSockets library is no longer needed.

The ESP32 core folder has `boards.local.txt` raising the size limit for ESP SR 16M
from 3 MB to 6 MB. A core update removes it; re-create it at
`~/Library/Arduino15/packages/esp32/hardware/esp32/<version>/boards.local.txt`:
```
esp32s3.menu.PartitionScheme.esp_sr_16.upload.maximum_size=6291456
```

## Partitions (`partitions.csv`)
| Name | Offset | Size | Use |
|---|---|---|---|
| nvs | 0x9000 | 20 KB | factory secret, token, reset flag |
| otadata | 0xE000 | 8 KB | which app slot boots |
| app0 / app1 | 0x10000 / 0x610000 | 6 MB each | firmware, OTA |
| model | 0xC10000 | 3.9 MB | ESP-SR wake-word model (srmodels.bin) |
| coredump | 0xFF0000 | 64 KB | crash dumps |

## Pins (frozen, tested)
| Part | Pins |
|---|---|
| Mics (I2S) | BCLK 4, WS 5, SD 6 |
| Speaker MAX98357A | BCLK 12, LRC 13, DIN 14 |
| Motors DRV8833 | EEP 11, mouth 7/8, hand 9/10 |
| BOOT button | GPIO 0 |
| Mic-off switch (board V1.3, LOW = off) | GPIO 21 |
| Chest button (board V1.3, LOW = pressed) | GPIO 47 |
| Volume + / - (button board, LOW = pressed) | GPIO 15 / 16 |
| RGB ring, 8 x WS2812B (board V1.7) | GPIO 2 |
| ESP32 board's own RGB LED, if any (same colours) | GPIO 48 |

Firmware 0.7.0: the name given in the app is saved and the robot restarts once (when idle) to learn it. "Harikson" always works too. **Compiled, not yet tried on a real robot.**

Firmware 0.6.0: RGB light, colours in `hardware/README.md`. If the onboard LED stays dark, your board may have it on GPIO 38: change `LIGHT_ONBOARD`.

Firmware 0.5.0: volume + / - change 10% a press (hold to repeat), also offline; the robot tells the server, so the app follows.

Firmware 0.4.0: chest button short press = talk (also stops an alarm, answers or ends a call), 3 s = Wi-Fi setup, 15 s = factory reset. With the switch off, the app cannot unmute. `MOT_MAX 153` keeps the 3 V N20 motors at 3 V average from the 5 V supply.

## Server switch
`#define USE_TLS` near the top:
- `0`: local test, `ws://192.168.1.14:8765` (run the backend with `ELEVEN_ALLOW_TEST_TOKEN=1`)
- `1`: cloud, `wss://harikson.neuravolt.in`, certificate checked against ISRG Root X1 (valid till 2035)

## Robot login
1. Server: `python3 factory.py PR-XXXXXXXX` (ID from Serial `[ID] PR-...`) prints the factory secret once.
2. Serial Monitor (line ending: Newline): send `F<secret>`.
3. The robot calls `/v1/register`, saves its token in NVS, connects, and says a 6-digit pairing code.
4. Owner enters robot ID + code in the portal.

No factory secret = dev robot, logs in with `test-token` (local server only).

## Serial commands
`h` help, `F<secret>` save factory secret, plus the existing mic-meter and motor-test keys (see `h`).

## OTA updates
Server sends `ota` after login if a newer release exists. The robot downloads it when idle
(`/v1/firmware/<version>`, robot token), checks SHA-256, installs into the other app slot and
restarts. The new firmware must reach the server (welcome or pairing code) within 5 minutes,
or the bootloader rolls back. Publishing: see `eleven_platform/DEPLOY_HARIKSON.md`.

## Alarms (work without internet)
The server sends the robot its next 20 alarms at login and whenever one is added, deleted or
fires; the robot saves them in NVS. Online at alarm time: the server speaks the alarm.
Offline: the robot beeps every 2 s for 60 s; a short BOOT press stops it. Daily alarms move to
the next day. Time comes from SNTP (no RTC): after a power cut the robot needs Wi-Fi once
before it can ring; alarms more than 10 min late are skipped. Factory reset clears them.

## BOOT-button factory reset
Hold BOOT 8 s while running: token, alarms and Wi-Fi deleted, volume 70, 1 s beep, Wi-Fi
setup opens; once on Wi-Fi it re-registers with `reset: true` (server removes owner, their
alarms/routines/mesh nodes). Kept: factory secret. Holding BOOT at power-on enters flash mode
instead.

## Wi-Fi setup
With no Wi-Fi saved (new robot, or after factory reset) the robot opens an open Wi-Fi
network `Harikson-XXXX` (last 4 of its ID) and beeps. Join it from a phone: the setup page
opens by itself (or go to 192.168.4.1). Pick the network, type the password, Save: the robot
stores it in NVS and restarts. If the saved Wi-Fi fails at power-on (wrong password, new router), the setup network opens
for 10 minutes, then the robot restarts and tries again. To change Wi-Fi any time, hold BOOT 3 s
and release (before 8 s):
the setup network opens for 10 minutes, then the robot restarts on the old Wi-Fi.
`secrets.h` is optional; if present its Wi-Fi is used only when nothing is saved (dev robot).

## Pairing sticker
`factory.py` saves `stickers/<ID>.svg`, a QR code for `https://harikson.neuravolt.in/app/?pair=<ID>`.
Scanning it opens the portal with the robot's ID filled in; the owner types the 6-digit code
the robot speaks. The sticker holds no secret.

## Open items
- Test OTA + rollback on the real robot (release a build that cannot log in; it must roll back)
- Wake-word accuracy, echo and Opus on the real robot (TESTING.md sections 16 and 17)
- Test the Wi-Fi setup page on the robot (Android and iPhone; robot needs 2.4 GHz Wi-Fi)

## Mic mute and offline reply

- Short BOOT press (under 3 s): microphone off/on. Falling tone = off, rising tone = on.
  Also from the app (Devices → Mute Mic) or by voice ("turn off your microphone"); only the
  button or the app turns it back on. Saved across power cuts. While muted the robot ignores
  the wake word and gives one low beep. If an alarm is ringing, a short press stops the alarm instead.
- No internet: after the wake word the robot says "Sorry, I am offline right now. Please check
  the Wi-Fi." from a clip stored in flash (`offline_clip.h`, about 140 KB).

## Calls (0.3.0)

- Two robots: both sides talk at once (`ST_CALL`). Echo is removed in software (`esp_aec`, full-duplex mode);
  `hello` says `"duplex": true` and the server decides. Run Serial `e` once per robot to set the echo delay.
  The mouth does not move in this mode: the motor would be heard through the open mic.
- Three or more people, or an older robot in the call: one side at a time.
- Server sends `{"type":"call","state":"ringing"|"active"|"ended","duplex":bool}`. "Harikson" works during a call
  for "end call", "mute" and "unmute".
- Short BOOT press: answers when it rings, hangs up in a call (sends `{"type":"call_button"}`).
- Muted mic: no sound leaves the robot.

## Wake word

"Harikson" and "Hello Harikson", with several pronunciations, because it is not an English dictionary word.
"Eleven" also works until Harikson has been tested. Serial `W<spelling>` adds your own (`W` alone removes it).

## Opus

About 30 kbit/s instead of 256. Off by default; with `USE_OPUS 0` the robot sends raw PCM as before.

1. Arduino IDE: Sketch > Include Library > Add .ZIP Library > `arduino-libopus.zip`
   (https://github.com/pschatzmann/arduino-libopus, commit `bae0f857`, Opus 1.3.1)
2. In `Prabhu_WS_Client.ino`: `#define USE_OPUS 1`, then upload. Serial shows `[AUDIO] Opus` after login.

Size with Opus: 54% of the app slot, 56% with TLS. Used only after the server's `welcome` says `"audio":"opus"`.
Call the encoder and decoder only from `loop()`: this library keeps one shared work buffer.
Its author has retired it for `codec-opus`; this commit compiles and talks to our server, so there is no need to move now.
