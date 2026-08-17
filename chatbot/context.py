"""
Template context processor -- tells every page whether the local Kokoro voice
is available, so the chat widget knows whether to request spoken replies.

ACE BOT speaks with one fixed voice: "af_heart", the highest-graded voice in
Kokoro. A single consistent voice is the right choice for a support assistant
-- it is the store's voice, not a user preference -- so there is no picker.
The voice can still be changed by an operator via KOKORO_VOICE in .env.
"""

from .tts import is_enabled


def tts(request):
    return {"ace_tts_enabled": is_enabled()}
