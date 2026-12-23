import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR.parent / ".env")

SECRET_KEY = os.environ["SECRET_KEY"]
if SECRET_KEY == "your-secret-key-here":
    raise ImproperlyConfigured("Set SECRET_KEY in .env; the example value is public.")

DEBUG = os.getenv("DEBUG", "False") == "True"

_onion_host = os.getenv("ONION_HOST", "")

ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
if _onion_host:
    ALLOWED_HOSTS.append(_onion_host)

# ── Applications ───────────────────────────────────────────────────────────────
INSTALLED_APPS = [
    "daphne",
    "channels",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "chat",
    "rest_framework",
    "rest_framework.authtoken",
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "user": "60/minute",
    },
}

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "djchat.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "djchat.wsgi.application"
ASGI_APPLICATION = "djchat.asgi.application"

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    }
}

# ── Cache ──────────────────────────────────────────────────────────────────────
# Rate-limit counters get a separate, large store so they can't be evicted by
# flooding. In-memory is enough: the app runs as a single process.
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "ratelimit": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "ratelimit",
        "OPTIONS": {"MAX_ENTRIES": 100_000},
    },
}

# ── Database ───────────────────────────────────────────────────────────────────
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
        },
    }
}

# ── Password validation ────────────────────────────────────────────────────────
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ── Internationalisation ───────────────────────────────────────────────────────
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_L10N = True
USE_TZ = True

# ── Static / media ─────────────────────────────────────────────────────────────
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# ── CSRF ───────────────────────────────────────────────────────────────────────
CSRF_TRUSTED_ORIGINS = ["http://127.0.0.1", "http://localhost"]
if _onion_host:
    CSRF_TRUSTED_ORIGINS.append(f"http://{_onion_host}")

# ── Session & cookie security ──────────────────────────────────────────────────
# Tor provides transport encryption, so Secure flag is intentionally False.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Strict"
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_HTTPONLY = False  # must stay readable by JS for AJAX uploads
CSRF_COOKIE_SAMESITE = "Strict"

# ── Security headers (via Django's SecurityMiddleware) ─────────────────────────
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True  # legacy IE header, harmless elsewhere
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
# Everything comes from this site; scripts only from files, never inline. This also
# keeps the browser from contacting other hosts if a message ever injects markup.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    "img-src": [CSP.SELF, "blob:", "data:"],  # previews before an upload
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],
    "connect-src": [CSP.SELF, "ws://127.0.0.1:*", "ws://localhost:*"],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}
if _onion_host:
    SECURE_CSP["connect-src"].append(f"ws://{_onion_host}")

# ── Chat image settings ────────────────────────────────────────────────────────
CHAT_IMAGE_MAX_BYTES = 5 * 1024 * 1024  # 5 MB raw upload limit
CHAT_IMAGE_MAX_PIXELS = 40_000_000  # 40 MP — blocks decompression bombs
CHAT_IMAGE_EXPIRY_SECONDS = 43200  # 12 hours
CHAT_IMAGE_MAX_PER_USER = 25  # fallback default when a tier key is missing
CHAT_IMAGE_MAX_PER_USER_BY_TIER = {
    "bronze": 5,
    "silver": 25,
    "gold": 50,
    "platinum": 100,
}
CHAT_MESSAGE_EXPIRY_SECONDS = 86400  # 24 hours

# ── Avatars & tiers ────────────────────────────────────────────────────────────
AVATAR_SIZE_PX = 128
AVATAR_MAX_BYTES = 5 * 1024 * 1024
AVATAR_MAX_FRAMES = 200  # animated avatars; every frame is decoded and re-encoded

ROOM_PASSWORD_MIN_LENGTH = 8  # new rooms only

ROOM_CREATION_LIMITS = {"bronze": 1, "silver": 5, "gold": 15, "platinum": None}
ROOM_PURGE_AFTER_DEACTIVATION_DAYS = 5

CRYPTO_ADDRESSES = {"btc": "PUT-BTC-ADDRESS-HERE", "eth": "PUT-ETH-ADDRESS-HERE"}
UPGRADE_TIERS = {
    "silver": {"label": "Silver", "btc": "0.0010", "eth": "0.02"},
    "gold": {"label": "Gold", "btc": "0.0025", "eth": "0.06"},
    "platinum": {"label": "Platinum", "btc": "0.0080", "eth": "0.16"},
}

# ── Friend system ──────────────────────────────────────────────────────────────
FRIEND_REQUEST_EXPIRY_SECONDS = 5 * 60  # 5 minutes
DM_MESSAGE_EXPIRY_SECONDS = 48 * 3600  # 48 hours

# ── Misc ───────────────────────────────────────────────────────────────────────
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"

ADMIN_URL = os.getenv("ADMIN_URL", "admin")
