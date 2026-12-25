"""Speech providers the super admin picks: speech-to-text and the robot's voice.

STT: google (free, default) | deepgram | openai.   TTS: edge (free, default) | openai.
A paid provider that fails falls back to the free one, so the robot never goes silent.
Language comes from the owner's voice: a hi-IN voice means Hindi in and out.
"""

import asyncio
import io
import logging
import os
import re

import edge_tts
import requests
import speech_recognition as sr

import settings
import usage

log = logging.getLogger("harikson")

STT_PROVIDERS = ("google", "deepgram", "openai")
TTS_PROVIDERS = ("edge", "openai")
KEY_ENV = {"deepgram": "DEEPGRAM_API_KEY", "openai": "OPENAI_API_KEY"}
OPENAI_VOICES = ("shimmer", "coral", "sage", "nova", "alloy", "ash", "ballad", "echo", "fable", "onyx", "verse")
EDGE_RATE = os.environ.get("EDGE_RATE", "+10%")
HTTP = requests.Session()


def key_set(provider: str) -> bool:
    env = KEY_ENV.get(provider)
    return True if env is None else bool(settings.get(env))


def language(voice: str) -> str:
    """BCP-47 language the owner speaks, from their chosen voice."""
    return "hi-IN" if (voice or "").startswith("hi-IN") else os.environ.get("STT_LANG", "en-IN")


def config(saved: dict | None) -> dict:
    saved = saved or {}
    stt = saved.get("stt") if saved.get("stt") in STT_PROVIDERS else "google"
    tts = saved.get("tts") if saved.get("tts") in TTS_PROVIDERS else "edge"
    ov = saved.get("openai_voice") if saved.get("openai_voice") in OPENAI_VOICES else "shimmer"
    return {"stt": stt, "tts": tts, "openai_voice": ov}


# ---------- speech to text (blocking; run in a thread) ----------
def _google(wav: bytes, lang: str) -> str:
    rec = sr.Recognizer()
    with sr.AudioFile(io.BytesIO(wav)) as src:
        audio = rec.record(src)
    try:
        return rec.recognize_google(audio, language=lang).strip()
    except sr.UnknownValueError:
        return ""


def _deepgram(wav: bytes, lang: str) -> str:
    r = HTTP.post(
        "https://api.deepgram.com/v1/listen",
        params={"model": os.environ.get("DEEPGRAM_MODEL", "nova-2"), "language": "hi" if lang == "hi-IN" else lang,
                "smart_format": "true"},
        headers={"Authorization": f"Token {settings.get('DEEPGRAM_API_KEY')}", "Content-Type": "audio/wav"},
        data=wav, timeout=10,
    )
    r.raise_for_status()
    return r.json()["results"]["channels"][0]["alternatives"][0]["transcript"].strip()


def _openai_stt(wav: bytes, lang: str) -> str:
    r = HTTP.post(
        "https://api.openai.com/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {settings.get('OPENAI_API_KEY')}"},
        files={"file": ("speech.wav", wav, "audio/wav")},
        data={"model": os.environ.get("OPENAI_STT_MODEL", "gpt-4o-mini-transcribe"), "language": lang[:2]},
        timeout=15,
    )
    r.raise_for_status()
    return r.json()["text"].strip()


def transcribe(wav: bytes, lang: str, cfg: dict) -> str:
    p, seconds = cfg["stt"], len(wav) / 32000  # 16 kHz, 16 bit
    if p != "google" and key_set(p):
        try:
            text = (_deepgram if p == "deepgram" else _openai_stt)(wav, lang)
            usage.record(f"stt:{p}", seconds)
            return text
        except Exception as exc:
            usage.record(f"stt:{p}", 0, error=True)
            log.error("%s STT failed, using free Google: %s", p, exc)
    try:
        text = _google(wav, lang)
        usage.record("stt:google", seconds)
        return text
    except Exception as exc:
        usage.record("stt:google", 0, error=True)
        log.error("Google STT failed: %s", exc)
        return ""


# ---------- text to speech: MP3 pieces as they arrive ----------
async def _edge_mp3(text: str, voice: str):
    if re.search("[\u0900-\u097f]", text) and not voice.startswith("hi-IN"):  # an English voice is silent on Hindi letters
        voice = "hi-IN-MadhurNeural" if "Prabhat" in voice else "hi-IN-SwaraNeural"
    for last in (False, True):
        sent = False
        try:
            async for ch in edge_tts.Communicate(text, voice, rate=EDGE_RATE).stream():
                if ch["type"] == "audio":
                    sent = True
                    yield ch["data"]
            return
        except Exception:  # the free service drops a connection now and then: once more, unless some of it was already heard
            if sent or last:
                raise


async def _openai_mp3(text: str, openai_voice: str, lang: str):
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()

    def pull():
        try:
            with HTTP.post(
                "https://api.openai.com/v1/audio/speech",
                headers={"Authorization": f"Bearer {settings.get('OPENAI_API_KEY')}"},
                json={"model": os.environ.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"), "voice": openai_voice,
                      "input": text, "response_format": "mp3",
                      "instructions": "Warm, friendly home assistant with an Indian accent."
                      + (" Speak natural Hindi." if lang == "hi-IN" else "")},
                stream=True, timeout=(5, 30),
            ) as r:
                r.raise_for_status()
                for chunk in r.iter_content(4096):
                    loop.call_soon_threadsafe(q.put_nowait, chunk)
        except Exception as exc:
            loop.call_soon_threadsafe(q.put_nowait, exc)
        finally:
            loop.call_soon_threadsafe(q.put_nowait, None)

    asyncio.create_task(asyncio.to_thread(pull))  # ponytail: if the turn is cut, the download finishes unused
    while (c := await q.get()) is not None:
        if isinstance(c, Exception):
            raise c
        yield c


async def mp3_stream(text: str, voice: str, cfg: dict):
    """The paid voice if chosen; the free Edge voice if it is not, or fails before any audio."""
    if cfg["tts"] == "openai" and key_set("openai"):
        sent = False
        try:
            async for c in _openai_mp3(text, cfg["openai_voice"], language(voice)):
                if not sent:
                    usage.record("tts:openai", len(text))
                sent = True
                yield c
            return
        except Exception as exc:
            if sent:
                raise
            usage.record("tts:openai", 0, error=True)
            log.error("OpenAI TTS failed, using free Edge voice: %s", exc)
    usage.record("tts:edge", len(text))
    async for c in _edge_mp3(text, voice):
        yield c


if __name__ == "__main__":
    assert language("hi-IN-SwaraNeural") == "hi-IN" and language("en-IN-NeerjaNeural") == "en-IN"
    assert config({"stt": "bad", "tts": "openai", "openai_voice": "x"}) == {"stt": "google", "tts": "openai", "openai_voice": "shimmer"}
    print("speech ok")
