/*
  Prabhu Robot - WebSocket Client (Phase 1)
  ==========================================
  Client ke document "How the Robot Talks to the Server" ke hisaab se.

  Is phase mein kya hai:
    - Wi-Fi + WebSocket (ws:// local test, ya wss:// TLS with CA check)
    - hello / welcome login
    - Ping har 30 s, 10 s mein jawab nahi = link dead
    - Reconnect: 1s, 2s, 4s ... 60s tak + random delay
    - Working v3 audio pipeline: HPF 200 Hz (0.92f), 2-mic mode (1/2/3),
      smooth noise gate, tanhf soft limiter, startup beep test, Serial controls
    - Offline "Hello" wake word (ESP_SR MultiNet7) -> bina button ke wake +
      audio stream
    - Simple VAD: chup hone pe speech_end
    - speak_start / binary audio / speak_end -> speaker pe play (80 ms jitter
  buffer)
    - listen_stop, gesture, eyes, alarm_set, alarm_delete, config, ota (abhi
  print)
    - status har 5 min, SNTP time
    - Unknown type / fields ignore

  Abhi NAHI hai (agle phase):
    - Beamforming, RTC alarms
  (Opus: USE_OPUS 1 = ~30 kbit/s, USE_OPUS 0 = raw PCM 256 kbit/s.
   Server "welcome" mein haan bole tabhi chalta hai.)
  (Do-tarfa call: ST_CALL, echo cancel software mein. Serial "e" = echo test +
   delay apne aap set)
  (Alarms: server list NVS mein, offline ho to robot khud beep; BOOT press = band)
  (OTA: server "ota" -> download, SHA-256 check, 5 min mein confirm warna rollback)
  (/v1/register + NVS token ab hai: Serial "F<factory secret>")
  (Wi-Fi: NVS, setup page "Harikson-XXXX"; BOOT 3 s = Wi-Fi badlo)
  (Call: robot-se-robot baat. 2 robot = dono saath bol sakte hain, 3+ = ek waqt ek.
   BOOT chhota press = uthao / kaato, "Harikson" + "end call"/"mute" bhi chalta hai)
  (Mic mute: BOOT chhota press / app / "mic band karo"; offline = flash clip bolta hai)

  Libraries (Arduino Library Manager se install karo):
    - "ArduinoJson" by Benoit Blanchon (v7)
    (WebSockets library ab nahi chahiye - TLS bhi apna TinyWS client)

  Board settings (Arduino IDE -> Tools):
    - Board: ESP32S3 Dev Module
    - Flash Size: 16MB (128Mb)
    - PSRAM: OPI PSRAM
    - Partition Scheme: ESP SR 16M (3MB APP/6MB SPIFFS/3.9MB MODEL)
      Is folder ki partitions.csv usko override karti hai: 2 x 6 MB app (OTA),
      model wahi 0xC10000 pe. Pehli baar: Tools -> Erase All Flash: Enabled
      NAHI (factory secret NVS mein rehta hai).
*/

#if !defined(ARDUINO_PARTITION_esp_sr_16) &&                                   \
    !defined(ARDUINO_PARTITION_esp_sr_32) &&                                   \
    !defined(ARDUINO_PARTITION_esp_sr_8)
#error                                                                         \
    "Arduino IDE -> Tools -> Partition Scheme -> ESP SR 16M (3MB APP/6MB SPIFFS/3.9MB MODEL) select karo!"
#endif

// USE_TLS must be defined before the includes below.
// Local test: 0 (ws://). Cloud: 1 (wss://harikson.neuravolt.in, ISRG root).
#define USE_TLS 0
// 1 = Opus (~30 kbit/s, 256 ki jagah). Pehle Opus library install karo (README).
// Arduino library ko sirf seedhe #include se dhoondhta hai, isliye switch hai.
#ifndef USE_OPUS
#define USE_OPUS 0
#endif

#include "driver/i2s_std.h"
#include "esp32-hal-sr.h"
#include "esp_afe_sr_models.h"
#include "esp_heap_caps.h"
#include "esp_mac.h"
#include "esp_mn_models.h"
#include "esp_mn_speech_commands.h"
#include "esp_random.h"
#include "freertos/FreeRTOS.h"
#include "freertos/stream_buffer.h"
#include "model_path.h"
#include <Arduino.h>
#include <ArduinoJson.h>
#if USE_OPUS
#include <opus.h>
#endif
#include "esp_aec.h"
#include <Preferences.h>
#include <Update.h>
#include "esp_ota_ops.h"
#include "mbedtls/sha256.h"
#if USE_TLS
#include <WiFiClientSecure.h>
#endif
#include <WiFi.h>
#include <math.h>
#include <time.h>

// ===================== Wi-Fi =====================
// Wi-Fi NVS mein ("wssid"/"wpass"), robot ke setup page se bharta hai:
// phone se "Harikson-XXXX" Wi-Fi join karo -> page khulta hai -> Wi-Fi chuno.
// secrets.h (optional, git mein nahi) sirf dev robot ka fallback hai.
#if __has_include("secrets.h")
#include "secrets.h"
#endif
#ifndef WIFI_SSID
#define WIFI_SSID ""
#define WIFI_PASS ""
#endif
#include <DNSServer.h>
#include <WebServer.h>
#include "offline_clip.h"

// ===================== Server =====================
// USE_TLS 0 = local test (laptop pe test_server.py / uvicorn, Mac ka IP)
// USE_TLS 1 = cloud, wss:// + https:// with certificate check
#if USE_TLS
#define SERVER_HOST "harikson.neuravolt.in"
#define SERVER_PORT 443
#else
#define SERVER_HOST "192.168.1.14"
#define SERVER_PORT 8765
#endif
#define SERVER_PATH "/v1/device"

#if USE_TLS
// ISRG Root X1 (Let's Encrypt), valid till 2035. harikson.neuravolt.in ki
// chain: YR1 -> Root YR -> ISRG Root X1 (checked 2026-12-18).
// ponytail: sirf X1; Let's Encrypt cross-sign band kare to "Root YR" bhi add karo
static const char ROOT_CA[] PROGMEM = R"EOF(
-----BEGIN CERTIFICATE-----
MIIFazCCA1OgAwIBAgIRAIIQz7DSQONZRGPgu2OCiwAwDQYJKoZIhvcNAQELBQAw
TzELMAkGA1UEBhMCVVMxKTAnBgNVBAoTIEludGVybmV0IFNlY3VyaXR5IFJlc2Vh
cmNoIEdyb3VwMRUwEwYDVQQDEwxJU1JHIFJvb3QgWDEwHhcNMTUwNjA0MTEwNDM4
WhcNMzUwNjA0MTEwNDM4WjBPMQswCQYDVQQGEwJVUzEpMCcGA1UEChMgSW50ZXJu
ZXQgU2VjdXJpdHkgUmVzZWFyY2ggR3JvdXAxFTATBgNVBAMTDElTUkcgUm9vdCBY
MTCCAiIwDQYJKoZIhvcNAQEBBQADggIPADCCAgoCggIBAK3oJHP0FDfzm54rVygc
h77ct984kIxuPOZXoHj3dcKi/vVqbvYATyjb3miGbESTtrFj/RQSa78f0uoxmyF+
0TM8ukj13Xnfs7j/EvEhmkvBioZxaUpmZmyPfjxwv60pIgbz5MDmgK7iS4+3mX6U
A5/TR5d8mUgjU+g4rk8Kb4Mu0UlXjIB0ttov0DiNewNwIRt18jA8+o+u3dpjq+sW
T8KOEUt+zwvo/7V3LvSye0rgTBIlDHCNAymg4VMk7BPZ7hm/ELNKjD+Jo2FR3qyH
B5T0Y3HsLuJvW5iB4YlcNHlsdu87kGJ55tukmi8mxdAQ4Q7e2RCOFvu396j3x+UC
B5iPNgiV5+I3lg02dZ77DnKxHZu8A/lJBdiB3QW0KtZB6awBdpUKD9jf1b0SHzUv
KBds0pjBqAlkd25HN7rOrFleaJ1/ctaJxQZBKT5ZPt0m9STJEadao0xAH0ahmbWn
OlFuhjuefXKnEgV4We0+UXgVCwOPjdAvBbI+e0ocS3MFEvzG6uBQE3xDk3SzynTn
jh8BCNAw1FtxNrQHusEwMFxIt4I7mKZ9YIqioymCzLq9gwQbooMDQaHWBfEbwrbw
qHyGO0aoSCqI3Haadr8faqU9GY/rOPNk3sgrDQoo//fb4hVC1CLQJ13hef4Y53CI
rU7m2Ys6xt0nUW7/vGT1M0NPAgMBAAGjQjBAMA4GA1UdDwEB/wQEAwIBBjAPBgNV
HRMBAf8EBTADAQH/MB0GA1UdDgQWBBR5tFnme7bl5AFzgAiIyBpY9umbbjANBgkq
hkiG9w0BAQsFAAOCAgEAVR9YqbyyqFDQDLHYGmkgJykIrGF1XIpu+ILlaS/V9lZL
ubhzEFnTIZd+50xx+7LSYK05qAvqFyFWhfFQDlnrzuBZ6brJFe+GnY+EgPbk6ZGQ
3BebYhtF8GaV0nxvwuo77x/Py9auJ/GpsMiu/X1+mvoiBOv/2X/qkSsisRcOj/KK
NFtY2PwByVS5uCbMiogziUwthDyC3+6WVwW6LLv3xLfHTjuCvjHIInNzktHCgKQ5
ORAzI4JMPJ+GslWYHb4phowim57iaztXOoJwTdwJx4nLCgdNbOhdjsnvzqvHu7Ur
TkXWStAmzOVyyghqpZXjFaH3pO3JLF+l+/+sKAIuvtd7u+Nxe5AW0wdeRlN8NwdC
jNPElpzVmbUq4JUagEiuTDkHzsxHpFKVK7q4+63SM1N95R1NbdWhscdCb+ZAJzVc
oyi3B43njTOQ5yOf+1CceWxG1bQVs5ZufpsMljq4Ui0/1lvh+wjChP4kqKOJ2qxq
4RgqsahDYVvTH9w7jXbyLeiNdd8XM2w9U/t7y0Ff/9yi0GE44Za4rF2LN9d11TPA
mRGunUHBcnWEvgJBQl9nJEiU0Zsnvgc/ubhPgXRR4Xq37Z0j4r7g1SgEEzwxA57d
emyPxgcYxn/eR44/KJ4EBs+lVDR3veyJm+kXQ99b21/+jh5Xos1AnX5iItreGCc=
-----END CERTIFICATE-----
)EOF";
#endif

// Login token: factory secret (Serial "F<secret>") hone par /v1/register se
// apna token milta hai aur NVS mein save hota hai. Factory secret nahi hai to
// dev robot ki tarah "test-token" use hota hai (server ELEVEN_ALLOW_TEST_TOKEN=1).
#define DEVICE_TOKEN "test-token"
#define FW_VERSION "0.7.0"
#define DEVICE_LANG "hi"

// ===================== Pins =====================
// Mic 1 (L/R=GND) + Mic 2 (L/R=3.3V), dono SD -> GPIO 6
#define MIC_BCLK GPIO_NUM_4
#define MIC_WS GPIO_NUM_5
#define MIC_SD GPIO_NUM_6

// Speaker MAX98357A  (working v3 setup pins)
#define SPK_BCLK GPIO_NUM_12
#define SPK_LRC GPIO_NUM_13
#define SPK_DIN GPIO_NUM_14

// Motor Driver HW-627 (DRV8833) - Mouth (Motor 1) + Hand (Motor 2)
#define MOT_EEP 11  // Enable/Sleep pin (HIGH = active)
#define MOT_M1_A 7  // Mouth IN1 -> OUT1
#define MOT_M1_B 8  // Mouth IN2 -> OUT2
#define MOT_M2_A 9  // Hand  IN3 -> OUT3
#define MOT_M2_B 10 // Hand IN4 -> OUT4
#define MOT_MAX 153 // N20 3 V motor, 5 V supply: 153/255 = 3 V average. 6 V motor ho to 255

// ===================== Audio settings =====================
#define RATE 16000
#define FRAME_SAMPLES 320               // 20 ms
#define FRAME_BYTES (FRAME_SAMPLES * 2) // 640 bytes PCM16 mono
#define JITTER_BYTES (FRAME_BYTES * 8)  // 160 ms
#define SPK_BUF_BYTES (RATE * 2 * 4)    // 4 sec reply buffer (PSRAM)

// Working v3 audio tuning (Serial se live badal sakte ho)
volatile float g_gain = 0.2f;   // '+' / '-' se badlo
volatile float g_gate = 600.0f; // 'G' / 'g' se badlo (0 = gate off)
volatile int g_micMode = 3;     // 1 = sirf Mic1, 2 = sirf Mic2, 3 = dono
const float HPF_A = 0.92f;      // ~200 Hz se neeche ka bass kaato

#define VAD_MIN_RMS 120.0f // gate + 0.2f gain ke saath chup threshold
#define VAD_FACTOR 3.0f    // noise floor ka kitna guna = bolna
#define SILENCE_MS 600     // itna chup = speech_end
#define WAKE_NO_SPEECH_MS                                                      \
  6500 // wake word ke baad 6.5s chup = silently sleep (Alexa style)
#define FOLLOWUP_NO_SPEECH_MS 15000 // 15s tak koi na bole tabhi IDLE jao
#define MAX_LISTEN_MS 25000         // follow-up wait + sawal ke liye headroom
#define REPLY_WAIT_MS 20000         // speech_end ke baad jawab ka intezaar

