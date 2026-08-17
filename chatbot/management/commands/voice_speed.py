"""
Measure whether this machine can generate speech faster than it plays.

    python manage.py voice_speed

The ratio it prints is generation time divided by the duration of the audio
produced. Below 1.0 the generator stays ahead of the speaker and the reply is
continuous; above 1.0 playback catches up and there is a pause at every chunk
boundary. That is a property of the CPU, not of any setting, which is why it
is worth measuring before trying to tune anything.
"""

import os
import time

from django.conf import settings
from django.core.management.base import BaseCommand

from chatbot import tts

SAMPLES = [
    ("short (55 chars)",
     "We have got two promotions running right now for you."),
    ("medium (165 chars)",
     "Raya Sale, code RAYA15, gives you fifteen percent off everything "
     "until the twenty fourth of August. First Order gives ten percent "
     "off your first order."),
    ("long (300 chars)",
     "Perfect for a wedding. Here are some formal pieces. Black Evening "
     "Gown, 289 ringgit, in satin crepe. Corset Midi Skirt Set, 229 "
     "ringgit, in cotton sateen. Calvin Klein Heels, 429 ringgit, in "
     "patent leather. Blue Structured Handbag, 259 ringgit, in Saffiano "
     "leather. Would you like a complete outfit?"),
]

SPOKEN_CHARS_PER_SECOND = 15.0   # rough English speaking rate, for a sanity check


def _build(model_path, threads):
    """A Kokoro instance on a specific model file with a specific thread count."""
    import onnxruntime as ort
    from kokoro_onnx import Kokoro

    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1

    session = ort.InferenceSession(
        str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
    )
    return Kokoro.from_session(session, str(settings.KOKORO_VOICES_PATH))


