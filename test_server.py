"""
Prabhu / Eleven Voice AI Server (Alexa-style: Fast Gemini + Natural Neural TTS)

Flow:
  1. "Hello" -> ESP32 turant "uh-huh" chime bajata hai + bina Gemini ke
     pre-cached natural greeting bajti hai: "Hello, I am Eleven, how may I help you?"
  2. Continuous Conversation (15s follow-up): Har jawab ke baad ESP32 15 sec
     tak sunta rehta hai — baar-baar "Hello" nahi bolna padta. Jab 15 sec koi
     na bole tabhi IDLE jata hai.
  3. Natural Voice: Microsoft Edge Neural TTS (en-IN-NeerjaNeural) + ffmpeg,
     fallback macOS `say -v Tara`.

Run:
  python3 "/Users/ajayprataptomar/Downloads/prabhu /test_server.py"
"""

import asyncio
from datetime import datetime
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import wave

import edge_tts
import numpy as np
import requests
import speech_recognition as sr
import websockets

PORT = 8765
RATE = 16000
FRAME_BYTES = 640  # 20 ms PCM16 mono
JITTER_FRAMES = 8  # 160 ms initial burst so ESP32 playback starts smoothly

# ===================== Gemini Config =====================
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")  # export GEMINI_API_KEY=... before running
GEMINI_ENDPOINT = os.environ.get(
    "GEMINI_ENDPOINT",
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
)
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_TIMEOUT = float(os.environ.get("GEMINI_TIMEOUT", "12"))

# ===================== STT / TTS Config =====================
STT_LANG = os.environ.get("STT_LANG", "en-IN")
EDGE_VOICE = os.environ.get("EDGE_VOICE", "en-IN-NeerjaNeural")
EDGE_RATE = os.environ.get("EDGE_RATE", "+10%")
FALLBACK_SAY_VOICE = os.environ.get("TTS_VOICE", "Tara")
GREETING_TEXT = "Hello, I am Harikson, how may I help you?"
ASK_SONG_TEXT = "Which song would you like me to play?"

SAVE_DEBUG_WAV = True
SAVE_DIR = os.path.dirname(os.path.abspath(__file__))

HTTP = requests.Session()
HTTP.headers.update({
    "Content-Type": "application/json",
    "x-goog-api-key": GEMINI_API_KEY,
})

GREETING_WORDS = {
    "harikson", "hariksan", "harrison", "eleven", "11", "hello", "hi", "hey", "hlo", "halo", "helo",
    "hello harikson", "hi harikson", "hey harikson",
    "hello eleven", "hi eleven", "hey eleven",
    "hello 11", "hi 11", "hey 11",
    "hello prabhu", "hi prabhu", "hey prabhu",
}

GENERIC_PLAY_PHRASES = {
    "play", "play it", "play music", "play a song", "play song", "play songs",
    "play some music", "play youtube", "open youtube", "music",
    "gaana", "gaana chalao", "song", "songs",
}
STOP_MUSIC_PHRASES = {
    "stop", "stop music", "stop the music", "pause", "band karo", "gaana band karo",
}
GOODBYE_PHRASES = {
    "bye", "goodbye", "good bye", "bye bye", "byebye",
    "bye harikson", "goodbye harikson", "good bye harikson",
    "bye eleven", "goodbye eleven", "good bye eleven",
    "see you", "see ya", "good night", "goodnight",
    "go to sleep", "sleep", "so jao",
    "thats all", "that is all", "nothing else", "i am done", "im done",
}
DEFAULT_VOLUME = 70

GREETING_PCM = b""
ASK_SONG_PCM = b""
TTS_CACHE: dict[str, bytes] = {}


def find_youtube_url_sync(song_query: str) -> str:
    """Find top YouTube video URL for `song_query`."""
    q = urllib.parse.quote_plus(song_query)
    search_url = f"https://www.youtube.com/results?search_query={q}"
    try:
        r = requests.get(
            search_url,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=5,
        )
        m = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', r.text)
        if m:
            return f"https://www.youtube.com/watch?v={m.group(1)}"
    except Exception as exc:
        print(f"[YT SEARCH ERR] {exc}")
    return f"ytsearch1:{song_query}"