// ===================== State =====================
// ST_CALL = do-tarfa call: mic aur speaker saath-saath (echo cancel ke saath)
enum State { ST_IDLE, ST_LISTENING, ST_WAIT_REPLY, ST_SPEAKING, ST_CALL };
static const char *STATE_NAME[] = {"IDLE", "LISTENING", "WAIT_REPLY",
                                   "SPEAKING", "CALL"};
volatile State g_state = ST_IDLE;

struct Frame {
  int16_t s[FRAME_SAMPLES];
  float rms;
};

void handleText(uint8_t *payload, size_t len);
void handleBinary(uint8_t *payload, size_t len);
void onWsConnected();
void onWsDisconnected();

// Lightweight RFC6455 WebSocket client. USE_TLS 1 = same client over TLS
// (WiFiClientSecure + ROOT_CA), koi extra WebSockets library nahi chahiye.
struct TinyWS {
#if USE_TLS
  WiFiClientSecure tcp;
#else
  WiFiClient tcp;
#endif
  const char *host = nullptr;
  uint16_t port = 0;
  const char *path = "/";
  bool up = false;
  uint32_t nextRetryAt = 0;
  uint32_t lastPingMs = 0;
  bool waitPong = false;

  enum RxStage { RX_HDR, RX_EXT, RX_PAY } stage = RX_HDR;
  uint8_t hdr[2], ext[12];
  size_t hdrGot = 0, extNeed = 0, extGot = 0;
  bool fin = false, masked = false;
  uint8_t op = 0, dataOp = 0, maskKey[4];
  size_t payNeed = 0, payGot = 0;

  uint8_t msgBuf[4096], ctrlBuf[128];
  size_t msgLen = 0, ctrlLen = 0;
  bool msgOverflow = false;

  void resetRx() {
    stage = RX_HDR;
    hdrGot = extNeed = extGot = payNeed = payGot = msgLen = ctrlLen = 0;
    msgOverflow = false;
  }

  static void b64Encode16(const uint8_t *in, char *out) {
    static const char *T =
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    int o = 0;
    for (int i = 0; i < 16; i += 3) {
      uint32_t v = ((uint32_t)in[i] << 16) |
                   ((i + 1 < 16) ? ((uint32_t)in[i + 1] << 8) : 0) |
                   ((i + 2 < 16) ? in[i + 2] : 0);
      out[o++] = T[(v >> 18) & 63];
      out[o++] = T[(v >> 12) & 63];
      out[o++] = (i + 1 < 16) ? T[(v >> 6) & 63] : '=';
      out[o++] = (i + 2 < 16) ? T[v & 63] : '=';
    }
    out[o] = '\0';
  }

  void begin(const char *h, uint16_t p, const char *u) {
    host = h;
    port = p;
    path = u;
    nextRetryAt = 0;
#if USE_TLS
    tcp.setCACert(ROOT_CA);
    tcp.setHandshakeTimeout(10); // seconds; default 120 s loop ko rok deta
#endif
  }

  void dropLink() {
    bool wasUp = up;
    up = false;
    tcp.stop();
    resetRx();
    if (wasUp)
      onWsDisconnected();
    else
      scheduleNextRetry();
  }

  void scheduleNextRetry();

  bool sendFrame(uint8_t opcode, const uint8_t *data, size_t len) {
    if (!up || !tcp.connected() || len > 1024)
      return false;
    static uint8_t txBuf[1040];
    size_t hlen = 2;
    txBuf[0] = 0x80 | (opcode & 0x0F);
    if (len <= 125) {
      txBuf[1] = 0x80 | (uint8_t)len;
    } else {
      txBuf[1] = 0x80 | 126;
      txBuf[2] = (len >> 8) & 0xFF;
      txBuf[3] = len & 0xFF;
      hlen = 4;
    }
    uint8_t m[4];
    esp_fill_random(m, 4);
    memcpy(txBuf + hlen, m, 4);
    for (size_t i = 0; i < len; i++) {
      txBuf[hlen + 4 + i] = data[i] ^ m[i & 3];
    }
    size_t total = hlen + 4 + len;
    return tcp.write(txBuf, total) == total;
  }

  bool sendTXT(const String &s) {
    return sendFrame(0x01, (const uint8_t *)s.c_str(), s.length());
  }

  bool sendBIN(const uint8_t *payload, size_t len) {
    return sendFrame(0x02, payload, len);
  }

  bool tryConnect() {
    tcp.stop();
    if (!tcp.connect(host, port, 3000)) {
      return false;
    }
#if !USE_TLS
    tcp.setNoDelay(true);
#endif

    uint8_t rnd[16];
    char key[28];
    esp_fill_random(rnd, sizeof(rnd));
    b64Encode16(rnd, key);

    char req[256];
    snprintf(req, sizeof(req),
             "GET %s HTTP/1.1\r\n"
             "Host: %s:%u\r\n"
             "Upgrade: websocket\r\n"
             "Connection: Upgrade\r\n"
             "Sec-WebSocket-Key: %s\r\n"
             "Sec-WebSocket-Version: 13\r\n\r\n",
             path, host, (unsigned)port, key);
    tcp.print(req);

    // Byte-by-byte header read until \r\n\r\n so following WS bytes stay intact
    char statusLine[64];
    size_t slLen = 0;
    bool gotStatus = false;
    uint32_t match = 0;
    uint32_t t0 = millis();
    while (millis() - t0 < 3000) {
      if (!tcp.available()) {
        if (!tcp.connected()) {
          tcp.stop();
          return false;
        }
        delay(2);
        continue;
      }
      uint8_t c = (uint8_t)tcp.read();
      if (!gotStatus) {
        if (c == '\r' || c == '\n') {
          statusLine[slLen] = '\0';
          gotStatus = true;
        } else if (slLen + 1 < sizeof(statusLine)) {
          statusLine[slLen++] = (char)c;
        }
      }
      match = (match << 8) | c;
      if (match == 0x0D0A0D0AUL) {
        if (!strstr(statusLine, " 101")) {
          tcp.stop();
          return false;
        }
        up = true;
        waitPong = false;
        lastPingMs = millis();
        resetRx();
        onWsConnected();
        return true;
      }
    }
    tcp.stop();
    return false;
  }

  void processFrameComplete() {
    if (op == 0x09) { // PING -> PONG
      sendFrame(0x0A, ctrlBuf, ctrlLen);
    } else if (op == 0x0A) { // PONG
      waitPong = false;
    } else if (op == 0x08) { // CLOSE
      dropLink();
    } else if (fin) {
      if (!msgOverflow) {
        if (dataOp == 0x01) {
          msgBuf[msgLen < sizeof(msgBuf) ? msgLen : sizeof(msgBuf) - 1] = '\0';
          handleText(msgBuf, msgLen);
        } else if (dataOp == 0x02) {
          handleBinary(msgBuf, msgLen);
        }
      }
      msgLen = 0;
      msgOverflow = false;
    }
    stage = RX_HDR;
    hdrGot = extNeed = extGot = payNeed = payGot = ctrlLen = 0;
  }

  void loop() {
    if (!up) {
      if (WiFi.status() == WL_CONNECTED &&
          (int32_t)(millis() - nextRetryAt) >= 0) {
        if (!tryConnect()) {
          scheduleNextRetry();
        }
      }
      return;
    }

    if (!tcp.connected() && !tcp.available()) {
      dropLink();
      return;
    }

    for (int iter = 0; iter < 48 && tcp.available() && up; iter++) {
      if (stage == RX_HDR) {
        while (hdrGot < 2 && tcp.available()) {
          hdr[hdrGot++] = (uint8_t)tcp.read();
        }
        if (hdrGot < 2)
          break;
        fin = (hdr[0] & 0x80) != 0;
        op = hdr[0] & 0x0F;
        if (op == 0x01 || op == 0x02) {
          dataOp = op;
          msgLen = 0;
          msgOverflow = false;
        }
        masked = (hdr[1] & 0x80) != 0;
        uint8_t len7 = hdr[1] & 0x7F;
        extNeed = (len7 == 126 ? 2 : (len7 == 127 ? 8 : 0)) + (masked ? 4 : 0);
        payNeed = len7;
        extGot = 0;
        payGot = 0;
        ctrlLen = 0;
        stage = extNeed ? RX_EXT : (payNeed ? RX_PAY : RX_HDR);
        if (stage == RX_HDR) {
          processFrameComplete();
        }
      } else if (stage == RX_EXT) {
        while (extGot < extNeed && tcp.available()) {
          ext[extGot++] = (uint8_t)tcp.read();
        }
        if (extGot < extNeed)
          break;
        size_t p = 0;
        if ((hdr[1] & 0x7F) == 126) {
          payNeed = ((size_t)ext[0] << 8) | ext[1];
          p = 2;
        } else if ((hdr[1] & 0x7F) == 127) {
          payNeed = ((size_t)ext[4] << 24) | ((size_t)ext[5] << 16) |
                    ((size_t)ext[6] << 8) | ext[7];
          p = 8;
        }
        if (masked) {
          memcpy(maskKey, ext + p, 4);
        }
        stage = payNeed ? RX_PAY : RX_HDR;
        if (stage == RX_HDR) {
          processFrameComplete();
        }
      } else { // RX_PAY
        while (payGot < payNeed && tcp.available()) {
          uint8_t b = (uint8_t)tcp.read();
          if (masked)
            b ^= maskKey[payGot & 3];
          if (op >= 0x08) {
            if (ctrlLen < sizeof(ctrlBuf))
              ctrlBuf[ctrlLen++] = b;
          } else {
            if (msgLen + 1 < sizeof(msgBuf)) {
              msgBuf[msgLen++] = b;
            } else {
              msgOverflow = true;
            }
          }
          payGot++;
        }
        if (payGot < payNeed)
          break;
        processFrameComplete();
      }
    }

    if (up) {
      uint32_t now = millis();
      if (waitPong && now - lastPingMs > 10000) {
        Serial.println("[WS] Ping timeout");
        dropLink();
      } else if (!waitPong && now - lastPingMs > 30000) {
        lastPingMs = now;
        waitPong = true;
        sendFrame(0x09, nullptr, 0);
      }
    }
  }
} ws;
bool wsConnected = false;
uint32_t backoffMs = 1000;

struct RefFrame {
  int16_t s[FRAME_SAMPLES];
  int n;
};

i2s_chan_handle_t rxCh = nullptr, txCh = nullptr;
QueueHandle_t micQ = nullptr;
QueueHandle_t refQ = nullptr;
StreamBufferHandle_t spkBuf = nullptr;
StaticStreamBuffer_t spkBufStruct;
uint8_t *spkStorage = nullptr;

// Wake word: direct AFE ("MR" + AEC) + MultiNet7 ("Harikson")
const esp_afe_sr_iface_t *g_afe = nullptr;
esp_afe_sr_data_t *g_afeData = nullptr;
const esp_mn_iface_t *g_mn = nullptr;
model_iface_data_t *g_mnData = nullptr;
int g_afeChunk = 0;
int g_afeChans = 2;

bool g_srReady = false;
volatile bool g_srActive = false;
volatile bool g_srCleanReq = false;
volatile bool g_wakeReq = false;
int g_nameCmd = 99;              // is id se aage = robot ka apna naam
volatile bool g_ownName = false; // abhi apne naam se jaaga
bool g_nameRestart = false;      // naya naam aaya: khali hone par restart
uint32_t g_srRearmAt = 0;
bool g_followUpPending = false;
uint32_t g_followupAt = 0;
uint32_t g_noSpeechLimitMs = FOLLOWUP_NO_SPEECH_MS;

char deviceId[16];
int g_turn = 0;
int g_playTurn = -1;
int g_volume = 70; // 0..100%, server "welcome"/"config" se aata hai
uint32_t g_volShowUntil = 0; // light pe volume dikhao
bool g_volUnsent = false; // button se badla, server ko abhi nahi bataya
bool g_micMuted = false; // privacy: wake word ignore (BOOT chhota press / app / voice), NVS "micmute"
String g_owner = "";
bool g_callLive = false;        // ghanti ya baat chal rahi hai (BOOT = uthao/kaato)
volatile bool g_inCall = false; // baat chal rahi hai: mic khula, server audio aage bhejta hai
volatile bool g_duplex = false; // is call mein dono saath bol sakte hain
bool g_dxOk = false;            // echo canceller ban gaya
volatile bool g_dxTest = false; // echo test chal raha hai (kuch server ko nahi jaata)
volatile int g_refDelay = 0;    // ms: speaker ki awaaz mic tak kitni der se (NVS "refdly", Serial "e")
volatile double g_dxIn = 0, g_dxOut = 0; // echo test: pehle / baad ki energy
bool g_opus = false;            // server ne Opus maan liya
bool g_cmdTurn = false;         // ye turn wake word se shuru hua (robot se baat, call se nahi)

// Login credentials (NVS namespace "harikson")
Preferences prefs;
String g_factorySecret = ""; // NVS "fsecret" - factory pe Serial se daala
String g_wssid = "", g_wpass = ""; // NVS Wi-Fi
bool g_portal = false;              // Wi-Fi setup page chal raha hai
uint32_t g_portalUntil = 0;         // 0 = jab tak Wi-Fi save na ho
DNSServer g_dns;
WebServer g_web(80);
String g_ssidOptions;
String g_token = "";         // NVS "token" - /v1/register se mila
uint32_t g_regRetryAt = 0;
uint32_t g_regBackoffMs = 5000;
bool g_welcomed = false; // is connection pe server ne token maana?
int g_authFails = 0;
bool g_resetPending = false; // NVS "reset" - factory reset server ko batana hai
void forgetToken();

