"""
Site-wide template context.

Exposes whether email is really being sent, so the password-reset pages can
show the "copy the link from the server window" note only when that is
actually what is happening -- rather than telling someone with working SMTP
to go and read a terminal.
"""

from django.conf import settings


def site(request):
    return {
        "email_is_console": getattr(settings, "EMAIL_IS_CONSOLE", True),
    }
