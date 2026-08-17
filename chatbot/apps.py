import sys

from django.apps import AppConfig


class ChatbotConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'chatbot'

    def ready(self):
        """
        Start loading the Kokoro voice model in a background thread as soon as
        the server boots, so the first customer doesn't wait ~5s for it. Only
        under runserver -- management commands like migrate don't need voice.
        """
        if "runserver" not in sys.argv:
            return
        try:
            from .tts import warm_up
            warm_up()
        except Exception:
            pass  # never let voice setup stop the server from starting