// OTA: server "ota" bhejta hai, robot idle hone par download karta hai
bool g_otaPending = false;
String g_otaVersion, g_otaPath, g_otaSha;
size_t g_otaSize = 0;
bool g_pendingVerify = false; // naya firmware, server se confirm baaki
void otaConfirm();

// Alarms: server list bhejta hai, NVS mein save. Online = server bolta hai,
// offline = robot khud beep karta hai. Time SNTP se (RTC nahi hai).
#define MAX_ALARMS 20
struct Alarm {
  char id[24];
  char label[41];
  uint32_t at; // unix seconds
  bool daily;
};
Alarm g_alarms[MAX_ALARMS];
int g_alarmCount = 0;
uint32_t g_ringUntil = 0; // millis() tak beep (0 = band)
void alarmsSet(JsonArrayConst items, bool save);

// BOOT button (GPIO 0, dabane pe LOW): 8 s daba ke rakho = factory reset
#define RESET_BTN GPIO_NUM_0
#define WIFI_HOLD_MS 3000 // BOOT 3 s (chhod do 8 s se pehle) = Wi-Fi setup
#define RESET_HOLD_MS 8000
// Board V1.3 (kuch na laga ho to pull-up ki wajah se purane wiring pe bhi theek)
#define CHEST_BTN 47 // dabane pe LOW: chhota press = baat karo, 3 s = Wi-Fi setup, 15 s = factory reset
#define CHEST_RESET_MS 15000
#define MIC_SW 21 // mic-off switch: LOW = mic ki power kati hui
#define VOL_UP_BTN 15 // side ke volume button, dabane pe LOW: ek press = 10%, dabaye rakho = chalta rahe
#define VOL_DOWN_BTN 16
#define VOL_STEP 10
#define LIGHT_PIN 2      // RGB ring (WS2812B), chest button ke aas-paas
#define LIGHT_ONBOARD 48 // ESP32 board ki apni RGB LED (kuch board pe 38), wahi rang
#define LIGHT_N 8
#define LIGHT_MAX 60 // 0..255, chamak ki seema: poora safed = lagbhag 0.12 A

// Speaker task ke saath share
volatile bool g_playActive = false;
volatile bool g_playStarted = false;
volatile bool g_speakEndRx = false;
volatile bool g_playDone = false;
volatile bool g_flushReq = false;
volatile bool g_beepReq = false;
volatile bool g_chimeReq = false;

// Mic live monitor stats (optional 'm' command)
bool g_micMonitor = false;
volatile float g_statM1 = 0;
volatile float g_statM2 = 0;
volatile float g_statEnv = 0;
volatile bool g_statGateOpen = false;

// VAD
float noiseFloor = 80.0f;
bool heardSpeech = false;
int speechFrames = 0;
uint32_t silenceMs = 0, listenMs = 0, waitStart = 0;
uint32_t lastStatus = 0;

// ===================== Helpers =====================
void scheduleSrRearm(uint32_t delayMs) {
  if (g_srReady)
    g_srRearmAt = millis() + delayMs;
}

void setState(State s) {
  if (g_state != s) {
    Serial.printf("[STATE] %s -> %s\n", STATE_NAME[g_state], STATE_NAME[s]);
    g_state = s;
    if (s == ST_IDLE) {
      if (!g_followupAt)
        scheduleSrRearm(250);
    } else if (s == ST_SPEAKING || s == ST_CALL) {
      g_srRearmAt = 0;
      if (g_srReady) {
        g_srCleanReq = true;
        g_srActive = true; // Allow wake-word barge-in via AEC
      }
    } else {
      g_srRearmAt = 0;
      g_srActive = false;
    }
  }
}

void sendJson(JsonDocument &doc) {
  if (!wsConnected)
    return;
  String out;
  serializeJson(doc, out);
  ws.sendTXT(out);
  Serial.printf("[TX] %s\n", out.c_str());
}

i2s_std_config_t i2sCfg(gpio_num_t bclk, gpio_num_t ws_, gpio_num_t dout,
                        gpio_num_t din, i2s_data_bit_width_t bits) {
  i2s_std_config_t c = {
      .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(RATE),
      .slot_cfg =
          I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(bits, I2S_SLOT_MODE_STEREO),
      .gpio_cfg =
          {
              .mclk = I2S_GPIO_UNUSED,
              .bclk = bclk,
              .ws = ws_,
              .dout = dout,
              .din = din,
              .invert_flags = {.mclk_inv = false,
                               .bclk_inv = false,
                               .ws_inv = false},
          },
  };
  return c;
}

bool ok(esp_err_t e, const char *what) {
  if (e != ESP_OK) {
    Serial.printf("[ERR] %s -> %s\n", what, esp_err_to_name(e));
    return false;
  }
  Serial.printf("[OK]  %s\n", what);
  return true;
}

bool initAudio() {
  // Mic: I2S0
  i2s_chan_config_t c0 = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
  i2s_std_config_t s0 = i2sCfg(MIC_BCLK, MIC_WS, I2S_GPIO_UNUSED, MIC_SD,
                               I2S_DATA_BIT_WIDTH_32BIT);
  bool good = ok(i2s_new_channel(&c0, nullptr, &rxCh), "Mic channel") &&
              ok(i2s_channel_init_std_mode(rxCh, &s0), "Mic init") &&
              ok(i2s_channel_enable(rxCh), "Mic enable");

  // Speaker: I2S1
  i2s_chan_config_t c1 = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_1, I2S_ROLE_MASTER);
  c1.auto_clear = true;
  i2s_std_config_t s1 = i2sCfg(SPK_BCLK, SPK_LRC, SPK_DIN, I2S_GPIO_UNUSED,
                               I2S_DATA_BIT_WIDTH_16BIT);
  good = good && ok(i2s_new_channel(&c1, &txCh, nullptr), "Speaker channel") &&
         ok(i2s_channel_init_std_mode(txCh, &s1), "Speaker init") &&
         ok(i2s_channel_enable(txCh), "Speaker enable");
  return good;
}

// Speaker test: 440 Hz beep
void beep(int ms) {
  static int16_t buf[256 * 2];
  float ph = 0;
  size_t total = 0;
  int loops = (RATE * ms / 1000) / 256;
  for (int n = 0; n < loops; n++) {
    for (int i = 0; i < 256; i++) {
      int16_t s = (int16_t)(12000 * sinf(ph));
      ph += 2 * PI * 440 / RATE;
      if (ph > 2 * PI)
        ph -= 2 * PI;
      buf[2 * i] = buf[2 * i + 1] = s;
    }
    size_t wr = 0;
    i2s_channel_write(txCh, buf, sizeof(buf), &wr, pdMS_TO_TICKS(500));
    total += wr;
  }
  Serial.printf("[BEEP] %u bytes speaker ko bheje\n", (unsigned)total);
}

// Soft sine tone with fade-in/fade-out envelope (click-free)
void playTone(float freqHz, int ms, float amp) {
  static int16_t buf[128 * 2];
  float ph = 0;
  int totalSamples = (RATE * ms) / 1000;
  int fadeSamples = RATE / 80; // 12.5 ms smooth fade
  int done = 0;
  while (done < totalSamples) {
    int chunk = min(128, totalSamples - done);
    for (int i = 0; i < chunk; i++) {
      int k = done + i;
      float env = 1.0f;
      if (k < fadeSamples)
        env = (float)k / fadeSamples;
      else if (totalSamples - k < fadeSamples)
        env = (float)(totalSamples - k) / fadeSamples;
      int16_t s = (int16_t)(amp * env * sinf(ph));
      ph += 2.0f * PI * freqHz / RATE;
      if (ph > 2.0f * PI)
        ph -= 2.0f * PI;
      buf[2 * i] = buf[2 * i + 1] = s;
    }
    size_t wr = 0;
    i2s_channel_write(txCh, buf, chunk * 4, &wr, pdMS_TO_TICKS(200));
    done += chunk;
  }
}

// Alexa-style pleasant rising "uh-huh" wake chime (~200 ms)
void playWakeChime() {
  float scale = max(g_volume, 25) / 100.0f;
  playTone(587.33f, 80, 9000.0f * scale); // D5
  vTaskDelay(pdMS_TO_TICKS(15));
  playTone(880.0f, 110, 10500.0f * scale); // A5
}

// Flash se recorded clip bajao (internet ke bina bhi)
void playClip(const int16_t *pcm, size_t n) {
  static int16_t buf[256 * 2];
  float gain = max(g_volume, 30) / 100.0f;
  for (size_t done = 0; done < n;) {
    size_t chunk = min((size_t)256, n - done);
    for (size_t i = 0; i < chunk; i++)
      buf[2 * i] = buf[2 * i + 1] = (int16_t)(pcm[done + i] * gain);
    size_t wr = 0;
    i2s_channel_write(txCh, buf, chunk * 4, &wr, pdMS_TO_TICKS(200));
    done += chunk;
  }
}

// Mic band/chalu: girta sur = band, chadhta sur = chalu. Server ko bhi batao (app sync).
void setMicMuted(bool m, bool tellServer) {
  if (!m && digitalRead(MIC_SW) == LOW) // switch band hai: app/awaaz se chalu nahi ho sakta
    m = tellServer = true;
  bool changed = (m != g_micMuted);
  g_micMuted = m;
  prefs.putBool("micmute", m);
  Serial.printf("[MIC] %s\n", m ? "MUTED (wake word off)" : "on");
  if (changed && g_state == ST_IDLE) { // bolte waqt tone nahi (reply audio se takraav)
    float scale = max(g_volume, 25) / 100.0f;
    playTone(m ? 660.0f : 440.0f, 90, 9000.0f * scale);
    vTaskDelay(pdMS_TO_TICKS(15));
    playTone(m ? 440.0f : 660.0f, 120, 9000.0f * scale);
  }
  if (tellServer && wsConnected) {
    JsonDocument d;
    d["type"] = "mute";
    d["muted"] = m;
    sendJson(d);
  }
}

void printHelp() {
  Serial.println("Commands:  b = beep   + / - = awaaz   G / g = gate zyada/kam "
                 "(0 = gate off)");
  Serial.println("           1 = sirf Mic1   2 = sirf Mic2   3 = dono mic   m "
                 "= mic meter on/off   t = motor test");
  Serial.println("           e = call echo test (22 s, shaant kamra)   "
                 "W<spelling> = extra wake word, jaise Wharik son");
  Serial.println("           F<secret> = factory secret save karo (register "
                 "ke liye)   BOOT 8 s = factory reset");
  Serial.println("           BOOT chhota press = mic mute/unmute (alarm baj raha ho "
                 "to alarm band, call ho to uthao/kaato)   BOOT 3 s = Wi-Fi setup");
  Serial.println("           Chest button: chhota press = baat karo   3 s = Wi-Fi setup   15 s = factory reset");
}

// ===================== HW-627 (DRV8833) Motors =====================
volatile uint16_t g_mouthLevel = 0;
volatile uint8_t g_gestureReq = 0; // 1=wave, 2=raise, 3=rest, 4=test

// DRV8833: PWM on one IN pin, other LOW = speed control (same wiring).
// speed -255..255; tune the 110..220 values in motorTask if a motor stalls.
void setMotorRaw(int pinA, int pinB, int speed) {
  speed = constrain(speed, -MOT_MAX, MOT_MAX);
  analogWrite(pinA, speed > 0 ? speed : 0);
  analogWrite(pinB, speed < 0 ? -speed : 0);
}

void motorTask(void *) {
  pinMode(MOT_EEP, OUTPUT);
  digitalWrite(MOT_EEP, LOW);
  pinMode(MOT_M1_A, OUTPUT);
  pinMode(MOT_M1_B, OUTPUT);
  pinMode(MOT_M2_A, OUTPUT);
  pinMode(MOT_M2_B, OUTPUT);
  setMotorRaw(MOT_M1_A, MOT_M1_B, 0);
  setMotorRaw(MOT_M2_A, MOT_M2_B, 0);

  uint8_t handMode = 0;
  uint32_t handStepAt = 0;
  uint8_t handStep = 0;
  bool mouthOpen = false;
  uint32_t mouthToggleAt = 0;

  for (;;) {
    uint8_t req = g_gestureReq;
    if (req) {
      g_gestureReq = 0;
      handMode = req;
      handStep = 0;
      handStepAt = millis();
    }

    bool active = false;

    // 1) Mouth lip-sync during ST_SPEAKING
    if (g_state == ST_SPEAKING && g_mouthLevel > 900) {
      active = true;
      if ((int32_t)(millis() - mouthToggleAt) >= 0) {
        mouthOpen = !mouthOpen;
        mouthToggleAt = millis() + (mouthOpen ? 90 : 75);
        int pwr = map(min((int)g_mouthLevel, 12000), 900, 12000, 130, 220);
        setMotorRaw(MOT_M1_A, MOT_M1_B, mouthOpen ? pwr : -110);
      }
    } else if (handMode == 4) {
      active = true;
      setMotorRaw(MOT_M1_A, MOT_M1_B, (handStep % 2 == 0) ? 180 : -150);
    } else {
      mouthOpen = false;
      setMotorRaw(MOT_M1_A, MOT_M1_B, 0);
    }

    // 2) Hand gesture state machine
    if (handMode) {
      active = true;
      uint32_t now = millis();
      if (handMode == 1 || handMode == 4) { // wave / test (2 cycles)
        if ((int32_t)(now - handStepAt) >= 0) {
          if (handStep < 4) {
            setMotorRaw(MOT_M2_A, MOT_M2_B, (handStep % 2 == 0) ? 190 : -190);
            handStep++;
            handStepAt = now + 240;
          } else {
            setMotorRaw(MOT_M2_A, MOT_M2_B, 0);
            handMode = 0;
          }
        }
      } else if (handMode == 2) { // raise
        if ((int32_t)(now - handStepAt) >= 0) {
          if (handStep == 0) {
            setMotorRaw(MOT_M2_A, MOT_M2_B, 190);
            handStep = 1;
            handStepAt = now + 300;
          } else {
            setMotorRaw(MOT_M2_A, MOT_M2_B, 0);
            handMode = 0;
          }
        }
      } else if (handMode == 3) { // rest
        if ((int32_t)(now - handStepAt) >= 0) {
          if (handStep == 0) {
            setMotorRaw(MOT_M2_A, MOT_M2_B, -190);
            handStep = 1;
            handStepAt = now + 300;
          } else {
            setMotorRaw(MOT_M2_A, MOT_M2_B, 0);
            handMode = 0;
          }
        }
      }
    } else {
      setMotorRaw(MOT_M2_A, MOT_M2_B, 0);
    }

    digitalWrite(MOT_EEP, active ? HIGH : LOW);
    vTaskDelay(pdMS_TO_TICKS(20));
  }
}

