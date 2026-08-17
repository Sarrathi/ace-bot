"""
Kokoro text-to-speech.

WHY THIS EXISTS
The browser's built-in voices (Web Speech API) are local, concatenative and
sound robotic. Genuinely human speech needs a NEURAL text-to-speech engine.
Kokoro-82M is an open-weight neural TTS model (Apache 2.0) that runs entirely
on this machine through ONNX Runtime -- no API key, no account, no billing,
no network call at synthesis time.

This is a deliberate architectural choice: a cloud TTS provider would
introduce a third-party dependency, a per-character cost, a credential to
protect, and a network round-trip on every reply. Local
inference removes all four. The trade-off is a one-time 350 MB model download
and roughly 1-3 seconds of CPU time per reply, which the cache then amortises
to zero for any repeated phrase.

The model is loaded once, lazily, on the first request and held in memory for
the life of the process. Loading is guarded by a lock so two simultaneous
requests cannot each build their own copy.

Audio is returned as 24 kHz mono WAV. WAV is used rather than MP3 because
encoding MP3 would require bundling ffmpeg; over localhost the extra bytes
cost nothing, and the disk cache means each phrase is only generated once.
"""

import hashlib
import io
import os
import re
import threading
import wave
from pathlib import Path

import numpy as np
from django.conf import settings

CACHE_DIR = Path(settings.BASE_DIR) / "tts_cache"

# Kokoro voice names encode the accent: "af_" / "am_" are American English,
# "bf_" / "bm_" are British. The phonemiser needs to be told which.
_LANG_BY_PREFIX = {"a": "en-us", "b": "en-gb"}

_kokoro = None
_load_failed = False
_lock = threading.Lock()


def _model_paths():
    return Path(settings.KOKORO_MODEL_PATH), Path(settings.KOKORO_VOICES_PATH)


def is_enabled():
    """True when both model files are present on disk."""
    model, voices = _model_paths()
    return model.exists() and voices.exists()


def _lang_for(voice):
    return _LANG_BY_PREFIX.get(voice[:1], "en-us")


def _get_model():
    """
    Load Kokoro once and reuse it. Returns None if the model files are missing
    or the library fails to initialise -- callers treat None as "no audio".
    """
    global _kokoro, _load_failed

    if _kokoro is not None:
        return _kokoro
    if _load_failed:
        return None

    with _lock:
        # Re-check inside the lock: another thread may have loaded it while we
        # were waiting.
        if _kokoro is not None:
            return _kokoro
        if _load_failed:
            return None

        model_path, voices_path = _model_paths()
        if not (model_path.exists() and voices_path.exists()):
            _load_failed = True
            return None

        try:
            from kokoro_onnx import Kokoro
            _kokoro = Kokoro.from_session(_session(str(model_path)),
                                          str(voices_path))
        except Exception:
            # Missing package, corrupt download, unsupported CPU -- all the
            # same to the caller.
            _load_failed = True
            return None

    return _kokoro


