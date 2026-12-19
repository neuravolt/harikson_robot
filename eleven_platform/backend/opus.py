"""Opus for the robot link, through the system's libopus (apt: libopus0, already there with ffmpeg).
One WebSocket message = one 20 ms packet. Without the library robots simply keep sending raw PCM."""
import ctypes
import ctypes.util

RATE, SAMPLES, FRAME = 16000, 320, 640
BITRATE = 32000
_lib = None
for _name in (ctypes.util.find_library("opus"), "libopus.so.0", "/opt/homebrew/lib/libopus.dylib"):
    try:
        _lib = ctypes.CDLL(_name) if _name else None
    except OSError:
        _lib = None
    if _lib:
        break
if _lib:
    _lib.opus_encoder_create.restype = _lib.opus_decoder_create.restype = ctypes.c_void_p
    _lib.opus_encoder_ctl.argtypes = [ctypes.c_void_p, ctypes.c_int]  # the value is variadic: passed as c_int below
    _lib.opus_encode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int32]
    _lib.opus_decode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int32, ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
    _lib.opus_encoder_destroy.argtypes = _lib.opus_decoder_destroy.argtypes = [ctypes.c_void_p]


def available() -> bool:
    return _lib is not None


class Link:
    """Codec state of one robot connection."""

    def __init__(self) -> None:
        err = ctypes.c_int()
        self.enc = _lib.opus_encoder_create(RATE, 1, 2049, ctypes.byref(err))  # OPUS_APPLICATION_AUDIO: speech and music
        self.dec = _lib.opus_decoder_create(RATE, 1, ctypes.byref(err))
        if not self.enc or not self.dec:
            raise RuntimeError(f"opus error {err.value}")
        _lib.opus_encoder_ctl(self.enc, 4002, ctypes.c_int(BITRATE))  # OPUS_SET_BITRATE
        self.rest = b""

    def __del__(self) -> None:
        if getattr(self, "enc", None):
            _lib.opus_encoder_destroy(self.enc)
        if getattr(self, "dec", None):
            _lib.opus_decoder_destroy(self.dec)

    def encode(self, pcm: bytes, last: bool = False) -> list[bytes]:
        """Any length in, whole 20 ms packets out; the remainder waits for the next call (or is padded when last)."""
        pcm = self.rest + pcm
        if last and len(pcm) % FRAME:
            pcm += b"\0" * (FRAME - len(pcm) % FRAME)
        n = len(pcm) // FRAME * FRAME
        self.rest = pcm[n:]
        out, buf = [], ctypes.create_string_buffer(1000)
        for i in range(0, n, FRAME):
            size = _lib.opus_encode(self.enc, pcm[i:i + FRAME], SAMPLES, buf, 1000)
            if size > 0:
                out.append(buf.raw[:size])
        return out

    def decode(self, packet: bytes) -> bytes:
        """PCM of one packet; b"" if it is not Opus or longer than 20 ms."""
        if not 0 < len(packet) <= 1275:
            return b""
        buf = ctypes.create_string_buffer(FRAME)
        n = _lib.opus_decode(self.dec, packet, len(packet), buf, SAMPLES, 0)
        return buf.raw[:n * 2] if n > 0 else b""


def attach(ws) -> Link:
    """From now on this connection's send_bytes takes PCM and sends Opus."""
    link, raw_bytes, raw_text = Link(), ws.send_bytes, ws.send_text

    async def send_bytes(pcm: bytes) -> None:
        for p in link.encode(pcm):
            await raw_bytes(p)

    async def send_text(text: str) -> None:
        if '"speak_start"' in text:
            link.rest = b""
        elif '"speak_end"' in text and link.rest:
            for p in link.encode(b"", last=True):
                await raw_bytes(p)
        await raw_text(text)

    ws.send_bytes, ws.send_text = send_bytes, send_text
    return link