// ===================== RGB light =====================
// Ek frame banao: neela = sun raha, ghoomta neela = soch raha, hara = bol raha / call,
// laal = mic band, narangi = internet nahi (blink = Wi-Fi setup), halka safed = wake word ka intezaar
void lightFrame(uint32_t t, uint8_t px[LIGHT_N][3]) {
  memset(px, 0, LIGHT_N * 3);
  auto all = [&](int r, int g, int b) {
    for (int i = 0; i < LIGHT_N; i++)
      px[i][0] = r, px[i][1] = g, px[i][2] = b;
  };
  const int M = LIGHT_MAX;
  int wave = abs((int)(t % 2000) - 1000) * M / 1000; // 0..M..0, 2 second
  bool blink = t % 1000 < 500;
  static int voice = 0;
  if ((int32_t)(g_volShowUntil - t) > 0) {
    for (int i = 0; i < (g_volume * LIGHT_N + 99) / 100; i++)
      px[i][0] = px[i][1] = px[i][2] = M / 2;
  } else if (g_ringUntil) { // alarm
    if (blink)
      all(M, M, M);
  } else if (g_callLive) {
    all(0, max(wave, 4), 0);
  } else if (g_state == ST_LISTENING) {
    all(0, 0, M);
  } else if (g_state == ST_WAIT_REPLY) {
    int head = t / 90 % LIGHT_N;
    for (int i = 0; i < 4; i++)
      px[(head + LIGHT_N - i) % LIGHT_N][2] = M >> i;
  } else if (g_state == ST_SPEAKING) {
    int want = min((int)g_mouthLevel, 9000) * (M - 8) / 9000;
    voice = max(want, voice * 4 / 5); // tez chadho, dheere utro
    all(0, 8 + voice, 0);
  } else if (g_portal) {
    if (blink)
      all(M, M / 4, 0);
  } else if (g_micMuted) {
    all(M / 3, 0, 0);
  } else if (!wsConnected) {
    all(M / 3, M / 12, 0);
  } else {
    all(2, 2, 2);
  }
}

void lightTask(void *) {
  static rmt_data_t sym[LIGHT_N * 24];
  uint8_t px[LIGHT_N][3], old[LIGHT_N][3];
  memset(old, 255, sizeof(old));
  uint32_t sentAt = 0;
  bool ok = rmtInit(LIGHT_PIN, RMT_TX_MODE, RMT_MEM_NUM_BLOCKS_3, 10000000); // 0.1 us
  if (!ok)
    Serial.println("[LIGHT] Ring start nahi hui");
  for (;; vTaskDelay(pdMS_TO_TICKS(30))) {
    uint32_t t = millis();
    lightFrame(t, px);
    if (!memcmp(px, old, sizeof(px)) && t - sentAt < 1000)
      continue; // wahi rang: sirf har second dobara (ring baad mein lage to bhi chale)
    memcpy(old, px, sizeof(px));
    sentAt = t;
    rgbLedWrite(LIGHT_ONBOARD, px[0][0] / 2, px[0][1] / 2, px[0][2] / 2);
    if (!ok)
      continue;
    static const uint8_t GRB[3] = {1, 0, 2};
    int n = 0;
    for (int i = 0; i < LIGHT_N; i++)
      for (int c = 0; c < 3; c++)
        for (int bit = 7; bit >= 0; bit--, n++) {
          bool one = px[i][GRB[c]] >> bit & 1;
          sym[n].level0 = 1;
          sym[n].duration0 = one ? 8 : 4;
          sym[n].level1 = 0;
          sym[n].duration1 = one ? 4 : 8;
        }
    rmtWrite(LIGHT_PIN, sym, LIGHT_N * 24, 50);
  }
}

// ===================== ESP_SR Wake Word ("Harikson" / "Hello Harikson")
// =====================
extern "C" char *flite_g2p(const char *text, int is_en);

static void addWakePhrase(int id, const char *phrase) {
  char *ph = *phrase ? flite_g2p(phrase, 1) : nullptr;
  if (ph) {
    Serial.printf("[SR] cmd=%d '%s' -> phonemes='%s'\n", id, phrase, ph);
    esp_mn_commands_phoneme_add(id, phrase, ph);
    free(ph);
  }
}

bool initSr() {
  srmodel_list_t *models = esp_srmodel_init("model");
  if (!models) {
    Serial.println("[ERR] SR models partition not found");
    return false;
  }

  afe_config_t *afeCfg =
      afe_config_init("MR", models, AFE_TYPE_SR, AFE_MODE_LOW_COST);
  if (!afeCfg) {
    Serial.println("[ERR] afe_config_init fail");
    return false;
  }
  afeCfg->aec_init = true;
  afeCfg->aec_mode = AEC_MODE_SR_LOW_COST;
  afeCfg->wakenet_init = false;
  afeCfg->wakenet_model_name = nullptr;
  afeCfg->memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;

  g_afe = esp_afe_handle_from_config(afeCfg);
  g_afeData = g_afe ? g_afe->create_from_config(afeCfg) : nullptr;
  afe_config_free(afeCfg);
  if (!g_afeData) {
    Serial.println("[ERR] AFE create fail");
    return false;
  }

  char *mnName = esp_srmodel_filter(models, ESP_MN_PREFIX, ESP_MN_ENGLISH);
  g_mn = mnName ? esp_mn_handle_from_name(mnName) : nullptr;
  g_mnData = g_mn ? g_mn->create(mnName, 5760) : nullptr;
  if (!g_mnData) {
    Serial.println("[ERR] MultiNet7 init fail");
    return false;
  }

  esp_mn_commands_alloc(g_mn, g_mnData);
  // MultiNet7 FST compiler indexes arrays by (command_id - 1), so IDs must be
  // >= 1
  // "Harikson" English dictionary ka shabd nahi hai, isliye kai ucchaaran.
  // Robot pe theek na sune to Serial "W<spelling>" se apna ucchaaran jodo.
  addWakePhrase(1, "harikson");
  addWakePhrase(2, "hello harikson");
  addWakePhrase(3, "harry kson");
  addWakePhrase(4, "hurry kson");
  addWakePhrase(5, "eleven"); // purana shabd, jab tak Harikson robot pe test na ho
  int id = 6; // ids ke beech khali jagah nahi chalti
  String extra = prefs.getString("wakeword", ""); // Serial "W" wala
  if (extra.length())
    addWakePhrase(id++, extra.c_str());
  String own = prefs.getString("wakename", ""); // app mein rakha naam
  g_nameCmd = id;
  if (own.length()) {
    addWakePhrase(id++, own.c_str());
    addWakePhrase(id++, ("hello " + own).c_str());
  }
  esp_mn_error_t *err = esp_mn_commands_update();
  if (err) {
    Serial.printf("[ERR] MN command update err=%d\n", err->num);
    return false;
  }
  g_mn->print_active_speech_commands(g_mnData);

  g_afeChunk = g_afe->get_feed_chunksize(g_afeData);
  g_afeChans = g_afe->get_feed_channel_num(g_afeData);
  int fetchChunk = g_afe->get_fetch_chunksize(g_afeData);
  int mnChunk = g_mn->get_samp_chunksize(g_mnData);
  if (g_afeChunk <= 0 || g_afeChans < 2 || fetchChunk != mnChunk) {
    Serial.printf("[ERR] SR config mismatch chunk=%d chans=%d fetch=%d mn=%d\n",
                  g_afeChunk, g_afeChans, fetchChunk, mnChunk);
    return false;
  }
  Serial.printf("[SR] Ready (chunk=%d, chans=%d AEC, model=%s) - \"Harikson\" ya "
                "\"Hello Harikson\" bolo!\n",
                g_afeChunk, g_afeChans, mnName);
  return true;
}

void srDetectTask(void *) {
  for (;;) {
    afe_fetch_result_t *res = g_afe->fetch(g_afeData);
    if (!res || res->ret_value == ESP_FAIL) {
      vTaskDelay(pdMS_TO_TICKS(20));
      continue;
    }
    if (g_srCleanReq) {
      g_srCleanReq = false;
      g_mn->clean(g_mnData);
    }
    if (!g_srActive) {
      continue;
    }
    esp_mn_state_t st = g_mn->detect(g_mnData, res->data);
    if (st == ESP_MN_STATE_DETECTED) {
      esp_mn_results_t *r = g_mn->get_results(g_mnData);
      if (r && r->num > 0) {
        Serial.printf("[SR] Match cmd=%d prob=%.2f (%s)\n", r->command_id[0],
                      r->prob[0], r->string);
        g_srActive = false;
        g_ownName = r->command_id[0] >= g_nameCmd;
        g_wakeReq = true;
      }
      g_mn->clean(g_mnData);
    } else if (st == ESP_MN_STATE_TIMEOUT) {
      g_mn->clean(g_mnData);
    }
  }
}

// ===================== Do-tarfa call: echo cancel =====================
// micTask -> dxQ (mic + speaker ka ref) -> dxTask: AEC -> chup ho to kuch nahi -> micQ
struct DxBlock {
  int16_t mic[FRAME_SAMPLES], ref[FRAME_SAMPLES];
};
QueueHandle_t dxQ = nullptr;
aec_handle_t *g_aec = nullptr;
int g_aecN = 0;
int16_t *g_aecMic = nullptr, *g_aecRef = nullptr, *g_aecOut = nullptr;
#define REF_DELAY_MAX 4096 // samples (256 ms), 2 ki power

bool initDuplex() {
  aec_config_t c = {};
  c.mic_num = c.ref_num = c.out_num = 1;
  c.filter_length = 4;
  c.sample_rate = RATE;
  c.caps = MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT;
  c.mode = AEC_MODE_FD_LOW_COST;
  c.nlp_level = AEC_NLP_LEVEL_AGGR;
  g_aec = aec_create_from_config(&c);
  if (!g_aec)
    return false;
  g_aecN = aec_get_chunksize(g_aec);
  size_t b = g_aecN * sizeof(int16_t);
  uint32_t caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
  g_aecMic = (int16_t *)heap_caps_aligned_alloc(16, b, caps);
  g_aecRef = (int16_t *)heap_caps_aligned_alloc(16, b, caps);
  g_aecOut = (int16_t *)heap_caps_aligned_alloc(16, b, caps);
  dxQ = xQueueCreate(5, sizeof(DxBlock));
  return g_aecN > 0 && g_aecMic && g_aecRef && g_aecOut && dxQ;
}

void dxTask(void *) {
  static DxBlock b;
  static Frame fr, prev;
  int in = 0, out = 0;
  float floorRms = 100;
  int hang = 0;
  for (;;) {
    xQueueReceive(dxQ, &b, portMAX_DELAY);
    for (int i = 0; i < FRAME_SAMPLES; i++) {
      g_aecMic[in] = b.mic[i];
      g_aecRef[in] = b.ref[i];
      if (++in < g_aecN)
        continue;
      in = 0;
      aec_process(g_aec, g_aecMic, g_aecRef, g_aecOut);
      for (int k = 0; k < g_aecN; k++) {
        if (g_dxTest) {
          g_dxIn += (double)g_aecMic[k] * g_aecMic[k];
          g_dxOut += (double)g_aecOut[k] * g_aecOut[k];
        }
        fr.s[out] = g_aecOut[k];
        if (++out < FRAME_SAMPLES)
          continue;
        out = 0;
        float sq = 0;
        for (int j = 0; j < FRAME_SAMPLES; j++)
          sq += (float)fr.s[j] * fr.s[j];
        fr.rms = sqrtf(sq / FRAME_SAMPLES);
        // Shor ka level: turant neeche, dheere upar. Usse 2.5 guna = koi bol raha hai
        floorRms = fr.rms < floorRms ? max(fr.rms, 10.0f) : floorRms * 1.002f;
        bool wasOpen = hang > 0;
        if (fr.rms > max(floorRms * 2.5f, 60.0f * (g_gain / 0.2f)))
          hang = 20; // 400 ms
        else if (hang)
          hang--;
        if (hang && g_state == ST_CALL && !g_dxTest && !g_micMuted) {
          if (!wasOpen)
            xQueueSend(micQ, &prev, 0); // pehle shabd ki shuruaat
          xQueueSend(micQ, &fr, 0);
        }
        prev = fr;
      }
    }
  }
}