def _session(model_path):
    """
    Build the ONNX Runtime session ourselves so we can tune it.

    Two settings matter for latency here. Full graph optimisation is a
    one-time cost at load (which we pay in a background thread at startup)
    and speeds up every generation after it. Capping the thread count to the
    physical cores stops ONNX Runtime from oversubscribing a laptop CPU --
    spawning more threads than cores makes short utterances SLOWER, not
    faster, because the threads spend their time contending rather than
    working, and our utterances are deliberately short.
    """
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

    threads = int(getattr(settings, "KOKORO_THREADS", 0) or 0)
    if threads <= 0:
        # os.cpu_count() reports logical cores; roughly half are physical on a
        # machine with hyper-threading. Capped at 6 -- past that the threads
        # spend more time synchronising than working on utterances this short.
        cpus = os.cpu_count() or 4
        threads = max(2, min(6, cpus // 2))
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL

    return ort.InferenceSession(
        model_path, sess_options=opts, providers=["CPUExecutionProvider"]
    )


# The phonemiser reads "ringgit" as /ɹˈɪŋdʒɪt/ -- a soft g, as in "ridge".
# "ringghit" is not a typo: it phonemises to /ɹˈɪŋɡɪt/, which is the correct
# Malaysian pronunciation. This string is only ever fed to the speech model,
# never shown on screen, so the deliberate misspelling is invisible to users.
_RINGGIT = "ringghit"


def _money(match):
    """RM289.00 -> '289 ringgit'   RM289.50 -> '289 ringgit 50 sen'"""
    whole, cents = match.group(1), match.group(2)
    whole = whole.replace(",", "")
    if cents and cents != "00":
        return f"{whole} {_RINGGIT} {cents.lstrip('0') or '0'} sen"
    return f"{whole} {_RINGGIT}"


# Applied in order -- the order matters, see the money/bracket note below.
_SPEECH_FIXES = [
    # Markdown the model sometimes emits anyway
    (re.compile(r"[*_`#]+"), ""),

    # "RM289.00" would otherwise be spelled out letter by letter. The number
    # pattern must only swallow a comma that is a thousands separator
    # (followed by exactly three digits) -- a plain "RM289, satin crepe" has
    # a list comma there, and eating it merges two clauses into one breath.
    (re.compile(r"\bRM\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{2}))?"), _money),

    # Brackets flatten the intonation -- turn them into spoken asides
    (re.compile(r"\s*\(([^)]*)\)"), r", \1,"),

    # Dashes used as pauses
    (re.compile(r"\s+--?\s+"), ", "),

    # Units, read as words
    (re.compile(r"(\d)\s?cm\b"), r"\1 centimetres"),
    (re.compile(r"(\d)\s?kg\b"), r"\1 kilograms"),

    # Any remaining bare "ringgit" the model wrote itself, same reason as above
    (re.compile(r"\bringgits?\b", re.I), _RINGGIT),

    # A numbered item needs a real pause after the number, or the number runs
    # straight into the product name: "1. Black" -> "1, Black"
    (re.compile(r"^\s*(\d{1,2})[.)]\s+", re.M), r"\1, "),

    # A line break is heard as a full stop, so list items don't run together.
    # Skip it where the line already ends in punctuation.
    (re.compile(r"([^\s.!?:;,])[ \t]*\n+[ \t]*"), r"\1. "),
    (re.compile(r"[ \t]*\n+[ \t]*"), " "),

    # Tidy up whatever the rules above left behind
    (re.compile(r",[\s,]*,"), ","),
    (re.compile(r",\s*([.!?;:])"), r"\1"),
    (re.compile(r"([.!?:;])\s*\."), r"\1"),
    (re.compile(r"\s+([,.!?;:])"), r"\1"),
    (re.compile(r"[ \t]{2,}"), " "),
]


def _speakable(text):
    """
    Rewrite display text into something that sounds natural read aloud.

    The model writes for the screen -- "RM289.00", "(satin crepe)", "**bold**",
    line breaks between list items. Read literally, those produce the flat,
    clipped delivery that makes TTS sound synthetic no matter how good the
    model is. This turns them into the words and pauses a person would
    actually use.

    Perceived naturalness of a voice interface is as much a text-normalisation
    problem as a model-quality one: the same model reading un-normalised text
    sounds noticeably more robotic.
    """
    for pattern, replacement in _SPEECH_FIXES:
        text = pattern.sub(replacement, text)
    return text.strip()


def _to_wav(samples, sample_rate):
    """float32 samples in [-1, 1] -> 16-bit mono PCM WAV bytes."""
    pcm = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
    pcm = (pcm * 32767.0).astype("<i2")

    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sample_rate)
        out.writeframes(pcm.tobytes())
    return buf.getvalue()


def synthesize(text, voice=None):
    """
    Return WAV bytes for `text`, or None if TTS is unavailable.

    Results are cached to disk keyed by (voice + speed + text), so the demo
    lines and the repeated size recommendations are generated once and are
    instant every time after that.
    """
    if not text:
        return None

    text = _speakable(text)
    if not text:
        return None

    voice = voice or getattr(settings, "KOKORO_VOICE", "af_heart")
    speed = float(getattr(settings, "KOKORO_SPEED", 1.0))

    fingerprint = hashlib.md5(
        f"{voice}|{speed}|{text}".encode("utf-8")
    ).hexdigest()
    cached = CACHE_DIR / f"{fingerprint}.wav"
    if cached.exists():
        return cached.read_bytes()

    model = _get_model()
    if model is None:
        return None

    try:
        samples, sample_rate = model.create(
            text, voice=voice, speed=speed, lang=_lang_for(voice)
        )
    except Exception:
        # Unknown voice name, phonemiser failure, etc.
        return None

    if samples is None or len(samples) == 0:
        return None

    audio = _to_wav(samples, sample_rate)

    try:
        CACHE_DIR.mkdir(exist_ok=True)
        cached.write_bytes(audio)
    except OSError:
        pass  # cache is a nicety, not required

    return audio


def warm_up():
    """
    Load the model in the background at server start so the first customer
    doesn't pay the load time. Safe to call more than once.
    """
    if not is_enabled():
        return
    threading.Thread(target=_get_model, daemon=True).start()