def resolve_youtube_audio_url_sync(song_query: str) -> str | None:
    """Resolve direct audio stream URL via yt-dlp."""
    target = find_youtube_url_sync(song_query)
    print(f"[YT] Resolving audio: {target}")
    try:
        res = subprocess.run(
            [
                sys.executable, "-m", "yt_dlp",
                "-f", "bestaudio/best",
                "-g", "--no-playlist", "--no-warnings",
                target,
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        for line in res.stdout.splitlines():
            line = line.strip()
            if line.startswith("http"):
                return line
    except Exception as exc:
        print(f"[YT-DLP ERR] {exc}")
    return None


def _parse_volume_command(text: str, current_vol: int) -> tuple[int, str] | None:
    """Parse English/Hinglish voice volume commands (0..100%)."""
    low = re.sub(r"\s+", " ", text.lower()).strip()
    has_vol_word = bool(re.search(r"\b(volume|awaaz|awaz|sound|voice|vol)\b", low))

    if re.search(r"\b(mute|unmute)\b", low):
        if "unmute" in low:
            v = current_vol if current_vol > 0 else 50
            return v, f"Volume set to {v} percent."
        return 0, "Volume muted."

    if not has_vol_word and "%" not in low and "percent" not in low:
        if re.search(r"\b(louder|quieter|softer)\b", low):
            has_vol_word = True
        else:
            return None

    m_num = re.search(r"(\d{1,3})\s*(?:%|percent|pratishat)?", low)
    if m_num:
        v = max(0, min(100, int(m_num.group(1))))
        return v, f"Volume set to {v} percent."

    if re.search(r"\b(full|max|maximum|pura)\b", low):
        return 100, "Volume set to 100 percent."
    if re.search(r"\b(zero|off|band|silent)\b", low):
        return 0, "Volume muted."
    if re.search(r"\b(badha|badhao|bada|bado|zyada|jyada|up|increase|high|louder|raise|tez)\b", low):
        v = min(100, current_vol + 15)
        return v, f"Volume increased to {v} percent."
    if re.search(r"\b(kam|km|ghata|ghatao|down|decrease|low|lower|softer|quieter|slow|dheere|dhire)\b", low):
        v = max(5, current_vol - 15)
        return v, f"Volume decreased to {v} percent."
    return None


def _check_time_date_command(text: str) -> str | None:
    """Instant local time/date answer without waiting for Gemini."""
    low = re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()
    asks_time = bool(re.search(r"\b(time|baje|samay|clock)\b", low)) and bool(
        re.search(r"\b(what|whats|tell|current|now|kya|kitne|hua|batao|btado|is)\b", low)
        or low in {"time", "time please", "current time"}
    )
    asks_date = bool(re.search(r"\b(date|tarikh|tareekh|day today|today day)\b", low)) and bool(
        re.search(r"\b(what|whats|tell|today|todays|aaj|which|kya|batao|is)\b", low)
        or low in {"date", "todays date", "today date"}
    )
    if not asks_time and not asks_date:
        return None
    now = datetime.now()
    t_str = now.strftime("%I:%M %p").lstrip("0")
    d_str = now.strftime("%A, %B %d, %Y").replace(" 0", " ")
    if asks_time and asks_date:
        return f"Today is {d_str}, and the time is {t_str}."
    if asks_date:
        return f"Today is {d_str}."
    return f"It is {t_str}."


def fetch_weather_sync(text: str) -> str | None:
    """Fetch live weather via wttr.in (no API key needed) if `text` asks for weather."""
    low = re.sub(r"[^a-z0-9 ]", " ", text.lower()).strip()
    if not re.search(r"\b(weather|mausam|temperature|temp|forecast|rain|barish|baarish)\b", low):
        return None

    city = ""
    m = re.search(r"\b(?:in|for|at|of)\s+([a-zA-Z ]{2,30})$", low)
    if m:
        cand = re.sub(r"\b(today|now|right now|currently|aaj)\b", "", m.group(1)).strip()
        if cand:
            city = cand

    url = f"https://wttr.in/{urllib.parse.quote(city)}?format=j1" if city else "https://wttr.in/?format=j1"
    try:
        r = requests.get(url, headers={"User-Agent": "curl/8.0"}, timeout=6)
        r.raise_for_status()
        data = r.json()
        cur = data["current_condition"][0]
        temp_c = cur.get("temp_C", "")
        feels_c = cur.get("FeelsLikeC", "")
        desc = (cur.get("weatherDesc") or [{}])[0].get("value", "").strip()
        area = ((data.get("nearest_area") or [{}])[0].get("areaName") or [{}])[0].get("value", "")
        place = city.title() if city else (area or "your area")
        if temp_c and desc:
            if feels_c and feels_c != temp_c:
                return f"In {place}, it is {temp_c} degrees Celsius and {desc}, feeling like {feels_c}."
            return f"In {place}, it is currently {temp_c} degrees Celsius with {desc}."
    except Exception as exc:
        print(f"[WEATHER ERR] {exc}")
    return "Sorry, I could not fetch the live weather right now."


def _extract_song_query(text: str) -> str | None:
    """Return song name if `text` is a 'play <song>' command, else None."""
    clean = re.sub(r"\s+", " ", text).strip()
    if re.search(r"\b(?:how|what|why|when|where)\b.*\bto\s+play\b", clean, flags=re.I):
        return None
    m = re.search(
        r"\b(?:please\s+)?play(?:\s+me)?\s+(.+?)(?:\s+(?:on|in)\s+youtube)?$",
        clean,
        flags=re.I,
    )
    if not m:
        return None
    song = m.group(1).strip(" .,!?")
    low = re.sub(r"[^a-z0-9 ]", "", song.lower()).strip()
    if low in {"music", "a song", "song", "songs", "some music", "some songs", "a music", "youtube", ""}:
        return ""  # generic play request without song name
    return song


def save_wav(name: str, pcm: bytes) -> None:
    path = os.path.join(SAVE_DIR, name)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)


def _clean_tts_text(text: str) -> str:
    clean = re.sub(r"[*_`#>\[\]]+", " ", text)
    return re.sub(r"\s+", " ", clean).strip()


def _say_fallback_sync(clean: str) -> bytes:
    """Offline fallback TTS via macOS `say`."""
    fd, wav_path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        cmd = [
            "say", "-v", FALLBACK_SAY_VOICE, "-r", "185",
            "-o", wav_path,
            f"--data-format=LEI16@{RATE}", "--channels=1",
            clean,
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        with wave.open(wav_path, "rb") as w:
            return w.readframes(w.getnframes())
    finally:
        if os.path.exists(wav_path):
            os.remove(wav_path)


async def stream_tts_pipe(ws, turn: int, text: str, state: dict, pace: dict) -> bool:
    """Stream edge-tts MP3 live into ffmpeg stdin and send 20ms PCM chunks immediately."""
    clean = _clean_tts_text(text)
    if not clean or state["turn"] != turn:
        return True

    if clean in TTS_CACHE:
        pcm = TTS_CACHE[clean]
        if not pace["started"]:
            await ws.send(json.dumps({"type": "speak_start", "turn": turn}))
            pace["started"] = True
            pace["t_next"] = time.monotonic()
        for i in range(0, len(pcm), FRAME_BYTES):
            if state["turn"] != turn:
                return False
            await ws.send(pcm[i:i + FRAME_BYTES])
            pace["chunk_idx"] += 1
            if pace["chunk_idx"] > JITTER_FRAMES:
                pace["t_next"] += 0.020
                wait = pace["t_next"] - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
            else:
                pace["t_next"] = time.monotonic()
        return True

    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error",
        "-f", "mp3", "-i", "pipe:0",
        "-f", "s16le", "-ar", str(RATE), "-ac", "1", "pipe:1",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )

    async def feed_mp3():
        try:
            comm = edge_tts.Communicate(clean, EDGE_VOICE, rate=EDGE_RATE)
            async for chunk in comm.stream():
                if state["turn"] != turn:
                    break
                if chunk["type"] == "audio":
                    proc.stdin.write(chunk["data"])
                    await proc.stdin.drain()
        except Exception as exc:
            print(f"[TTS STREAM ERR] {exc}")
        finally:
            if proc.stdin and not proc.stdin.is_closing():
                proc.stdin.close()

    feed_task = asyncio.create_task(feed_mp3())
    got_audio = False
    try:
        while state["turn"] == turn:
            chunk = await proc.stdout.read(FRAME_BYTES)
            if not chunk:
                break
            while len(chunk) < FRAME_BYTES:
                more = await proc.stdout.read(FRAME_BYTES - len(chunk))
                if not more:
                    break
                chunk += more
            if state["turn"] != turn:
                return False
            if not pace["started"]:
                await ws.send(json.dumps({"type": "speak_start", "turn": turn}))
                pace["started"] = True
                pace["t_next"] = time.monotonic()
            got_audio = True
            await ws.send(chunk)
            pace["chunk_idx"] += 1
            if pace["chunk_idx"] > JITTER_FRAMES:
                pace["t_next"] += 0.020
                wait = pace["t_next"] - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
            else:
                pace["t_next"] = time.monotonic()
    finally:
        if not feed_task.done():
            feed_task.cancel()
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()

    if not got_audio and state["turn"] == turn:
        pcm = await asyncio.to_thread(_say_fallback_sync, clean)
        if pcm:
            if not pace["started"]:
                await ws.send(json.dumps({"type": "speak_start", "turn": turn}))
                pace["started"] = True
                pace["t_next"] = time.monotonic()
            for i in range(0, len(pcm), FRAME_BYTES):
                if state["turn"] != turn:
                    return False
                await ws.send(pcm[i:i + FRAME_BYTES])
                pace["chunk_idx"] += 1
                if pace["chunk_idx"] > JITTER_FRAMES:
                    pace["t_next"] += 0.020
                    wait = pace["t_next"] - time.monotonic()
                    if wait > 0:
                        await asyncio.sleep(wait)
    return state["turn"] == turn


def _extract_sse_delta(chunk: dict) -> str:
    """Extract raw text delta from Gemini SSE JSON without stripping leading/trailing spaces."""
    parts = []
    for cand in chunk.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            txt = part.get("text")
            if isinstance(txt, str):
                parts.append(txt)
    return "".join(parts)


MEMORY_FILE = os.path.join(SAVE_DIR, "chat_memory.json")
MAX_HISTORY_TURNS = 10
DEVICE_HISTORIES: dict[str, list[list[str]]] = {}


def _load_histories() -> dict[str, list[list[str]]]:
    try:
        if os.path.exists(MEMORY_FILE):
            with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
    except Exception as exc:
        print(f"[MEM LOAD ERR] {exc}")
    return {}


def _save_histories() -> None:
    try:
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump(DEVICE_HISTORIES, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[MEM SAVE ERR] {exc}")


DEVICE_HISTORIES = _load_histories()


def _remember_turn(state: dict, user_text: str, reply_text: str) -> None:
    if not user_text or not reply_text:
        return
    hist = state["history"]
    hist.append([user_text, reply_text])
    if len(hist) > MAX_HISTORY_TURNS:
        del hist[:-MAX_HISTORY_TURNS]
    dev_id = state.get("device_id") or "default"
    DEVICE_HISTORIES[dev_id] = hist
    _save_histories()


def _build_gemini_payload(user_text: str, history: list | None) -> dict:
    """Build native multi-turn Gemini payload with systemInstruction and role-based contents."""
    now_str = datetime.now().strftime("%A, %B %d, %Y %I:%M %p")
    sys_text = (
        f"You are Harikson, a warm natural voice assistant like Alexa. Current local time: {now_str}. "
        "Always reply in simple, natural English in 1 to 2 short spoken sentences with no markdown or symbols. "
        "Use the conversation history to understand follow-up questions and pronouns like it, that, there, he, she, or why."
    )
    contents = []
    if history:
        for turn_pair in history[-MAX_HISTORY_TURNS:]:
            if len(turn_pair) >= 2:
                u, a = turn_pair[0], turn_pair[1]
                contents.append({"role": "user", "parts": [{"text": u}]})
                contents.append({"role": "model", "parts": [{"text": a}]})
    contents.append({"role": "user", "parts": [{"text": user_text}]})
    return {
        "systemInstruction": {"parts": [{"text": sys_text}]},
        "contents": contents,
        "generationConfig": {
            "thinkingConfig": {"thinkingBudget": 0},
            "maxOutputTokens": 90,
        },
    }


def stream_gemini_sentences_sync(
    user_text: str,
    history: list | None,
    sent_q: asyncio.Queue,
    loop: asyncio.AbstractEventLoop,
) -> None:
    """Stream Gemini SSE response and push complete sentences into `sent_q` immediately."""
    stream_url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:streamGenerateContent?alt=sse"
    payload = _build_gemini_payload(user_text, history)

    emitted = 0
    buf = ""
    try:
        with HTTP.post(stream_url, json=payload, stream=True, timeout=(4, GEMINI_TIMEOUT)) as r:
            r.raise_for_status()
            for raw_line in r.iter_lines(decode_unicode=True):
                if not raw_line or not raw_line.startswith("data:"):
                    continue
                body = raw_line[5:].strip()
                if not body or body == "[DONE]":
                    continue
                try:
                    chunk = json.loads(body)
                except json.JSONDecodeError:
                    continue
                delta = _extract_sse_delta(chunk)
                if not delta:
                    continue
                buf += delta
                while True:
                    m = re.match(r"^(.*?[.!?](?:\s+|$))(.*)$", buf, flags=re.S)
                    if not m:
                        break
                    s = m.group(1).strip()
                    buf = m.group(2)
                    if s:
                        emitted += 1
                        loop.call_soon_threadsafe(sent_q.put_nowait, s)
        rem = buf.strip()
        if rem:
            emitted += 1
            loop.call_soon_threadsafe(sent_q.put_nowait, rem)
    except Exception as exc:
        print(f"[GEMINI STREAM ERR] {exc}")
        if emitted == 0:
            fallback = ask_gemini_sync(user_text, history)
            if fallback:
                loop.call_soon_threadsafe(sent_q.put_nowait, fallback)
    finally:
        loop.call_soon_threadsafe(sent_q.put_nowait, None)


async def tts_pcm_async(text: str) -> bytes:
    """Natural neural TTS via edge-tts -> ffmpeg 16 kHz PCM16 mono (fallback: macOS say)."""
    clean = _clean_tts_text(text)
    if not clean:
        return b""
    if clean in TTS_CACHE:
        return TTS_CACHE[clean]

    try:
        comm = edge_tts.Communicate(clean, EDGE_VOICE, rate=EDGE_RATE)
        mp3 = bytearray()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                mp3.extend(chunk["data"])
        if mp3:
            res = await asyncio.to_thread(
                subprocess.run,
                [
                    "ffmpeg", "-loglevel", "error",
                    "-f", "mp3", "-i", "pipe:0",
                    "-f", "s16le", "-ar", str(RATE), "-ac", "1",
                    "pipe:1",
                ],
                input=bytes(mp3),
                capture_output=True,
                check=True,
            )
            pcm = res.stdout
            if len(clean) < 120:
                TTS_CACHE[clean] = pcm
            return pcm
    except Exception as exc:
        print(f"[TTS EDGE ERR] {exc} -> falling back to macOS say")

    pcm = await asyncio.to_thread(_say_fallback_sync, clean)
    if len(clean) < 120:
        TTS_CACHE[clean] = pcm
    return pcm


def prepare_audio_for_stt(pcm: bytes) -> bytes | None:
    """Trim silence and boost quiet mic signal before STT."""
    if len(pcm) < RATE // 2:  # < 0.25s
        return None
    arr = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    peak = float(np.max(np.abs(arr)))
    if peak < 250.0:
        return None

    active = np.abs(arr) > max(120.0, peak * 0.04)
    idx = np.flatnonzero(active)
    if len(idx) == 0:
        return None
    pad = int(RATE * 0.15)
    lo = max(0, int(idx[0]) - pad)
    hi = min(len(arr), int(idx[-1]) + pad)
    arr = arr[lo:hi]
    if len(arr) < int(RATE * 0.2):
        return None

    peak = float(np.max(np.abs(arr)))
    if 0.0 < peak < 18000.0:
        gain = min(18000.0 / peak, 10.0)
        arr = np.clip(arr * gain, -32767.0, 32767.0)

    # 200 ms silence guard on both ends so STT doesn't clip edge words
    sil = np.zeros(int(RATE * 0.2), dtype=np.float32)
    arr = np.concatenate([sil, arr, sil])

    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(arr.astype(np.int16).tobytes())
    return out.getvalue()


def stt_sync(pcm: bytes) -> str:
    """Run fast Speech-to-Text on recorded PCM16 audio."""
    wav_bytes = prepare_audio_for_stt(pcm)
    if not wav_bytes:
        return ""
    rec = sr.Recognizer()
    with sr.AudioFile(io.BytesIO(wav_bytes)) as src:
        audio = rec.record(src)
    try:
        return rec.recognize_google(audio, language=STT_LANG).strip()
    except sr.UnknownValueError:
        return ""
    except Exception as exc:
        print(f"[STT ERR] {exc}")
        return ""


def _extract_text(obj) -> str:
    """Extract reply text from either Gemini generateContent or interactions JSON."""
    if isinstance(obj, str):
        return obj.strip()
    if isinstance(obj, list):
        for item in reversed(obj):
            txt = _extract_text(item)
            if txt:
                return txt
        return ""
    if not isinstance(obj, dict):
        return ""
    if obj.get("type") == "thought":
        return ""

    for key in ("steps", "outputs", "candidates", "output", "content", "parts"):
        if key in obj:
            txt = _extract_text(obj[key])
            if txt:
                return txt
    if isinstance(obj.get("text"), str) and obj["text"].strip():
        return obj["text"].strip()
    return ""


def ask_gemini_sync(user_text: str, history: list | None = None) -> str:
    """Call Gemini API with low-latency settings and native multi-turn context."""
    if ":generateContent" in GEMINI_ENDPOINT:
        payload = _build_gemini_payload(user_text, history)
    else:
        payload = {"model": GEMINI_MODEL, "input": user_text}

    resp = None
    for attempt in range(2):
        try:
            resp = HTTP.post(GEMINI_ENDPOINT, json=payload, timeout=GEMINI_TIMEOUT)
        except Exception as exc:
            print(f"[GEMINI NET ERR] {exc}")
            return "Sorry, I could not reach Gemini right now."
        if resp.status_code in (429, 503) and attempt == 0:
            time.sleep(0.35)
            continue
        break

    if resp.status_code != 200:
        print(f"[GEMINI ERR] HTTP {resp.status_code}: {resp.text[:500]}")
        if resp.status_code in (401, 403):
            return "My Gemini API key is invalid or suspended. Please update the key."
        if resp.status_code == 503:
            return "Gemini is busy right now, please ask again in a moment."
        return "Sorry, Gemini returned an error."

    try:
        data = resp.json()
    except Exception:
        print(f"[GEMINI RAW] {resp.text[:300]}")
        return "Sorry, I got an invalid response from Gemini."

    reply = _extract_text(data)
    if not reply:
        print(f"[GEMINI EMPTY] {data}")
        return "Sorry, I did not get a reply."
    return reply


async def play_back(ws, turn: int, pcm: bytes, state: dict, follow_up: bool = True) -> None:
    """Stream PCM16 mono chunks to ESP32 with 0ms initial jitter fill."""
    if not pcm:
        await ws.send(json.dumps({"type": "turn_end", "turn": turn}))
        return

    await ws.send(json.dumps({"type": "speak_start", "turn": turn}))
    t_next = time.monotonic()
    chunk_idx = 0

    for i in range(0, len(pcm), FRAME_BYTES):
        if state["turn"] != turn:
            print(f"[turn {turn}] reply interrupted")
            return
        await ws.send(pcm[i:i + FRAME_BYTES])
        chunk_idx += 1
        if chunk_idx > JITTER_FRAMES:
            t_next += 0.020
            wait = t_next - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
        else:
            t_next = time.monotonic()

    await ws.send(json.dumps({
        "type": "speak_end",
        "turn": turn,
        "follow_up": follow_up,
    }))
    await ws.send(json.dumps({"type": "eyes", "action": "blink", "times": 1}))


async def stream_youtube_to_esp(ws, turn: int, song_query: str, state: dict, hb_task) -> None:
    """Stream YouTube audio directly to ESP32 speaker with instant barge-in support."""
    if os.environ.get("YOUTUBE_DRY_RUN") == "1":
        reply_pcm = await tts_pcm_async(f"Playing {song_query}.")
        hb_task.cancel()
        await play_back(ws, turn, reply_pcm, state, follow_up=False)
        return

    audio_url, intro_pcm = await asyncio.gather(
        asyncio.to_thread(resolve_youtube_audio_url_sync, song_query),
        tts_pcm_async(f"Playing {song_query}."),
    )
    if state["turn"] != turn:
        return
    hb_task.cancel()

    if not audio_url:
        err_pcm = await tts_pcm_async("Sorry, I could not play that song right now.")
        await play_back(ws, turn, err_pcm, state, follow_up=True)
        return

    print(f"[YT] URL resolved -> starting ffmpeg stream for '{song_query}'")
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error",
        "-user_agent", "Mozilla/5.0",
        "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "2",
        "-i", audio_url,
        "-f", "s16le", "-ar", str(RATE), "-ac", "1", "pipe:1",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        await ws.send(json.dumps({"type": "speak_start", "turn": turn}))
        t_next = time.monotonic()
        chunk_idx = 0
        song_bytes = 0

        # 1) Play short "Playing <song>." intro first
        for i in range(0, len(intro_pcm), FRAME_BYTES):
            if state["turn"] != turn:
                print(f"[turn {turn}] song intro interrupted")
                return
            await ws.send(intro_pcm[i:i + FRAME_BYTES])
            chunk_idx += 1
            if chunk_idx > JITTER_FRAMES:
                t_next += 0.020
                wait = t_next - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
            else:
                t_next = time.monotonic()

        print(f"[YT] Intro sent -> streaming song audio...")
        # 2) Stream song PCM chunks at 20ms pace; stops immediately on barge-in
        while state["turn"] == turn:
            chunk = await proc.stdout.read(FRAME_BYTES)
            if not chunk:
                break
            while len(chunk) < FRAME_BYTES:
                more = await proc.stdout.read(FRAME_BYTES - len(chunk))
                if not more:
                    break
                chunk += more
            if state["turn"] != turn:
                print(f"[turn {turn}] song interrupted by user")
                return
            await ws.send(chunk)
            song_bytes += len(chunk)
            if song_bytes % (RATE * 2 * 5) < FRAME_BYTES:
                print(f"[YT] Streamed {song_bytes // (RATE * 2)}s...")
            chunk_idx += 1
            if chunk_idx > JITTER_FRAMES:
                t_next += 0.020
                wait = t_next - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
            else:
                t_next = time.monotonic()

        err_msg = (await proc.stderr.read()).decode(errors="ignore").strip()
        if err_msg:
            print(f"[YT FFMPEG ERR] {err_msg}")
        print(f"[YT] Stream finished ({song_bytes / (RATE * 2):.1f}s)")

        if state["turn"] == turn:
            await ws.send(json.dumps({
                "type": "speak_end",
                "turn": turn,
                "follow_up": False,
            }))
            await ws.send(json.dumps({"type": "eyes", "action": "blink", "times": 1}))
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()


async def thinking_heartbeat(ws, turn: int, state: dict) -> None:
    """Send 'thinking' every 5s so long server searches never hit ESP32 20s timeout."""
    try:
        while state["turn"] == turn:
            await asyncio.sleep(5.0)
            if state["turn"] != turn:
                break
            await ws.send(json.dumps({"type": "thinking", "turn": turn}))
    except asyncio.CancelledError:
        pass


async def process_turn(ws, turn: int, pcm: bytes, reason: str, state: dict) -> None:
    """Handle one voice turn: wake greeting -> STT -> Music/Gemini -> TTS."""
    t0 = time.monotonic()

    if reason == "wake_only":
        print(f"[turn {turn}] 6.5s silence after wake -> silently sleeping (Alexa style)")
        await ws.send(json.dumps({"type": "turn_end", "turn": turn, "follow_up": False}))
        return

    if reason == "no_speech":
        state["awaiting_song"] = False
        print(f"[turn {turn}] 15s idle timeout -> back to wake-word")
        await ws.send(json.dumps({"type": "turn_end", "turn": turn}))
        return

    if SAVE_DEBUG_WAV and pcm:
        save_wav(f"turn_{turn}.wav", pcm)

    hb_task = asyncio.create_task(thinking_heartbeat(ws, turn, state))
    try:
        t_stt = time.monotonic()
        text = await asyncio.to_thread(stt_sync, pcm)
        print(f"[turn {turn}] STT ({time.monotonic() - t_stt:.2f}s): {text!r}")

        if state["turn"] != turn:
            return

        if not text:
            keep_fu = (state.get("mode") == "follow_up" and len(pcm) < RATE * 2 * 3)
            await ws.send(json.dumps({"type": "turn_end", "turn": turn, "follow_up": keep_fu}))
            return

        norm = re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()
        if norm in GREETING_WORDS and not state["awaiting_song"]:
            print(f"[turn {turn}] Greeting without Gemini ({time.monotonic() - t0:.2f}s)")
            hb_task.cancel()
            await ws.send(json.dumps({"type": "gesture", "name": "wave", "arm": "right"}))
            await play_back(ws, turn, GREETING_PCM, state, follow_up=True)
            return

        question = re.sub(
            r"^(?:(?:hello|hi|hey)\s+)?(?:harikson|hariksan|harrison|eleven|11|prabhu)\b[\s,]*|^(?:hello|hi|hey)\b[\s,]*",
            "",
            text,
            flags=re.I,
        ).strip() or text
        q_norm = re.sub(r"[^a-z0-9 ]", "", question.lower()).strip()

        if q_norm in {"clear memory", "forget everything", "new topic", "reset memory", "forget context"}:
            state["history"] = []
            DEVICE_HISTORIES[state.get("device_id") or "default"] = []
            _save_histories()
            reply_pcm = await tts_pcm_async("Okay, I cleared our conversation memory.")
            if state["turn"] != turn:
                return
            hb_task.cancel()
            await play_back(ws, turn, reply_pcm, state, follow_up=True)
            return

        # Volume control: "volume 25% karo", "volume thoda badhao", "volume kam karo"
        vol_cmd = _parse_volume_command(question, state["volume"])
        if vol_cmd and not state["awaiting_song"]:
            new_vol, vol_reply = vol_cmd
            state["volume"] = new_vol
            await ws.send(json.dumps({"type": "config", "volume": new_vol}))
            print(f"[turn {turn}] Volume -> {new_vol}% ({vol_reply})")
            reply_pcm = await tts_pcm_async(vol_reply)
            if state["turn"] != turn:
                return
            hb_task.cancel()
            await play_back(ws, turn, reply_pcm, state, follow_up=True)
            return

        if q_norm in GOODBYE_PHRASES:
            state["awaiting_song"] = False
            reply_pcm = await tts_pcm_async("Goodbye! Say Harikson whenever you need me.")
            if state["turn"] != turn:
                return
            hb_task.cancel()
            await ws.send(json.dumps({"type": "gesture", "name": "wave", "arm": "right"}))
            print(f"[turn {turn}] Goodbye -> sleep (follow_up=False)")
            await play_back(ws, turn, reply_pcm, state, follow_up=False)
            return

        if re.search(r"\b(wave|haath|hath|hands?)\b", q_norm) and re.search(r"\b(wave|hilao|move|raise|up|hello|hi)\b", q_norm):
            g_name = "raise" if re.search(r"\b(raise|up|upar)\b", q_norm) else "wave"
            await ws.send(json.dumps({"type": "gesture", "name": g_name, "arm": "right"}))
            reply_pcm = await tts_pcm_async("Sure!" if g_name == "raise" else "Hello there!")
            if state["turn"] != turn:
                return
            hb_task.cancel()
            await play_back(ws, turn, reply_pcm, state, follow_up=True)
            return

        if q_norm in STOP_MUSIC_PHRASES and not state["awaiting_song"]:
            reply_pcm = await tts_pcm_async("Okay, stopped.")
            if state["turn"] != turn:
                return
            hb_task.cancel()
            await play_back(ws, turn, reply_pcm, state, follow_up=False)
            return

        # Live Time / Date & Weather (Alexa-style real-time answers)
        time_reply = _check_time_date_command(question)
        if time_reply and not state["awaiting_song"]:
            print(f"[turn {turn}] Time/Date: {time_reply!r}")
            _remember_turn(state, question, time_reply)
            reply_pcm = await tts_pcm_async(time_reply)
            if state["turn"] != turn:
                return
            hb_task.cancel()
            await play_back(ws, turn, reply_pcm, state, follow_up=True)
            return

        weather_reply = await asyncio.to_thread(fetch_weather_sync, question) if not state["awaiting_song"] else None
        if weather_reply:
            print(f"[turn {turn}] Weather: {weather_reply!r}")
            _remember_turn(state, question, weather_reply)
            reply_pcm = await tts_pcm_async(weather_reply)
            if state["turn"] != turn:
                return
            hb_task.cancel()
            await play_back(ws, turn, reply_pcm, state, follow_up=True)
            return

        # Music intent: 1) awaiting song name from previous "play music" prompt
        song_to_play = None
        if state["awaiting_song"]:
            state["awaiting_song"] = False
            if q_norm in {"cancel", "stop", "nothing", "never mind", "nevermind"}:
                reply_pcm = await tts_pcm_async("Okay, cancelled.")
                hb_task.cancel()
                await play_back(ws, turn, reply_pcm, state, follow_up=True)
                return
            song_to_play = re.sub(r"^(?:please\s+)?play\s+", "", question, flags=re.I).strip() or question
        # 2) generic "play music" / "play a song" without song name -> ask which song
        elif q_norm in GENERIC_PLAY_PHRASES or _extract_song_query(question) == "":
            state["awaiting_song"] = True
            print(f"[turn {turn}] Generic play request -> asking which song")
            hb_task.cancel()
            await play_back(ws, turn, ASK_SONG_PCM, state, follow_up=True)
            return
        # 3) "play <song name>" directly
        else:
            song_to_play = _extract_song_query(question)

        if song_to_play:
            _remember_turn(state, question, f"Playing {song_to_play} on YouTube.")
            print(f"[turn {turn}] Streaming '{song_to_play}' to ESP32 speaker...")
            await stream_youtube_to_esp(ws, turn, song_to_play, state, hb_task)
            return

        t_gem = time.monotonic()
        sent_q: asyncio.Queue[str | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()
        gem_task = asyncio.create_task(
            asyncio.to_thread(stream_gemini_sentences_sync, question, state["history"], sent_q, loop)
        )
        pace = {"started": False, "t_next": time.monotonic(), "chunk_idx": 0}
        reply_parts: list[str] = []

        while True:
            sent = await sent_q.get()
            if sent is None or state["turn"] != turn:
                break
            if not reply_parts:
                hb_task.cancel()
                print(f"[turn {turn}] First sentence ({time.monotonic() - t_gem:.2f}s): {sent!r}")
            else:
                print(f"[turn {turn}] Next sentence: {sent!r}")
            reply_parts.append(sent)
            ok = await stream_tts_pipe(ws, turn, sent, state, pace)
            if not ok:
                break

        if not gem_task.done():
            await gem_task

        if state["turn"] != turn:
            return

        full_reply = " ".join(reply_parts).strip()
        if full_reply:
            _remember_turn(state, question, full_reply)

        print(f"[turn {turn}] Streamed reply total {time.monotonic() - t0:.2f}s")
        if pace["started"]:
            await ws.send(json.dumps({
                "type": "speak_end",
                "turn": turn,
                "follow_up": True,
            }))
            await ws.send(json.dumps({"type": "eyes", "action": "blink", "times": 1}))
        else:
            await ws.send(json.dumps({"type": "turn_end", "turn": turn, "follow_up": True}))
    finally:
        if not hb_task.done():
            hb_task.cancel()


async def handler(ws):
    print(f"[+] Robot connected: {ws.remote_address}")
    state = {
        "device_id": "default",
        "turn": None,
        "mode": "wake_word",
        "history": list(DEVICE_HISTORIES.get("default", [])),
        "awaiting_song": False,
        "volume": DEFAULT_VOLUME,
    }
    audio = bytearray()
    reply_task = None

    try:
        async for msg in ws:
            if isinstance(msg, bytes):
                audio.extend(msg)
                continue

            try:
                m = json.loads(msg)
            except json.JSONDecodeError:
                print("[!] galat JSON:", msg)
                continue

            t = m.get("type")
            if t != "status":
                print("[RX]", m)

            if t == "hello":
                dev_id = str(m.get("device_id") or "default")
                state["device_id"] = dev_id
                state["history"] = list(DEVICE_HISTORIES.get(dev_id, []))
                print(f"[MEM] Loaded {len(state['history'])} turns for {dev_id}")
                await ws.send(json.dumps(
                    {"type": "welcome", "owner": "Prabhu", "volume": state["volume"]}))

            elif t == "wake":
                if reply_task and not reply_task.done():
                    reply_task.cancel()
                state["turn"] = m.get("turn")
                state["mode"] = m.get("mode", "wake_word")
                audio = bytearray()

            elif t == "interrupt":
                state["turn"] = None
                if reply_task and not reply_task.done():
                    reply_task.cancel()

            elif t == "speech_end":
                turn = m.get("turn")
                reason = m.get("reason", "silence")
                raw_pcm = bytes(audio)
                secs = len(raw_pcm) / (RATE * 2)
                print(f"[turn {turn}] {secs:.1f} sec audio ({reason})")
                if reply_task and not reply_task.done():
                    reply_task.cancel()
                reply_task = asyncio.create_task(
                    process_turn(ws, turn, raw_pcm, reason, state))

    except websockets.ConnectionClosed:
        pass
    finally:
        if reply_task and not reply_task.done():
            reply_task.cancel()
        print("[-] Robot disconnected")


async def main():
    global GREETING_PCM, ASK_SONG_PCM
    t0 = time.monotonic()
    print(f"[BOOT] Pre-rendering greeting & song prompt with {EDGE_VOICE}...")
    GREETING_PCM, ASK_SONG_PCM = await asyncio.gather(
        tts_pcm_async(GREETING_TEXT),
        tts_pcm_async(ASK_SONG_TEXT),
    )
    print(f"[BOOT] Ready in {time.monotonic() - t0:.2f}s "
          f"({len(GREETING_PCM) / (RATE * 2):.2f}s greeting audio)")
    print(f"[BOOT] Eleven WS server: ws://0.0.0.0:{PORT}/v1/device")
    print(f"[BOOT] Gemini endpoint: {GEMINI_ENDPOINT}")

    async with websockets.serve(handler, "0.0.0.0", PORT,
                                ping_interval=None, max_size=64 * 1024):
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