// ===================== Mic task =====================
// Har 20 ms ek Frame (PCM16 mono) banata hai aur queue + AFE ("MR") mein daalta
// hai
void micTask(void *) {
  static int32_t raw[FRAME_SAMPLES * 2];
  static int16_t *afeIn = nullptr;
  static int afePos = 0;
  static Frame fr;
  static RefFrame rf = {{0}, 0};
  static int rfPos = 0;
  static DxBlock dx;
  static int16_t refLine[REF_DELAY_MAX]; // speaker ref, g_refDelay ms der se
  static uint32_t refAt = 0;
  float hp1 = 0, hp2 = 0, px1 = 0, px2 = 0; // high-pass state (v3)
  float env = 0, gateGain = 0;              // gate state (v3)

  if (g_srReady && g_afeChunk > 0 && g_afeChans >= 2) {
    afeIn =
        (int16_t *)heap_caps_malloc(g_afeChunk * g_afeChans * sizeof(int16_t),
                                    MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  }

  for (;;) {
    size_t got = 0;
    if (i2s_channel_read(rxCh, raw, sizeof(raw), &got, portMAX_DELAY) != ESP_OK)
      continue;
    int n = got / 8;
    if (n <= 0)
      continue;

    double sq = 0, l1 = 0, l2 = 0;
    int mode = g_micMode;
    float gain = g_gain;
    float gate = g_gate;
    bool call = g_state == ST_CALL;
    bool playing = call || g_state == ST_SPEAKING;
    bool feedSr = (g_state == ST_IDLE || playing || g_inCall);
    int delaySamples = constrain(g_refDelay * (RATE / 1000), 0, REF_DELAY_MAX - 1);

    if (playing && rfPos >= rf.n) {
      if (xQueueReceive(refQ, &rf, 0) != pdTRUE) {
        rf.n = 0;
      }
      rfPos = 0;
    } else if (!playing) {
      rf.n = 0;
      rfPos = 0;
    }

    for (int i = 0; i < n; i++) {
      float m1 = (float)(raw[2 * i] >> 12);     // Mic 1 (L)
      float m2 = (float)(raw[2 * i + 1] >> 12); // Mic 2 (R)

      // High-pass filter: DC + bhaari bass hatao (200 Hz cut)
      hp1 = HPF_A * (hp1 + m1 - px1);
      px1 = m1;
      hp2 = HPF_A * (hp2 + m2 - px2);
      px2 = m2;
      l1 += hp1 * hp1;
      l2 += hp2 * hp2;

      // Mic chuno
      float v;
      if (mode == 1)
        v = hp1;
      else if (mode == 2)
        v = hp2;
      else
        v = (hp1 + hp2) * 0.5f;

      int16_t ref0 = (playing && rfPos < rf.n) ? rf.s[rfPos++] : 0;
      refLine[refAt & (REF_DELAY_MAX - 1)] = ref0;
      dx.mic[i] = (int16_t)(32767.0f * tanhf((v * gain) / 32767.0f));
      dx.ref[i] = refLine[(refAt - delaySamples) & (REF_DELAY_MAX - 1)];
      refAt++;

      // ESP_SR ko interleaved [Mic, SpeakerRef] do (AEC barge-in ke liye)
      if (afeIn) {
        int16_t srS = 0;
        int16_t refS = 0;
        if (feedSr) {
          srS = (int16_t)(32767.0f * tanhf((v * gain) / 32767.0f));
          refS = ref0;
        }
        afeIn[afePos * g_afeChans + 0] = srS;
        afeIn[afePos * g_afeChans + 1] = refS;
        afePos++;
        if (afePos >= g_afeChunk) {
          g_afe->feed(g_afeData, afeIn);
          afePos = 0;
        }
      }

      // Awaaz ka level (envelope)
      env = 0.995f * env + 0.005f * fabsf(v);

      // Smooth noise gate: dheere khule, dheere band ho
      float target = (env > gate) ? 1.0f : 0.0f;
      gateGain += (target - gateGain) * (target > gateGain ? 0.01f : 0.0005f);

      float s = v * gain * gateGain;

      // Soft limiter: awaaz fategi nahi
      s = 32767.0f * tanhf(s / 32767.0f);
      fr.s[i] = (int16_t)s;
      sq += (double)s * s;
    }
    for (int i = n; i < FRAME_SAMPLES; i++)
      fr.s[i] = 0;
    fr.rms = sqrt(sq / n);

    g_statM1 = sqrt(l1 / n);
    g_statM2 = sqrt(l2 / n);
    g_statEnv = env;
    g_statGateOpen = (gateGain > 0.5f);

    if (call) {
      if (n == FRAME_SAMPLES)
        xQueueSend(dxQ, &dx, 0); // echo hata ke dxTask micQ mein dega
      continue;
    }
    xQueueSend(micQ, &fr, 0); // queue full ho to frame drop
  }
}

// ===================== Speaker task =====================
// Server ka audio spkBuf se padh ke speaker pe bajata hai
void spkTask(void *) {
  static int16_t mono[FRAME_SAMPLES];
  static int16_t stereo[FRAME_SAMPLES * 2];
  bool dxPlaying = false;

  for (;;) {
    if (g_flushReq) {
      xStreamBufferReset(spkBuf);
      if (refQ)
        xQueueReset(refQ);
      g_flushReq = false;
    }
    if (g_beepReq && !g_playActive) {
      g_beepReq = false;
      beep(1000);
    }
    if (g_chimeReq && !g_playActive) {
      playWakeChime();
      g_chimeReq = false;
    }
    if (g_state == ST_CALL && !g_playActive) {
      // Lagataar bajao (khaali ho to silence): tabhi mic aur ref ka taal bana rehta hai.
      // Muh nahi hilta - motor ki awaaz khule mic mein jaati.
      size_t have = xStreamBufferBytesAvailable(spkBuf);
      if (have > FRAME_BYTES * 20) // 400 ms peeche reh gaye: thoda chhodo
        xStreamBufferReceive(spkBuf, mono, FRAME_BYTES, 0);
      if (!dxPlaying)
        dxPlaying = have >= FRAME_BYTES * 4;
      size_t n = dxPlaying ? xStreamBufferReceive(spkBuf, mono, FRAME_BYTES, 0) : 0;
      dxPlaying = n > 0;
      memset((uint8_t *)mono + n, 0, FRAME_BYTES - n);
      static RefFrame cf;
      cf.n = FRAME_SAMPLES;
      float cv = g_volume / 100.0f;
      for (int i = 0; i < FRAME_SAMPLES; i++)
        cf.s[i] = stereo[2 * i] = stereo[2 * i + 1] = (int16_t)(mono[i] * cv);
      xQueueSend(refQ, &cf, 0);
      size_t wr = 0;
      i2s_channel_write(txCh, stereo, FRAME_BYTES * 2, &wr, pdMS_TO_TICKS(100));
      continue;
    }
    if (!g_playActive) {
      vTaskDelay(pdMS_TO_TICKS(10));
      continue;
    }

    // Jitter buffer: 80 ms jama hone tak ruko (ya speak_end aa jaaye)
    if (!g_playStarted) {
      if (xStreamBufferBytesAvailable(spkBuf) >= JITTER_BYTES || g_speakEndRx) {
        g_playStarted = true;
        Serial.println("[PLAY] start");
      } else {
        vTaskDelay(pdMS_TO_TICKS(5));
        continue;
      }
    }

    size_t n =
        xStreamBufferReceive(spkBuf, mono, FRAME_BYTES, pdMS_TO_TICKS(40));
    if (n < 2) {
      if (g_speakEndRx && xStreamBufferIsEmpty(spkBuf)) {
        g_playActive = false;
        g_playDone = true;
      }
      continue;
    }

    int ns = n / 2;
    float vol = g_volume / 100.0f;
    static RefFrame rf;
    rf.n = ns;
    uint32_t absSum = 0;
    for (int i = 0; i < ns; i++) {
      int16_t v = (int16_t)(mono[i] * vol);
      rf.s[i] = v;
      stereo[2 * i] = stereo[2 * i + 1] = v;
      absSum += (uint32_t)abs((int)mono[i]);
    }
    g_mouthLevel = (uint16_t)(absSum / max(ns, 1));
    if (refQ) {
      xQueueSend(refQ, &rf, 0);
    }
    size_t wr = 0;
    i2s_channel_write(txCh, stereo, ns * 4, &wr, pdMS_TO_TICKS(100));
  }
}

void stopPlayback() {
  g_playActive = false;
  g_playStarted = false;
  g_speakEndRx = false;
  g_flushReq = true;
}

// ===================== Opus =====================
#if USE_OPUS
OpusEncoder *g_enc = nullptr;
OpusDecoder *g_dec = nullptr;
#endif

// Server ne "opus" maana: encoder/decoder naya shuru. false = raw PCM hi chalega
bool opusStart() {
#if USE_OPUS
  if (!g_enc)
    g_enc = (OpusEncoder *)heap_caps_malloc(opus_encoder_get_size(1), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  if (!g_dec)
    g_dec = (OpusDecoder *)heap_caps_malloc(opus_decoder_get_size(1), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  if (!g_enc || !g_dec || opus_encoder_init(g_enc, RATE, 1, OPUS_APPLICATION_VOIP) != OPUS_OK ||
      opus_decoder_init(g_dec, RATE, 1) != OPUS_OK)
    return false;
  opus_encoder_ctl(g_enc, OPUS_SET_BITRATE(24000));
  opus_encoder_ctl(g_enc, OPUS_SET_COMPLEXITY(1)); // CPU kam; awaaz ke liye kaafi
  return true;
#else
  return false;
#endif
}

void sendAudio(const int16_t *pcm) {
#if USE_OPUS
  if (g_opus) {
    static uint8_t pkt[400];
    int n = opus_encode(g_enc, pcm, FRAME_SAMPLES, pkt, sizeof(pkt));
    if (n > 0)
      ws.sendBIN(pkt, n);
    return;
  }
#endif
  ws.sendBIN((const uint8_t *)pcm, FRAME_BYTES);
}

// ===================== Conversation =====================
// Do-tarfa call mein jab bhi robot khaali ho, yahan aa jao
void enterCall() {
  g_followupAt = 0;
  g_followUpPending = false;
  stopPlayback();
  uint32_t t0 = millis();
  while (g_flushReq && millis() - t0 < 60)
    delay(1);
  xQueueReset(micQ);
  setState(ST_CALL);
}

// Serial "e": robot apni awaaz bajata hai aur alag-alag delay pe dekhta hai ki
// echo kitna ghata. Sabse achha delay NVS mein. ~22 s, kamra shaant rakho.
void echoTest() {
  if (!g_dxOk || g_state != ST_IDLE || g_callLive) {
    Serial.println("[ECHO] Abhi nahi (robot khaali nahi ya echo canceller nahi bana)");
    return;
  }
  int best = g_refDelay;
  float bestDb = -99;
  g_dxTest = true;
  enterCall();
  size_t pos = 0;
  for (int d = 0; d <= 160; d += 16) {
    g_refDelay = d;
    bool counting = false;
    uint32_t t0 = millis();
    while (millis() - t0 < 2000) {
      while (xStreamBufferBytesAvailable(spkBuf) < FRAME_BYTES * 10) {
        size_t n = min((size_t)FRAME_SAMPLES, (size_t)(OFFLINE_CLIP_LEN - pos));
        xStreamBufferSend(spkBuf, OFFLINE_CLIP + pos, n * 2, 0);
        pos = (pos + n) % OFFLINE_CLIP_LEN;
      }
      if (!counting && millis() - t0 > 1000) { // pehla 1 s filter seekhta hai
        g_dxIn = g_dxOut = 0;
        counting = true;
      }
      delay(10);
    }
    float db = 10.0f * log10f((float)((g_dxIn + 1) / (g_dxOut + 1)));
    Serial.printf("[ECHO] delay %3d ms: echo %.1f dB kam\n", d, db);
    if (db > bestDb) {
      bestDb = db;
      best = d;
    }
  }
  g_refDelay = best;
  prefs.putInt("refdly", best);
  stopPlayback();
  setState(ST_IDLE);
  g_dxTest = false;
  Serial.printf("[ECHO] Save: %d ms, %.1f dB. %s\n", best, bestDb,
                bestDb >= 15 ? "Achha hai" : "Kam hai: volume ghatao ya server pe HARIKSON_DUPLEX=0");
}

// Call mein mic khula rehta hai, tab bhi wake word suno (end call / mute ke liye)
void callWakeWord() {
  if (g_inCall && g_srReady && g_state == ST_LISTENING && !g_cmdTurn) {
    g_srCleanReq = true;
    g_srActive = true;
  }
}

void startTurn(bool isFollowup = false) {
  if (g_micMuted && !(g_inCall && isFollowup)) { // call mein turn khulta hai, awaaz zero jaati hai
    Serial.println("[TURN] Mic muted - ignore (BOOT chhota press = mic on)");
    if (!isFollowup)
      playTone(330.0f, 120, 6000.0f);
    scheduleSrRearm(500);
    return;
  }
  if (!wsConnected) {
    Serial.println("[TURN] Server se connected nahi - offline clip");
    if (!isFollowup)
      playClip(OFFLINE_CLIP, OFFLINE_CLIP_LEN);
    scheduleSrRearm(500);
    return;
  }

  // Prabhu bol raha tha -> interrupt (barge-in)
  if (g_state == ST_SPEAKING || g_state == ST_WAIT_REPLY) {
    JsonDocument d;
    d["type"] = "interrupt";
    d["turn"] = g_turn;
    sendJson(d);
    stopPlayback();
    uint32_t tf = millis();
    while (g_flushReq && millis() - tf < 60)
      delay(1);
  }

  if (g_state == ST_CALL)
    stopPlayback(); // "Harikson" call ke beech: doosri taraf ki awaaz roko

  g_followUpPending = false;
  g_followupAt = 0;
  g_srActive = false;

  if (isFollowup) {
    // Greeting/reply ke turant baad purana speaker echo micQ se saaf karo
    Frame drop;
    while (xQueueReceive(micQ, &drop, 0) == pdTRUE) {
    }
  } else {
    // "Hello" sunte hi turant pleasant "uh-huh" wake chime bajao
    g_chimeReq = true;
    uint32_t t0 = millis();
    while (g_chimeReq && millis() - t0 < 400)
      delay(2);
    delay(40); // Let I2S DMA tail finish so chime echo doesn't trigger VAD
    Frame drop;
    while (xQueueReceive(micQ, &drop, 0) == pdTRUE) {
    }
  }

  g_turn++;
  JsonDocument d;
  d["type"] = "wake";
  d["turn"] = g_turn;
  d["mode"] = isFollowup ? "follow_up" : "wake_word";
  if (!isFollowup && g_ownName)
    d["own_name"] = true;
  g_ownName = false;
  sendJson(d);

  heardSpeech = false;
  speechFrames = 0;
  silenceMs = 0;
  listenMs = 0;
  g_noSpeechLimitMs = isFollowup ? FOLLOWUP_NO_SPEECH_MS : WAKE_NO_SPEECH_MS;
  g_cmdTurn = !isFollowup;
  setState(ST_LISTENING);
  callWakeWord();
}

void endListening(const char *why) {
  JsonDocument d;
  d["type"] = "speech_end";
  d["turn"] = g_turn;
  d["reason"] = why;
  sendJson(d);
  Serial.printf("[VAD] speech_end (%s)\n", why);
  waitStart = millis();
  setState(ST_WAIT_REPLY);
}

// Mic frames: LISTENING mein server ko bhejo + VAD
void processMic() {
  static Frame fr;
  while (xQueueReceive(micQ, &fr, 0) == pdTRUE) {
    if (g_state == ST_CALL) {
      sendAudio(fr.s);
      continue;
    }
    if (g_state != ST_LISTENING) {
      // Chup waqt noise floor seekho
      if (g_state == ST_IDLE && fr.rms < noiseFloor * VAD_FACTOR)
        noiseFloor = 0.98f * noiseFloor + 0.02f * fr.rms;
      continue;
    }

    if (g_micMuted) { // bolte-bolte mute kiya: kuch bahar nahi jaata
      memset(fr.s, 0, sizeof(fr.s));
      fr.rms = 0;
    }
    sendAudio(fr.s);
    if (g_inCall && !g_cmdTurn)
      continue; // call: chup hone par bhi mic khula, server turn sambhalta hai

    float minRms = max(VAD_MIN_RMS * (g_gain / 0.2f), 20.0f);
    float thr = max(noiseFloor * VAD_FACTOR, minRms);
    if (fr.rms > thr) {
      speechFrames++;
      if (speechFrames >=
          3) // Require 60 ms continuous speech (ignore 1-frame clicks/echo)
        heardSpeech = true;
      silenceMs = 0;
    } else {
      speechFrames = 0;
      silenceMs += 20;
    }
    listenMs += 20;

    if (heardSpeech && silenceMs >= SILENCE_MS)
      endListening("silence");
    else if (!heardSpeech && listenMs >= g_noSpeechLimitMs)
      endListening(g_noSpeechLimitMs <= WAKE_NO_SPEECH_MS ? "wake_only"
                                                          : "no_speech");
    else if (listenMs >= MAX_LISTEN_MS)
      endListening("max_length");
  }
}

// ===================== Server messages =====================
// App mein rakha naam ("kira"; "" = sirf Harikson). Naya shabd sirf restart par judta hai.
void setOwnName(JsonVariantConst v) {
  if (!v.is<const char *>())
    return;
  String w = v.as<const char *>();
  if (w.length() > 20 || w == prefs.getString("wakename", ""))
    return;
  for (char c : w)
    if (c != ' ' && !isalpha((unsigned char)c))
      return;
  prefs.putString("wakename", w);
  g_nameRestart = true;
  Serial.printf("[SR] Naya naam: \"%s\" - khali hone par restart\n", w.c_str());
}

void handleText(uint8_t *payload, size_t len) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, len)) {
    Serial.println("[RX] JSON galat - ignore");
    return;
  }
  const char *type = doc["type"] | "";
  int turn = doc["turn"] | -1;
  Serial.printf("[RX] %.*s\n", (int)len, (const char *)payload);

  if (!strcmp(type, "alarms")) {
    alarmsSet(doc["items"].as<JsonArrayConst>(), true);

  } else if (!strcmp(type, "call")) {
    const char *st = doc["state"] | "";
    g_inCall = !strcmp(st, "active");
    g_callLive = g_inCall || !strcmp(st, "ringing");
    g_duplex = g_inCall && g_dxOk && (doc["duplex"] | false);
    if (g_state == ST_CALL && !g_duplex) {
      stopPlayback();
      setState(ST_IDLE);
    } else if (g_duplex && g_state == ST_LISTENING && !g_cmdTurn) {
      setState(ST_IDLE); // loop() yahan se ST_CALL mein le jaata hai
    }
    heardSpeech = false; // call khatam: khula mic normal chup-timer pe wapas
    silenceMs = listenMs = 0;
    callWakeWord();

  } else if (!strcmp(type, "ota")) {
    g_otaVersion = (const char *)(doc["version"] | "");
    g_otaPath = (const char *)(doc["path"] | "");
    g_otaSha = (const char *)(doc["sha256"] | "");
    g_otaSize = doc["size"] | 0;
    g_otaPending = g_otaVersion.length() && g_otaPath.startsWith("/v1/") &&
                   g_otaSha.length() == 64 && g_otaSize > 0;
    Serial.printf("[OTA] Naya firmware %s (%u bytes) - idle hone par\n",
                  g_otaVersion.c_str(), (unsigned)g_otaSize);

  } else if (!strcmp(type, "pair_required")) {
    // Token sahi hai, bas owner nahi hai. Server code bolta bhi hai.
    g_welcomed = true;
    g_authFails = 0;
    otaConfirm();
    Serial.printf("[PAIR] App mein ye code daalo: %s (ID %s)\n",
                  (const char *)(doc["pair_code"] | ""), deviceId);

  } else if (!strcmp(type, "welcome")) {
    g_welcomed = true;
    g_authFails = 0;
    otaConfirm();
    g_owner = (const char *)(doc["owner"] | "");
    g_opus = !strcmp(doc["audio"] | "", "opus") && opusStart();
    Serial.printf("[AUDIO] %s\n", g_opus ? "Opus" : "raw PCM");
    if (!g_volUnsent) // offline mein button dabaya tha to wahi sahi, server ko bhej denge
      g_volume = constrain((int)(doc["volume"] | g_volume), 0, 100);
    if (!doc["muted"].isNull() && (bool)doc["muted"] != g_micMuted)
      setMicMuted((bool)doc["muted"], false); // app wala haal maano
    setOwnName(doc["wake"]);
    Serial.printf("[LOGIN] OK. Owner=%s volume=%d%%\n", g_owner.c_str(),
                  g_volume);

  } else if (!strcmp(type, "thinking")) {
    if (turn == g_turn && g_state == ST_WAIT_REPLY) {
      waitStart = millis();
    }

  } else if (!strcmp(type, "listen_stop") || !strcmp(type, "turn_end")) {
    if (turn == g_turn) {
      if (g_state == ST_LISTENING) {
        waitStart = millis();
        setState(ST_WAIT_REPLY);
      } else if (g_state == ST_WAIT_REPLY) {
        if (doc["follow_up"] | false) {
          g_followupAt = millis() + 150;
        }
        setState(ST_IDLE);
      }
    }

  } else if (!strcmp(type, "speak_start")) {
    if (turn != g_turn) {
      if (g_state != ST_IDLE && g_state != ST_CALL)
        return;     // baat-cheet chal rahi hai - purana/alag turn ignore
      g_turn = turn; // server ki taraf se (alarm/routine/dashboard speak)
    }
    if (g_playActive || !xStreamBufferIsEmpty(spkBuf) || g_flushReq) {
      stopPlayback();
      uint32_t t0 = millis();
      while (g_flushReq && millis() - t0 < 80)
        delay(1);
    } else {
      g_playStarted = false;
      g_speakEndRx = false;
    }
    g_followUpPending = false;
    g_playTurn = turn;
    g_playActive = true;
    setState(ST_SPEAKING);

  } else if (!strcmp(type, "speak_end")) {
    if (turn == g_playTurn) {
      g_speakEndRx = true;
      g_followUpPending = doc["follow_up"] | false;
    }

  } else if (!strcmp(type, "gesture")) {
    const char *gname = (const char *)(doc["name"] | "");
    Serial.printf("[GESTURE] %s arm=%s\n", gname,
                  (const char *)(doc["arm"] | ""));
    if (!strcmp(gname, "wave"))
      g_gestureReq = 1;
    else if (!strcmp(gname, "raise"))
      g_gestureReq = 2;
    else if (!strcmp(gname, "rest"))
      g_gestureReq = 3;

  } else if (!strcmp(type, "eyes")) {
    Serial.printf("[EYES] %s x%d\n", (const char *)(doc["action"] | ""),
                  (int)(doc["times"] | 1));

  } else if (!strcmp(type, "config")) {
    if (!doc["volume"].isNull()) {
      g_volume = constrain((int)doc["volume"], 0, 100);
      g_volUnsent = false;
    }
    if (!doc["muted"].isNull())
      setMicMuted((bool)doc["muted"], false);
    setOwnName(doc["wake"]);
    Serial.printf("[CONFIG] volume=%d%%\n", g_volume);
  }
  // Baaki unknown type: chup-chaap ignore (document ka rule)
}

