# Getting a human voice (Kokoro, runs locally)

The browser's built-in voices are robotic. Kokoro is an open-weight neural TTS
model that runs on your own machine and sounds close to a real person.

**No API key. No account. No billing. No card.** Nothing to sign up for, and
nothing to renew before your demo.

---

## Setup

**1.** Double-click **`6 - DOWNLOAD VOICE MODEL.bat`**

**2.** Wait. It downloads two files into `models\kokoro\`:

| File | Size |
|---|---|
| `kokoro-v1.0.onnx` | ~310 MB |
| `voices-v1.0.bin` | ~27 MB |

**3.** Restart the server (`2 - START SERVER.bat`).

That's it. Refresh the page, open ACE BOT, ask something — the reply is spoken
in a natural neural voice.

If you set the project up before this change, run `1 - SETUP (run once).bat`
again first so `kokoro-onnx` gets installed.

---

## The voice

ACE BOT speaks with one fixed voice: **`af_heart`**, the highest-graded voice
in Kokoro. There is deliberately no picker in the chat window — this is the
store's voice, the same way a shop has one receptionist, not a setting each
customer fiddles with. It also keeps your user-testing results clean: every
participant hears the same voice, so satisfaction scores aren't confounded by
voice choice. Worth one line in Chapter 3.

An operator can change it in `.env` if needed:

```
KOKORO_VOICE=af_heart
KOKORO_SPEED=1.0
```

`KOKORO_SPEED` controls the rate — `1.0` is natural, `0.9` slower and more
deliberate. Other good female voices are `af_bella`, `af_nicole`, `af_sarah`,
`bf_emma` (UK). Full list, including male and non-English voices:
https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md

---

## Making it sound less robotic

Two things were done beyond just picking a good model, and both are more
interesting for your report than the model choice itself.

**1. The bot writes for the ear, not the screen.** The system prompt in
`chatbot/engine.py` forbids brackets, markdown and multi-product paragraphs,
and requires a numbered list when several products are shown. "Black Evening
Gown (RM289, satin crepe) or Corset Midi Skirt Set (RM229, cotton sateen)"
reads as a flat monotone; "1. Black Evening Gown, RM289, in satin crepe."
gives the model a sentence it can actually intone.

**2. Text is normalised before synthesis.** `_speakable()` in `chatbot/tts.py`
rewrites display text into spoken text:

| Written | Spoken |
|---|---|
| `RM289.00` | "289 ringgit" |
| `RM229.50` | "229 ringgit 50 sen" |
| `(satin crepe)` | ", satin crepe," |
| `71cm` | "71 centimetres" |
| line break | full stop, so list items don't run together |

**One oddity worth explaining if an examiner spots it.** In `chatbot/tts.py`
the word ringgit is deliberately misspelled as `ringghit`. The phonemiser
(espeak-ng) reads the correct spelling as /ɹˈɪŋdʒɪt/ — a soft *g*, rhyming
with "ridge" — which is wrong for Malaysian currency. `ringghit` phonemises to
/ɹˈɪŋɡɪt/, the correct hard *g*. The string only ever reaches the speech
model, never the screen, so users never see it. This is a normal technique
in TTS work: writing to the phonemiser rather than to the reader.

Without this, the model spells "RM" out letter by letter and races through
bracketed asides in one breath. The same model reading un-normalised text
sounds clearly more synthetic — a difference you can demonstrate live in a
viva, which makes it a strong thing to have built.

---

## Why the voice starts almost immediately

Kokoro takes roughly a second per sentence to generate. Synthesising a whole
four-line reply before playing anything would leave the customer in silence
for several seconds, which is exactly what makes a voice assistant feel slow.

So `static/js/chatbot.js` splits the reply into chunks, plays chunk 1 as soon
as it arrives, and generates chunk 2 while chunk 1 is still being spoken.
Because a chunk takes longer to *say* than to *generate*, playback stays ahead
of synthesis and the speech runs without gaps.

**Chunk sizes ramp up: 70, then 150, then 240 characters.** The opening chunk
is deliberately tiny so sound reaches the speakers as fast as possible. Once
audio is playing there are several seconds of cover, so later chunks can be
longer — fewer requests, and more context for the model to intone naturally.

Chunks break on line and sentence boundaries only, never mid-sentence. A
numbered list item is treated as one indivisible unit: splitting "1." from
"Black Evening Gown" would make the bot say "one", pause, then name the
product, which sounds broken.

Time-to-first-word drops from about four seconds to well under one. Total
time is roughly unchanged — but time-to-first-word is the number a user
actually perceives, and that distinction is a good point for Chapter 4.

Three supporting measures:

- The model loads in a background thread at server startup
  (`chatbot/apps.py`), so the first customer doesn't pay the ~5s load cost.
- The ONNX Runtime session is built with full graph optimisation and a thread
  count capped to the physical cores. Oversubscribing the CPU makes short
  utterances *slower*, because threads contend rather than work — and our
  utterances are deliberately short.
- Every chunk is cached to disk, so repeated phrases are instant.

### If the speech breaks up between sentences

Run **`7 - TEST VOICE SPEED.bat`** (with the server stopped). It tries every
model you have downloaded at several thread counts and prints the winner,
which you paste into `.env`.

**Measure, don't assume.** The usual advice is that the quantised `int8` model
is 2-3x faster. That is only true on a CPU with VNNI instructions. Without
them ONNX Runtime emulates the quantised maths and int8 comes out *slower*.
On the machine this was built on:

| Model | Threads | Ratio |
|---|---|---|
| `kokoro-v1.0.int8.onnx` | 16 | 1.20x — playback catches up, gaps |
| `kokoro-v1.0.onnx` | 16 | **0.36x** — generation stays well ahead |

The full-precision model was **2.6x faster** than the "fast" one. So the
setting that matters is whatever the test reports, not what the internet says.

The ratio is generation time divided by the length of audio produced. Below
about 0.9 the generator stays ahead of the speaker and the reply plays
continuously; above 1.0 playback catches up and pauses at every chunk. If the
best combination is still above 1.0, that is a limit of the CPU — the
remaining options are shorter bot replies or leaving voice off.

---

## If it doesn't work

Open the voice dropdown in the chat. A **"Kokoro"** badge next to it means the
model loaded. No badge means the model files weren't found.

Check in this order:

1. **Do both files exist** in `models\kokoro\`? A failed download can leave a
   file that's far too small — `kokoro-v1.0.onnx` must be ~310 MB.
2. **Is `kokoro-onnx` installed?** Run `1 - SETUP (run once).bat` again.
3. **Did you restart the server?** The model is loaded at startup.

To test synthesis directly, activate the venv and run:

```
python manage.py shell -c "from chatbot.tts import synthesize; print(len(synthesize('testing') or b''))"
```

A number in the tens of thousands means it works. `0` means it didn't.

**Note on the first reply:** the model takes a few seconds to load into memory.
The server starts loading it in the background at startup, so by the time you
open the chat it's usually ready. Generation itself is ~1–3 seconds per reply
on a typical laptop CPU, and repeated phrases are served instantly from cache.

---

## For your report

Text-to-speech is objective 3 of your proposal, so this satisfies it directly.
Your proposal named Google Cloud TTS — you should state the change and justify
it, which is a stronger answer than silently substituting. Points worth making
in Chapter 3:

- **Local inference over a cloud API.** A cloud TTS provider would introduce a
  third-party runtime dependency, a per-character cost, a credential to
  protect, and a network round-trip on every reply. Running Kokoro-82M locally
  through ONNX Runtime removes all four. The trade-off is a one-time 350 MB
  model download and ~1–3s of CPU per reply.

- **Licensing.** Kokoro-82M is Apache 2.0 and the `kokoro-onnx` runtime is MIT,
  so the model can be redistributed with the project. A cloud API key cannot,
  which matters for a submitted artefact that an examiner must be able to run.

- **Caching.** Audio is cached to disk keyed by `(voice + speed + text)`, so
  repeated phrases — the demo lines, the size recommendations — are generated
  once and are instant thereafter. A simple, measurable optimisation.

- **Privacy.** No customer message text leaves the machine during synthesis.
  Worth a line in your ethics or limitations section, since a cloud TTS
  provider would necessarily receive every spoken reply.

- **Degradation.** If the model files are absent the `/chat/tts/` endpoint
  returns 503 and the widget stays silent; replies still appear as text, so
  loss of voice degrades the experience rather than breaking the system.

- **Honest limitation.** Synthesis latency is CPU-bound and scales with reply
  length, unlike a cloud API which is roughly constant. On low-spec hardware a
  long reply can take several seconds. State this rather than hide it.