class Command(BaseCommand):
    help = "Measure Kokoro generation speed against real-time playback."

    def add_arguments(self, parser):
        parser.add_argument(
            "--compare", action="store_true",
            help="Try every installed model file at several thread counts "
                 "and report which combination is fastest.",
        )

    def handle(self, *args, **options):
        out = self.stdout
        if options.get("compare"):
            return self.compare()

        if not tts.is_enabled():
            out.write(self.style.ERROR(
                "\n  Voice model not installed. "
                "Run '6 - DOWNLOAD VOICE MODEL.bat' first.\n"
            ))
            return

        model_name = os.path.basename(str(settings.KOKORO_MODEL_PATH))
        out.write("")
        out.write(f"  model  : {model_name}")
        out.write(f"  cores  : {os.cpu_count()} logical")
        out.write(f"  speed  : {getattr(settings, 'KOKORO_SPEED', 1.0)}")
        out.write("")

        started = time.perf_counter()
        model = tts._get_model()
        out.write(f"  model load: {time.perf_counter() - started:.1f}s")
        out.write("")

        if model is None:
            out.write(self.style.ERROR(
                "  Model failed to load. See KOKORO VOICE SETUP.md\n"
            ))
            return

        voice = getattr(settings, "KOKORO_VOICE", "af_heart")
        speed = float(getattr(settings, "KOKORO_SPEED", 1.0))

        ratios = []
        for label, text in SAMPLES:
            # Call the model directly rather than tts.synthesize(). synthesize
            # caches to disk, so a second run would report a ratio of roughly
            # zero -- and salting the text to defeat that cache would make the
            # model READ THE SALT ALOUD, inflating both numbers. Going
            # straight to the model measures generation and nothing else.
            spoken = tts._speakable(text)

            started = time.perf_counter()
            samples, rate = model.create(
                spoken, voice=voice, speed=speed, lang=tts._lang_for(voice)
            )
            generate = time.perf_counter() - started

            if samples is None or not len(samples):
                out.write(f"  {label:20} FAILED")
                continue

            playback = len(samples) / float(rate)
            ratio = generate / playback if playback else 0
            ratios.append(ratio)

            # Sanity check: if the audio is far longer than the text could
            # plausibly take to say, the measurement itself is wrong.
            expected = len(spoken) / SPOKEN_CHARS_PER_SECOND
            odd = "  <- audio length looks wrong" if playback > expected * 2 else ""

            verdict = "ok" if ratio < 0.9 else "too slow"
            style = self.style.SUCCESS if ratio < 0.9 else self.style.WARNING
            out.write(style(
                f"  {label:20} generate {generate:5.2f}s   "
                f"speech {playback:5.2f}s   ratio {ratio:.2f}x  {verdict}{odd}"
            ))

        if not ratios:
            return

        average = sum(ratios) / len(ratios)
        out.write("")
        out.write(f"  AVERAGE RATIO: {average:.2f}x")
        out.write("")

        if average < 0.9:
            out.write(self.style.SUCCESS(
                "  Generation keeps ahead of playback. Speech should be\n"
                "  continuous. If you still hear gaps, hard-refresh the page\n"
                "  (Ctrl+Shift+R) so the browser picks up the current script.\n"
            ))
        else:
            out.write(self.style.WARNING(
                "  Generation is slower than real time, so playback catches\n"
                "  up and pauses between chunks.\n"
            ))
            out.write(
                "  Before accepting that, run the comparison -- it tries the\n"
                "  other model file and several thread counts:\n\n"
                "      python manage.py voice_speed --compare\n"
            )

    # ------------------------------------------------------------------
    def compare(self):
        """
        Try every installed model at several thread counts.

        Worth doing rather than assuming: an int8 model is only faster on a
        CPU with VNNI instructions. Without them the quantised matmuls are
        emulated and int8 can be SLOWER than the full-precision model, which
        is the opposite of the usual advice.
        """
        out = self.stdout
        folder = settings.KOKORO_DIR
        models = sorted(p for p in folder.glob("*.onnx"))
        if not models:
            out.write(self.style.ERROR(f"\n  No .onnx models in {folder}\n"))
            return

        cores = os.cpu_count() or 4
        thread_options = sorted({2, 4, cores // 2, cores} - {0})
        voice = getattr(settings, "KOKORO_VOICE", "af_heart")
        speed = float(getattr(settings, "KOKORO_SPEED", 1.0))
        label, text = SAMPLES[1]
        spoken = tts._speakable(text)

        out.write(f"\n  {cores} logical cores. Testing on: {label}\n")
        out.write(f"  {'model':28}{'threads':>9}{'generate':>11}{'ratio':>9}")
        out.write("  " + "-" * 57)

        results = []
        for path in models:
            for threads in thread_options:
                try:
                    model = _build(path, threads)
                    model.create(spoken[:40], voice=voice, speed=speed,
                                 lang=tts._lang_for(voice))          # warm up
                    started = time.perf_counter()
                    samples, rate = model.create(
                        spoken, voice=voice, speed=speed,
                        lang=tts._lang_for(voice)
                    )
                    generate = time.perf_counter() - started
                    ratio = generate / (len(samples) / float(rate))
                    results.append((ratio, path.name, threads, generate))
                    style = self.style.SUCCESS if ratio < 0.9 else self.style.WARNING
                    out.write(style(
                        f"  {path.name:28}{threads:>9}"
                        f"{generate:>10.2f}s{ratio:>8.2f}x"
                    ))
                except Exception as exc:
                    out.write(f"  {path.name:28}{threads:>9}   failed: "
                              f"{type(exc).__name__}")
                finally:
                    model = None

        if not results:
            return

        results.sort()
        best_ratio, best_model, best_threads, _ = results[0]
        out.write("")
        out.write(self.style.SUCCESS(
            f"  FASTEST: {best_model} with {best_threads} threads "
            f"({best_ratio:.2f}x)"
        ))
        out.write("")
        out.write("  Put this in .env, then restart the server:\n")
        out.write(f"      KOKORO_MODEL_FILE={best_model}")
        out.write(f"      KOKORO_THREADS={best_threads}")
        out.write("")
        if best_ratio >= 0.9:
            out.write(self.style.WARNING(
                "  Even the best combination is slower than real time, so\n"
                "  gaps between sentences are a limit of this CPU. Shorter\n"
                "  bot replies or text-only are the remaining options.\n"
            ))