void handleBinary(uint8_t *payload, size_t len) {
  // Sirf current turn ka reply audio lo (ya do-tarfa call ki awaaz)
  if (g_state != ST_CALL && (g_state != ST_SPEAKING || g_playTurn != g_turn))
    return;
#if USE_OPUS
  if (g_opus) {
    static int16_t pcm[FRAME_SAMPLES];
    int n = opus_decode(g_dec, payload, len, pcm, FRAME_SAMPLES, 0);
    if (n <= 0)
      return;
    payload = (uint8_t *)pcm;
    len = n * 2;
  }
#endif
  size_t sent = xStreamBufferSend(spkBuf, payload, len, 0);
  if (sent < len)
    Serial.println("[PLAY] buffer full - audio drop");
}

// ===================== Credentials (NVS) + /v1/register =====================
void loadCreds() {
  prefs.begin("harikson", false);
  g_factorySecret = prefs.getString("fsecret", "");
  g_token = prefs.getString("token", "");
  g_resetPending = prefs.getBool("reset", false);
  g_micMuted = prefs.getBool("micmute", false);
  g_wssid = prefs.getString("wssid", "");
  g_wpass = prefs.getString("wpass", "");
  if (!g_wssid.length() && strcmp(WIFI_SSID, "YOUR_WIFI_NAME")) {
    g_wssid = WIFI_SSID; // dev fallback
    g_wpass = WIFI_PASS;
  }
  if (!g_factorySecret.length())
    g_token = DEVICE_TOKEN; // dev robot (factory secret nahi)
  Serial.printf("[REG] factory secret: %s, token: %s\n",
                g_factorySecret.length() ? "set" : "none (dev test-token)",
                g_token.length() ? "ready" : "register karna hai");
}

void forgetToken() {
  prefs.remove("token");
  g_token = "";
  g_regRetryAt = 0;
  g_regBackoffMs = 5000;
}

// POST /v1/register {device_id, factory_secret} -> {device_token}
bool registerDevice() {
#if USE_TLS
  WiFiClientSecure net;
  net.setCACert(ROOT_CA);
#else
  WiFiClient net;
#endif
  if (!net.connect(SERVER_HOST, SERVER_PORT)) {
    Serial.println("[REG] Server se connect nahi hua");
    return false;
  }
  JsonDocument req;
  req["device_id"] = deviceId;
  req["factory_secret"] = g_factorySecret;
  if (g_resetPending)
    req["reset"] = true; // server owner + alarms/routines hata dega
  String body;
  serializeJson(req, body);
  net.printf("POST /v1/register HTTP/1.1\r\n"
             "Host: %s:%u\r\n"
             "Content-Type: application/json\r\n"
             "Content-Length: %u\r\n"
             "Connection: close\r\n\r\n",
             SERVER_HOST, (unsigned)SERVER_PORT, (unsigned)body.length());
  net.print(body);
  net.setTimeout(5000);

  String status = net.readStringUntil('\n');
  bool okStatus = status.indexOf(" 200") > 0;
  if (!okStatus || !net.find("\r\n\r\n")) {
    status.trim();
    Serial.printf("[REG] Fail: %s%s\n", status.c_str(),
                  status.indexOf(" 401") > 0 ? " (factory secret galat?)" : "");
    net.stop();
    return false;
  }
  JsonDocument res;
  DeserializationError err = deserializeJson(res, net);
  net.stop();
  const char *tok = res["device_token"] | "";
  if (err || !*tok) {
    Serial.println("[REG] Jawab samajh nahi aaya");
    return false;
  }
  g_token = tok;
  prefs.putString("token", g_token);
  if (g_resetPending) {
    g_resetPending = false;
    prefs.remove("reset");
    Serial.println("[RESET] Server pe purana owner hata - naya pairing code milega");
  }
  Serial.println("[REG] OK - token NVS mein save");
  return true;
}

// Factory reset: token hatao, volume default, server ko reset batao.
// Factory secret NAHI hatta (warna robot dobara register nahi kar payega).
// Wi-Fi abhi code mein fixed hai, isliye wo reset nahi hota.
void portalStart(uint32_t forMs);

