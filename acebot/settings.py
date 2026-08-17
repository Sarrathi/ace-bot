"""
Django settings for ACE BOT.
AI Chatbot for Customer Support in the Fashion E-Commerce Industry
Sarrathi A/L Gunasekar - BIT20230901009
"""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-key-change-before-submission")
DEBUG = os.getenv("DEBUG", "True") == "True"
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "store",
    "chatbot",
    "manage_panel",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "acebot.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "chatbot.context.tts",
                "store.context.site",
            ],
        },
    },
]

WSGI_APPLICATION = "acebot.wsgi.application"

# ---------------------------------------------------------------------------
# DATABASE
# ---------------------------------------------------------------------------
# Set DB_ENGINE=mysql in your .env to use XAMPP's MySQL.
# Leave it unset and it falls back to SQLite, which needs zero setup --
# useful for getting started before you wire up XAMPP.
# ---------------------------------------------------------------------------
if os.getenv("DB_ENGINE") == "mysql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.getenv("DB_NAME", "acebot"),
            "USER": os.getenv("DB_USER", "root"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "127.0.0.1"),
            "PORT": os.getenv("DB_PORT", "3306"),
            "OPTIONS": {"charset": "utf8mb4"},
        }
    }
else:
    # SQLite. By default the file lives next to the project, but a project
    # folder inside OneDrive is a bad home for a database -- OneDrive tries to
    # upload the file while Django is writing to it, which causes "database is
    # locked" errors and, rarely, corruption.
    #
    # Set SQLITE_DIR in .env to somewhere OUTSIDE OneDrive (e.g. C:\acebot_data)
    # and the database lives there instead. Everything else is unchanged.
    _sqlite_dir = os.getenv("SQLITE_DIR", "").strip()
    if _sqlite_dir:
        _dir = Path(_sqlite_dir)
        _dir.mkdir(parents=True, exist_ok=True)
        _sqlite_path = _dir / "db.sqlite3"
    else:
        _sqlite_path = BASE_DIR / "db.sqlite3"

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": _sqlite_path,
            "OPTIONS": {
                # Wait rather than fail instantly if something else holds the
                # file -- matters during multi-user testing.
                "timeout": 20,
                "init_command": "PRAGMA journal_mode=WAL;",
            },
        }
    }

# Two rules, both stated on the form and both checkable while typing.
#
# Django's default set also includes CommonPasswordValidator (a 20,000-word
# blocklist) and UserAttributeSimilarityValidator. Both were removed here
# deliberately: they reject a password AFTER submission for a reason the form
# never warned about, so the rules a user is shown were not the rules being
# enforced. In usability terms that is a hidden constraint, and it is the most
# common reason people abandon a sign-up form.
#
# This is a prototype trade-off. A production store would keep the blocklist
# and pair it with a live strength meter, rather than dropping the check.
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kuala_Lumpur"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Uploaded product photos live here (admin -> Product -> Image)
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Customers sign in with their email address. The custom backend also accepts
# a username, so the seeded demo accounts and anything created before the
# switch keep working. ModelBackend stays as a fallback for the admin site.
AUTHENTICATION_BACKENDS = [
    "store.auth.EmailOrUsernameBackend",
    "django.contrib.auth.backends.ModelBackend",
]

LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"

# "Remember me" on the login page extends the session to this long. Unticked,
# store.views.AceLoginView drops it to a browser-session cookie instead.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14      # two weeks

# ---------------------------------------------------------------------------
# EMAIL (password reset)
# ---------------------------------------------------------------------------
# Fill EMAIL_HOST_USER and EMAIL_HOST_PASSWORD in .env and real email is sent.
# Leave them blank and the message is printed into the START SERVER window
# instead, which is enough to demo the flow without any mail account at all.
# See "HOW TO RUN.md" for the Gmail app-password steps.
EMAIL_HOST = os.getenv("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True") == "True"
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "").strip()

# Google shows app passwords as four spaced groups ("abcd efgh ijkl mnop").
# Pasted verbatim the spaces are part of the string and authentication fails
# with a confusing "username and password not accepted", so strip them.
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "").replace(" ", "")

EMAIL_IS_CONSOLE = not (EMAIL_HOST_USER and EMAIL_HOST_PASSWORD)
EMAIL_BACKEND = (
    "django.core.mail.backends.console.EmailBackend" if EMAIL_IS_CONSOLE
    else "django.core.mail.backends.smtp.EmailBackend"
)

# Gmail rewrites the sender to the authenticated account anyway, so matching
# it here avoids the "on behalf of" note some clients show.
DEFAULT_FROM_EMAIL = os.getenv(
    "DEFAULT_FROM_EMAIL",
    f"DRAPE <{EMAIL_HOST_USER}>" if EMAIL_HOST_USER
    else "DRAPE <no-reply@drape.test>",
)
EMAIL_TIMEOUT = 20

# ---------------------------------------------------------------------------
# CHATBOT / LLM
# ---------------------------------------------------------------------------
# LLM_PROVIDER picks the engine: "claude", "gemini" or "deepseek".
# Leave every key blank and the bot runs in offline keyword mode.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini")

# LANGUAGE BEHAVIOUR
#   "english" -> understands any language, always answers in English.
#                Matches the English-only scope in the approved proposal.
#   "mirror"  -> answers in whatever language the customer wrote in
#                (Malay, Tamil, Mandarin, etc). Exceeds the stated scope --
#                declare it as an enhancement if you turn it on.
BOT_LANGUAGE_MODE = os.getenv("BOT_LANGUAGE_MODE", "english")

# Claude -- console.anthropic.com  (paid, but very cheap on Haiku)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5-20251001")

# Gemini -- free key at https://aistudio.google.com/apikey (no card needed)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

# ---------------------------------------------------------------------------
# TEXT-TO-SPEECH (voice replies)
# ---------------------------------------------------------------------------
# Kokoro-82M -- an open-weight neural TTS model that runs locally. No API key,
# no account, no billing, no network call. Run the download script once to
# fetch the two model files (see "KOKORO VOICE SETUP.md"); until they exist
# the bot replies in text only.
KOKORO_DIR = Path(os.getenv("KOKORO_DIR", BASE_DIR / "models" / "kokoro"))

# Which model file to load. Do NOT assume the quantised int8 build is faster:
# it only wins on a CPU with VNNI instructions, and is markedly slower without
# them. Measure it -- python manage.py voice_speed --compare
KOKORO_MODEL_PATH = KOKORO_DIR / os.getenv("KOKORO_MODEL_FILE", "kokoro-v1.0.onnx")
KOKORO_VOICES_PATH = KOKORO_DIR / "voices-v1.0.bin"

# ACE BOT speaks with ONE voice -- the store's voice, not a user preference,
# so there is no picker in the UI. "af_heart" is Kokoro's highest-graded
# voice. An operator can change it here; customers cannot.
KOKORO_VOICE = os.getenv("KOKORO_VOICE", "af_heart")

# Playback rate. 1.0 is natural; 0.9 is a little more deliberate, which some
# users prefer for spoken instructions.
KOKORO_SPEED = float(os.getenv("KOKORO_SPEED", "1.0"))

# CPU threads for speech generation. 0 = choose automatically. The right
# number is machine-specific and not always the core count, so measure it:
#     python manage.py voice_speed --compare
KOKORO_THREADS = int(os.getenv("KOKORO_THREADS", "0"))
