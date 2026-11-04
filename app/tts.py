"""Ephemeral gTTS audio generation — Urdu supported via lang='ur'."""

from collections import OrderedDict
from io import BytesIO
from threading import Lock
from time import monotonic
import uuid

from gtts import gTTS

_AUDIO_TTL_SECONDS = 600
_MAX_AUDIO_ITEMS = 100
_audio_cache: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
_audio_lock = Lock()


def _purge_expired(now: float) -> None:
    expired = [
        token for token, (expires_at, _) in _audio_cache.items() if expires_at <= now
    ]
    for token in expired:
        _audio_cache.pop(token, None)


def text_to_speech_urdu(text: str) -> str:
    """Convert text to Urdu speech and retain the MP3 only in process memory."""
    output = BytesIO()
    filename = f"{uuid.uuid4().hex}.mp3"
    tts = gTTS(text=text, lang="ur")
    tts.write_to_fp(output)
    with _audio_lock:
        now = monotonic()
        _purge_expired(now)
        _audio_cache[filename] = (now + _AUDIO_TTL_SECONDS, output.getvalue())
        while len(_audio_cache) > _MAX_AUDIO_ITEMS:
            _audio_cache.popitem(last=False)
    return filename


def get_audio(filename: str) -> bytes | None:
    """Return non-expired audio bytes; no audio is written to disk."""
    with _audio_lock:
        now = monotonic()
        _purge_expired(now)
        item = _audio_cache.get(filename)
        if item is None:
            return None
        _audio_cache.move_to_end(filename)
        return item[1]