void factoryReset() {
  Serial.println("[RESET] Factory reset");
  if (g_state != ST_IDLE) {
    stopPlayback();
    setState(ST_IDLE);
  }
  g_volume = 70;
  g_volUnsent = false;
  g_owner = "";
  g_alarmCount = 0; // naye owner ke liye saaf
  g_ringUntil = 0;
  prefs.remove("alarms");
  prefs.remove("wakename");
  g_micMuted = digitalRead(MIC_SW) == LOW;
  prefs.remove("micmute");
  if (!g_factorySecret.length()) {
    Serial.println("[RESET] Factory secret nahi (dev robot) - sirf local reset");
    g_beepReq = true;
    return;
  }
  prefs.putBool("reset", true); // power cut ho jaaye tab bhi yaad rahe
  g_resetPending = true;
  forgetToken();
  if (wsConnected) {
    ws.dropLink();
  }
  g_beepReq = true; // 1 s beep = reset ho gaya
  // Naya owner apna Wi-Fi bharega (reset flag NVS mein hai, Wi-Fi milte hi
  // server ko batayenge)
  prefs.remove("wssid");
  prefs.remove("wpass");
  g_wssid = "";
  portalStart(0);
}

// ===================== OTA =====================
// Rollback: core ko bolo naya firmware khud confirm karenge (server welcome ke
// baad). 5 min mein server nahi mila to purane firmware pe wapas.
extern "C" bool verifyRollbackLater() { return true; }
#define OTA_CONFIRM_MS (5UL * 60 * 1000)

void otaCheckBoot() {
  esp_ota_img_states_t st;
  const esp_partition_t *run = esp_ota_get_running_partition();
  g_pendingVerify = esp_ota_get_state_partition(run, &st) == ESP_OK &&
                    st == ESP_OTA_IMG_PENDING_VERIFY;
  Serial.printf("[OTA] Running %s, fw %s%s\n", run->label, FW_VERSION,
                g_pendingVerify ? " (naya - server confirm ka wait)" : "");
}

void otaConfirm() {
  if (!g_pendingVerify)
    return;
  esp_ota_mark_app_valid_cancel_rollback();
  g_pendingVerify = false;
  Serial.println("[OTA] Naya firmware confirm - rollback cancel");
}

void otaWatchdog() {
  if (g_pendingVerify && millis() > OTA_CONFIRM_MS) {
    Serial.println("[OTA] Server nahi mila - purane firmware pe rollback");
    esp_ota_mark_app_invalid_rollback_and_reboot();
  }
}

// GET <path> with robot token, stream into the other app slot, check SHA-256
bool doOta() {
#if USE_TLS
  WiFiClientSecure net;
  net.setCACert(ROOT_CA);
#else
  WiFiClient net;
#endif
  if (!net.connect(SERVER_HOST, SERVER_PORT)) {
    Serial.println("[OTA] Server se connect nahi hua");
    return false;
  }
  net.printf("GET %s HTTP/1.1\r\nHost: %s:%u\r\nX-Device-Id: %s\r\n"
             "Authorization: Bearer %s\r\nConnection: close\r\n\r\n",
             g_otaPath.c_str(), SERVER_HOST, (unsigned)SERVER_PORT, deviceId,
             g_token.c_str());
  net.setTimeout(10000);
  String status = net.readStringUntil('\n');
  if (status.indexOf(" 200") < 0 || !net.find("\r\n\r\n")) {
    status.trim();
    Serial.printf("[OTA] Download fail: %s\n", status.c_str());
    return false;
  }
  if (!Update.begin(g_otaSize)) {
    Serial.printf("[OTA] Update.begin fail: %s\n", Update.errorString());
    return false;
  }
  mbedtls_sha256_context sha;
  mbedtls_sha256_init(&sha);
  mbedtls_sha256_starts(&sha, 0);
  static uint8_t buf[4096];
  size_t got = 0;
  uint32_t lastData = millis(), lastPrint = 0;
  while (got < g_otaSize && millis() - lastData < 15000) {
    int n = net.read(buf, min(sizeof(buf), g_otaSize - got));
    if (n <= 0) {
      if (!net.connected() && !net.available())
        break;
      delay(5);
      continue;
    }
    lastData = millis();
    if (Update.write(buf, n) != (size_t)n)
      break;
    mbedtls_sha256_update(&sha, buf, n);
    got += n;
    if (millis() - lastPrint > 2000) {
      lastPrint = millis();
      Serial.printf("[OTA] %u%%\n", (unsigned)(got * 100 / g_otaSize));
    }
  }
  net.stop();
  uint8_t digest[32];
  mbedtls_sha256_finish(&sha, digest);
  mbedtls_sha256_free(&sha);
  char hex[65];
  for (int i = 0; i < 32; i++)
    sprintf(hex + i * 2, "%02x", digest[i]);
  if (got != g_otaSize || !g_otaSha.equalsIgnoreCase(hex)) {
    Serial.printf("[OTA] Galat download (%u/%u bytes, sha %s) - cancel\n",
                  (unsigned)got, (unsigned)g_otaSize,
                  got == g_otaSize ? "mismatch" : "-");
    Update.abort();
    return false;
  }
  if (!Update.end()) {
    Serial.printf("[OTA] Update.end fail: %s\n", Update.errorString());
    return false;
  }
  Serial.printf("[OTA] %s install - restart\n", g_otaVersion.c_str());
  return true;
}

void otaLoop() {
  otaWatchdog();
  if (g_nameRestart && g_state == ST_IDLE && !g_callLive && !g_otaPending) {
    delay(200);
    ESP.restart();
  }
  if (!g_otaPending || g_state != ST_IDLE || g_callLive || !g_token.length())
    return;
  g_otaPending = false;
  ws.dropLink(); // download ke dauran mic/speaker ka kaam nahi
  if (doOta()) {
    delay(200);
    ESP.restart();
  }
  // fail: WebSocket khud reconnect karega, server agli baar phir offer karega
}

// ===================== Alarms (offline) =====================
void alarmsSave() {
  JsonDocument d;
  JsonArray a = d.to<JsonArray>();
  for (int i = 0; i < g_alarmCount; i++) {
    JsonObject o = a.add<JsonObject>();
    o["id"] = g_alarms[i].id;
    o["label"] = g_alarms[i].label;
    o["at"] = g_alarms[i].at;
    o["daily"] = g_alarms[i].daily;
  }
  String out;
  serializeJson(d, out);
  prefs.putString("alarms", out);
}

void alarmsSet(JsonArrayConst items, bool save) {
  g_alarmCount = 0;
  for (JsonObjectConst o : items) {
    if (g_alarmCount >= MAX_ALARMS)
      break;
    Alarm &a = g_alarms[g_alarmCount];
    strlcpy(a.id, o["id"] | "", sizeof(a.id));
    strlcpy(a.label, o["label"] | "", sizeof(a.label));
    a.at = o["at"] | (uint32_t)0;
    a.daily = o["daily"] | false;
    if (a.at)
      g_alarmCount++;
  }
  if (save)
    alarmsSave();
  Serial.printf("[ALARM] %d alarm(s) saved\n", g_alarmCount);
}

void alarmsLoad() {
  JsonDocument d;
  if (!deserializeJson(d, prefs.getString("alarms", "[]")))
    alarmsSet(d.as<JsonArrayConst>(), false);
}

void alarmLoop() {
  static uint32_t lastCheck = 0;
  // Ringing: har 2 s beep, 60 s tak (BOOT chhota press = band)
  if (g_ringUntil) {
    static uint32_t lastBeep = 0;
    if ((int32_t)(millis() - g_ringUntil) >= 0) {
      g_ringUntil = 0;
    } else if (millis() - lastBeep >= 2000 && g_state == ST_IDLE) {
      lastBeep = millis();
      g_beepReq = true;
    }
  }
  if (millis() - lastCheck < 1000)
    return;
  lastCheck = millis();
  time_t now = time(nullptr);
  if (now < 1700000000)
    return; // SNTP time abhi nahi mila (power ke baad bina Wi-Fi)
  bool online = wsConnected && g_welcomed;
  bool changed = false;
  for (int i = 0; i < g_alarmCount;) {
    Alarm &a = g_alarms[i];
    if ((uint32_t)now < a.at) {
      i++;
      continue;
    }
    if (!online && (uint32_t)now - a.at < 600) { // 10 min se purana = skip
      Serial.printf("[ALARM] %s - offline, khud ring\n", a.label);
      g_ringUntil = millis() + 60000;
    }
    changed = true;
    if (a.daily) {
      while (a.at <= (uint32_t)now)
        a.at += 86400;
      i++;
    } else {
      g_alarms[i] = g_alarms[--g_alarmCount];
    }
  }
  if (changed)
    alarmsSave();
}

void checkButton(int pin, uint32_t resetMs, uint32_t &pressedAt, bool &fired) {
  if (digitalRead(pin) == LOW) {
    if (!pressedAt)
      pressedAt = millis() | 1;
    else if (!fired && millis() - pressedAt >= resetMs) {
      fired = true;
      factoryReset();
    }
  } else {
    if (pressedAt && !fired && g_ringUntil) {
      g_ringUntil = 0; // chhota press = alarm band
      Serial.println("[ALARM] Band");
    } else if (pressedAt && !fired && millis() - pressedAt >= WIFI_HOLD_MS) {
      portalStart(10UL * 60 * 1000); // 3 s hold = Wi-Fi badlo (10 min)
    } else if (pressedAt && !fired && g_callLive && millis() - pressedAt >= 50) {
      JsonDocument d; // ghanti = uthao, baat = kaato
      d["type"] = "call_button";
      sendJson(d);
    } else if (pressedAt && !fired && millis() - pressedAt >= 50) {
      if (pin == CHEST_BTN)
        startTurn(false); // wake word jaisa: suno (bol raha ho to ruk jao)
      else
        setMicMuted(!g_micMuted, true); // chhota press = mic band/chalu
    }
    pressedAt = 0;
    fired = false;
  }
}

// Volume + / -: turant asar, button chhodne pe server ko batao (app ka slider saath rahe)
void checkVolume() {
  static int held = 0; // +1, -1, 0
  static uint32_t since = 0, nextStep = 0;
  int up = digitalRead(VOL_UP_BTN) == LOW, down = digitalRead(VOL_DOWN_BTN) == LOW;
  int now = up - down; // dono saath = kuch nahi
  if (now != held) {
    held = now;
    since = millis();
    nextStep = 50; // 50 ms tika rahe tabhi asli press
  } else if (held && millis() - since >= nextStep) {
    nextStep = nextStep == 50 ? 600 : nextStep + 250;
    g_volShowUntil = millis() + 1500;
    int v = constrain(g_volume + held * VOL_STEP, 0, 100);
    if (v != g_volume) {
      g_volume = v;
      g_volUnsent = true;
      Serial.printf("[VOL] %d%%\n", v);
    }
    if (g_state == ST_IDLE) // bolte waqt tone nahi, farak waise hi sunai deta hai
      playTone(660.0f, 60, 9000.0f * g_volume / 100.0f);
  } else if (!held && g_volUnsent && wsConnected && g_welcomed) {
    g_volUnsent = false;
    JsonDocument d;
    d["type"] = "volume";
    d["volume"] = g_volume;
    sendJson(d);
  }
}

void checkButtons() {
  checkVolume();
  static uint32_t bootAt = 0, chestAt = 0, swAt = 0;
  static bool bootFired = false, chestFired = false, swOff = false;
  checkButton(RESET_BTN, RESET_HOLD_MS, bootAt, bootFired);
  checkButton(CHEST_BTN, CHEST_RESET_MS, chestAt, chestFired);
  if ((digitalRead(MIC_SW) == LOW) == swOff) {
    swAt = millis();
  } else if (millis() - swAt >= 50) {
    swOff = !swOff;
    setMicMuted(swOff, true);
  }
}

void sendHello() {
  JsonDocument d;
  d["type"] = "hello";
  d["device_id"] = deviceId;
  d["token"] = g_token;
  d["fw"] = FW_VERSION;
  d["wake"] = prefs.getString("wakename", "");
  d["lang"] = DEVICE_LANG;
  d["audio"] = USE_OPUS && opusStart() ? "opus" : "pcm16"; // faisla server ke "welcome" mein
  d["duplex"] = g_dxOk; // call mein dono saath bol sakte hain
  sendJson(d);
}

void sendStatus() {
  JsonDocument d;
  d["type"] = "status";
  d["rssi"] = WiFi.RSSI();
  d["heap"] = ESP.getFreeHeap();
  d["uptime"] = millis() / 1000;
  sendJson(d);
  lastStatus = millis();
}

void onWsConnected() {
  Serial.println("[WS] Connected");
  wsConnected = true;
  g_welcomed = false;
  backoffMs = 1000;
  sendHello();
  sendStatus();
}

void onWsDisconnected() {
  if (wsConnected) {
    Serial.println("[WS] Disconnected");
    // Hello ke baad bina welcome ke band = token nahi maana. 2 baar ho to
    // naya token lo (server DB reset / dusri jagah re-register).
    if (!g_welcomed && g_factorySecret.length() && ++g_authFails >= 2) {
      Serial.println("[REG] Token reject hua - dobara register karenge");
      g_authFails = 0;
      forgetToken();
    }
  }
  wsConnected = false;
  g_opus = false;
  g_callLive = g_inCall = g_duplex = false; // wapas judne par server call ka haal phir batata hai
  if (g_state != ST_IDLE) {
    stopPlayback();
    setState(ST_IDLE);
  }
  uint32_t next = backoffMs + random(0, 500);
  ws.nextRetryAt = millis() + next;
  Serial.printf("[WS] Retry in %u ms\n", (unsigned)next);
  backoffMs = min(backoffMs * 2, (uint32_t)60000);
}

void TinyWS::scheduleNextRetry() { onWsDisconnected(); }

// ===================== Serial commands (working v3 controls)
// =====================
void handleSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    switch (c) {
    case 'b':
      g_beepReq = true;
      break;
    case '+':
      g_gain *= 1.5f;
      Serial.printf("[GAIN] %.3f\n", g_gain);
      break;
    case '-':
      g_gain /= 1.5f;
      Serial.printf("[GAIN] %.3f\n", g_gain);
      break;
    case 'G':
      g_gate = (g_gate <= 0.0f) ? 1500.0f : g_gate * 1.3f;
      Serial.printf("[GATE] %.0f\n", g_gate);
      break;
    case 'g':
      g_gate /= 1.3f;
      Serial.printf("[GATE] %.0f\n", g_gate);
      break;
    case '0':
      g_gate = 0.0f;
      Serial.println("[GATE] OFF (0)");
      break;
    case '1':
      g_micMode = 1;
      Serial.println("[MIC] sirf Mic 1");
      break;
    case '2':
      g_micMode = 2;
      Serial.println("[MIC] sirf Mic 2");
      break;
    case '3':
      g_micMode = 3;
      Serial.println("[MIC] dono mic");
      break;
    case 'm':
      g_micMonitor = !g_micMonitor;
      Serial.printf("[MIC] meter %s\n", g_micMonitor ? "ON" : "OFF");
      break;
    case 't':
      g_gestureReq = 4;
      Serial.printf(
          "[MOTOR] Testing Mouth(GPIO %d,%d) + Hand(GPIO %d,%d) EEP=%d\n",
          MOT_M1_A, MOT_M1_B, MOT_M2_A, MOT_M2_B, MOT_EEP);
      break;
    case 'e':
      echoTest();
      break;
    case 'W': { // W<spelling> = apna wake word ucchaaran, sirf W = hatao
      String w = Serial.readStringUntil('\n');
      w.trim();
      w.toLowerCase();
      prefs.putString("wakeword", w);
      Serial.printf("[SR] Extra wake word: \"%s\" - restart\n", w.c_str());
      delay(200);
      ESP.restart();
      break;
    }
    case 'F': { // F<factory secret> + Enter (factory pe ek baar)
      String s = Serial.readStringUntil('\n');
      s.trim();
      if (s.length() < 20) {
        Serial.println("[REG] Usage: F<factory secret>  (factory.py se)");
        break;
      }
      prefs.putString("fsecret", s);
      g_factorySecret = s;
      forgetToken();
      Serial.println("[REG] Factory secret save - ab register hoga");
      if (wsConnected) {
        ws.dropLink();
      }
      break;
    }
    case 'h':
      printHelp();
      break;
    }
  }
}

// ===================== Wi-Fi =====================
void connectWiFi() {
  if (!g_wssid.length()) {
    portalStart(0);
    return;
  }
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(g_wssid.c_str(), g_wpass.c_str());
  Serial.printf("[WIFI] Connecting to %s", g_wssid.c_str());
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 20000) {
    delay(300);
    Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("[WIFI] OK, IP=%s RSSI=%d\n",
                  WiFi.localIP().toString().c_str(), WiFi.RSSI());
  } else {
    // Galat password ya router badla: setup page 10 min, phir restart + retry
    // (router sirf band tha to agli baar khud jud jaayega)
    Serial.println("[WIFI] Fail - setup page khol rahe hain");
    portalStart(10UL * 60 * 1000);
    return;
  }
  WiFi.setAutoReconnect(true);
}

String htmlEsc(const String &in) {
  String o;
  for (char c : in) {
    if (c == '<') o += "&lt;";
    else if (c == '>') o += "&gt;";
    else if (c == '&') o += "&amp;";
    else if (c == '"') o += "&quot;";
    else o += c;
  }
  return o;
}

void portalPage() {
  g_web.send(200, "text/html",
             "<!doctype html><meta name=viewport content='width=device-width'>"
             "<title>Harikson Wi-Fi</title><body style='font-family:sans-serif;"
             "max-width:360px;margin:24px auto;padding:0 12px'>"
             "<h2>Harikson Wi-Fi setup</h2><p>Robot " + String(deviceId) +
             "</p><form method=post action=/save>"
             "<p>Wi-Fi name<br><input name=s list=n maxlength=32 required "
             "style='width:100%'><datalist id=n>" + g_ssidOptions +
             "</datalist></p><p>Password<br><input name=p type=password "
             "maxlength=64 style='width:100%'></p>"
             "<button style='width:100%;padding:10px'>Save</button></form>");
}

void portalSave() {
  String ss = g_web.arg("s"), pw = g_web.arg("p");
  if (!ss.length() || ss.length() > 32 || pw.length() > 64 ||
      (pw.length() && pw.length() < 8)) {
    g_web.send(400, "text/plain", "Wi-Fi name 1-32, password 8-64 (or empty)");
    return;
  }
  prefs.putString("wssid", ss);
  prefs.putString("wpass", pw);
  g_web.send(200, "text/html",
             "<meta name=viewport content='width=device-width'><body "
             "style='font-family:sans-serif;margin:24px'><h3>Saved.</h3>"
             "<p>The robot restarts and joins " + htmlEsc(ss) +
             ". Then open harikson.neuravolt.in to pair it.</p>");
  Serial.printf("[WIFI] Saved %s - restart\n", ss.c_str());
  delay(1500);
  ESP.restart();
}

// forMs 0 = jab tak Wi-Fi save na ho. Phone se "Harikson-XXXX" join karo,
// page khud khulta hai (ya 192.168.4.1).
void portalStart(uint32_t forMs) {
  if (g_portal)
    return;
  g_portal = true;
  g_portalUntil = forMs ? (millis() + forMs) | 1 : 0;
  if (wsConnected)
    ws.dropLink();
  WiFi.setAutoReconnect(false);
  WiFi.disconnect();
  WiFi.mode(WIFI_AP_STA); // STA sirf scan ke liye, connect nahi karta
  int n = WiFi.scanNetworks();
  g_ssidOptions = "";
  for (int i = 0; i < n && i < 20; i++)
    g_ssidOptions += "<option value=\"" + htmlEsc(WiFi.SSID(i)) + "\">";
  WiFi.scanDelete();
  char ap[20];
  snprintf(ap, sizeof(ap), "Harikson-%s", deviceId + strlen(deviceId) - 4);
  WiFi.softAP(ap); // khula AP, sirf setup ke waqt
  g_dns.start(53, "*", WiFi.softAPIP());
  g_web.on("/save", HTTP_POST, portalSave);
  g_web.onNotFound(portalPage); // har URL = setup page (captive portal)
  g_web.begin();
  g_beepReq = true;
  Serial.printf("[WIFI] Setup mode: phone se \"%s\" join karo -> %s\n", ap,
                WiFi.softAPIP().toString().c_str());
}

// true = setup mode chal raha hai, baaki loop mat chalao
bool portalLoop() {
  if (!g_portal)
    return false;
  g_dns.processNextRequest();
  g_web.handleClient();
  if (g_portalUntil && (int32_t)(millis() - g_portalUntil) >= 0) {
    Serial.println("[WIFI] Setup time khatam - purane Wi-Fi pe restart");
    ESP.restart();
  }
  return true;
}

// ===================== Setup / Loop =====================
#if USE_OPUS
SET_LOOP_TASK_STACK_SIZE(32 * 1024); // Opus encoder stack pe kaam karta hai
#endif

void setup() {
  Serial.begin(115200);
  delay(1500);
  Serial.println("\n=== PRABHU ROBOT - WS CLIENT " FW_VERSION " ===");

  WiFi.mode(WIFI_STA);
  uint8_t mac[6] = {0};
  esp_efuse_mac_get_default(mac);
  snprintf(deviceId, sizeof(deviceId), "PR-%02X%02X%02X%02X", mac[2], mac[3],
           mac[4], mac[5]);
  Serial.printf("[ID] %s\n", deviceId);
  loadCreds();
  otaCheckBoot();
  alarmsLoad();
  pinMode(RESET_BTN, INPUT_PULLUP);
  pinMode(CHEST_BTN, INPUT_PULLUP);
  pinMode(MIC_SW, INPUT_PULLUP);
  pinMode(VOL_UP_BTN, INPUT_PULLUP);
  pinMode(VOL_DOWN_BTN, INPUT_PULLUP);
  xTaskCreatePinnedToCore(lightTask, "light", 4096, nullptr, 2, nullptr, 0);

  g_refDelay = prefs.getInt("refdly", 0);
  micQ = xQueueCreate(25, sizeof(Frame)); // 500 ms
  refQ = xQueueCreate(8, sizeof(RefFrame));
  spkStorage = (uint8_t *)heap_caps_malloc(SPK_BUF_BYTES + 1,
                                           MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  if (!spkStorage)
    spkStorage = (uint8_t *)malloc(SPK_BUF_BYTES + 1);
  if (spkStorage)
    spkBuf =
        xStreamBufferCreateStatic(SPK_BUF_BYTES, 1, spkStorage, &spkBufStruct);

  if (!micQ || !refQ || !spkBuf || !initAudio()) {
    Serial.println("[ERR] Audio init fail");
    while (1)
      delay(1000);
  }
  Serial.println("[TEST] 1 sec beep...");
  beep(1000);
  printHelp();

  g_srReady = initSr();
  if (g_srReady) {
    g_srActive = true;
    xTaskCreatePinnedToCore(srDetectTask, "sr_det", 8192, nullptr, 4, nullptr,
                            0);
  }
  g_dxOk = initDuplex();
  Serial.printf("[CALL] Do-tarfa: %s (echo delay %d ms)\n", g_dxOk ? "ready" : "nahi, ek waqt ek taraf", g_refDelay);
  if (g_dxOk)
    xTaskCreatePinnedToCore(dxTask, "duplex", 6144, nullptr, 3, nullptr, 0);
  xTaskCreatePinnedToCore(micTask, "mic", 4096, nullptr, 5, nullptr, 1);
  xTaskCreatePinnedToCore(spkTask, "spk", 4096, nullptr, 5, nullptr, 1);
  xTaskCreatePinnedToCore(motorTask, "motor", 2048, nullptr, 2, nullptr, 0);

  connectWiFi();
  configTime(19800, 0, "pool.ntp.org", "time.google.com"); // IST, SNTP

  ws.begin(SERVER_HOST, SERVER_PORT, SERVER_PATH);

  Serial.println("[OK] Bina button ke \"Harikson\" ya \"Hello Harikson\" bolo");
}

void loop() {
  checkButtons();
  alarmLoop();
  if (portalLoop()) {
    handleSerial();
    return;
  }
  otaLoop();
  // Factory secret hai par token nahi: pehle /v1/register (retry 5s..5min)
  if (!g_token.length() && g_factorySecret.length() &&
      WiFi.status() == WL_CONNECTED &&
      (int32_t)(millis() - g_regRetryAt) >= 0) {
    if (registerDevice()) {
      g_regBackoffMs = 5000;
    } else {
      g_regRetryAt = millis() + g_regBackoffMs;
      g_regBackoffMs = min(g_regBackoffMs * 2, (uint32_t)300000);
    }
  }
  // Token ke bina server se connect nahi karte
  if ((WiFi.status() == WL_CONNECTED || wsConnected) && g_token.length()) {
    ws.loop();
  }
  handleSerial();

  if (g_wakeReq) {
    g_wakeReq = false;
    Serial.println("[SR] Wake word -> wake!");
    startTurn(false);
  }
  if (g_duplex && g_state == ST_IDLE && !g_playActive)
    enterCall();
  if (g_followupAt && g_state == ST_IDLE &&
      (int32_t)(millis() - g_followupAt) >= 0) {
    g_followupAt = 0;
    Serial.println("[TURN] Follow-up listening...");
    startTurn(true);
  }
  if (g_srReady && g_srRearmAt && !g_followupAt && g_state == ST_IDLE &&
      (int32_t)(millis() - g_srRearmAt) >= 0) {
    g_srRearmAt = 0;
    g_srCleanReq = true;
    g_srActive = true;
    Serial.println("[SR] \"Harikson\" ke liye ready");
  }

  processMic();

  if (g_micMonitor) {
    static uint32_t lastMon = 0;
    if (millis() - lastMon > 500) {
      lastMon = millis();
      Serial.printf(
          "M1:%5.0f  M2:%5.0f  level:%5.0f  gate:%s  gain:%.3f  mic:%d\n",
          g_statM1, g_statM2, g_statEnv, g_statGateOpen ? "OPEN" : "shut",
          g_gain, g_micMode);
    }
  }

  if (g_playDone) {
    g_playDone = false;
    Serial.println("[PLAY] done");
    if (g_state == ST_SPEAKING) {
      if (g_followUpPending) {
        g_followUpPending = false;
        g_followupAt = millis() + (g_inCall ? 250 : 450);
      }
      setState(ST_IDLE);
    }
  }

  // Call mein mic band reh gaya (koi message kho gaya) to 3 s baad khud kholo
  static uint32_t callIdleAt = 0;
  if (!g_inCall || g_state != ST_IDLE || g_followupAt)
    callIdleAt = millis();
  else if (millis() - callIdleAt > 3000)
    startTurn(true);

  if (g_state == ST_WAIT_REPLY && millis() - waitStart > REPLY_WAIT_MS) {
    Serial.println("[TURN] Jawab nahi aaya - timeout");
    setState(ST_IDLE);
  }

  if (wsConnected && millis() - lastStatus > 5UL * 60 * 1000)
    sendStatus();
}
