import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"

_DEV_SECRET_KEY = "dev-insecure-budingu-secret-change-in-production"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", _DEV_SECRET_KEY)
if not DEBUG and (
    not SECRET_KEY
    or SECRET_KEY == _DEV_SECRET_KEY
    or SECRET_KEY.startswith("replace-with-")
    or len(SECRET_KEY) < 32
):
    raise ImproperlyConfigured(
        "Production mode (DJANGO_DEBUG=0) requires a strong DJANGO_SECRET_KEY (>= 32 chars)."
    )

_env_hosts = os.environ.get("DJANGO_ALLOWED_HOSTS")
if _env_hosts:
    ALLOWED_HOSTS = [h.strip() for h in _env_hosts.split(",") if h.strip()]
elif DEBUG:
    ALLOWED_HOSTS = ["*"]
else:
    ALLOWED_HOSTS = ["127.0.0.1", "localhost", "budingu.com", "www.budingu.com"]

CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "DJANGO_CSRF_TRUSTED_ORIGINS", "https://budingu.com,https://www.budingu.com"
    ).split(",")
    if o.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django_htmx",
    "core.apps.CoreConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
]

ROOT_URLCONF = "config.urls"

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
                "core.context_processors.site_sidebar",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("SQLITE_PATH", str(BASE_DIR / "db.sqlite3")),
        "OPTIONS": {
            "timeout": 20,
        },
    }
}

AUTH_USER_MODEL = "core.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "home"

# Community rhythm, trust ladder (L0-L3), sandbox & invite economy settings
NEW_MEMBER_SILENT_HOURS = int(os.environ.get("NEW_MEMBER_SILENT_HOURS", "0"))
SANDBOX_RETENTION_HOURS = int(os.environ.get("SANDBOX_RETENTION_HOURS", "24"))
MAPLE_SEASON = os.environ.get("MAPLE_SEASON", "").strip().lower()
POST_MIN_BODY_CHARS = int(os.environ.get("POST_MIN_BODY_CHARS", "30"))
POST_DAILY_LIMIT = int(os.environ.get("POST_DAILY_LIMIT", "1"))
EDIT_WINDOW_MINUTES = int(os.environ.get("EDIT_WINDOW_MINUTES", "15"))
TREE_MIN_ARCHIVE_DAYS = int(os.environ.get("TREE_MIN_ARCHIVE_DAYS", "7"))
TREE_WATER_DAILY_LIMIT = int(os.environ.get("TREE_WATER_DAILY_LIMIT", "10"))

L2_SETTLED_DAYS = int(os.environ.get("L2_SETTLED_DAYS", "10"))
L2_UNIQUE_THANKERS = int(os.environ.get("L2_UNIQUE_THANKERS", "5"))
L2_INVITE_CAP = int(os.environ.get("L2_INVITE_CAP", "1"))
PLAYER_L2_ADOPTED_FEEDBACK = int(os.environ.get("PLAYER_L2_ADOPTED_FEEDBACK", "5"))

L3_SETTLED_DAYS = int(os.environ.get("L3_SETTLED_DAYS", "30"))
L3_MIN_THANKS = int(os.environ.get("L3_MIN_THANKS", "30"))
L3_UNIQUE_THANKERS = int(os.environ.get("L3_UNIQUE_THANKERS", "10"))
L3_INVITE_CAP = int(os.environ.get("L3_INVITE_CAP", "1"))
PLAYER_L3_ADOPTED_FEEDBACK = int(os.environ.get("PLAYER_L3_ADOPTED_FEEDBACK", "15"))

L4_MIN_INVITED_L3 = int(os.environ.get("L4_MIN_INVITED_L3", "10"))
L4_INVITE_CAP = int(os.environ.get("L4_INVITE_CAP", "3"))

L5_MIN_INVITED_L3 = int(os.environ.get("L5_MIN_INVITED_L3", "100"))
L5_INVITE_CAP = int(os.environ.get("L5_INVITE_CAP", "10"))

ACTIVE_MEMBER_SETTLED_DAYS = int(os.environ.get("ACTIVE_MEMBER_SETTLED_DAYS", "7"))
ACTIVE_MEMBER_MIN_DAYS = int(os.environ.get("ACTIVE_MEMBER_MIN_DAYS", "3"))
ACTIVE_MEMBER_MIN_THANKS_GIVEN = int(os.environ.get("ACTIVE_MEMBER_MIN_THANKS_GIVEN", "3"))
INVITE_FALLBACK_REFILL_DAYS = int(os.environ.get("INVITE_FALLBACK_REFILL_DAYS", "15"))

COMMENT_RATE_PER_MINUTE = int(os.environ.get("COMMENT_RATE_PER_MINUTE", "2"))
COMMENT_RATE_PER_HOUR = int(os.environ.get("COMMENT_RATE_PER_HOUR", "20"))

INVITE_EXPIRE_HOURS = int(os.environ.get("INVITE_EXPIRE_HOURS", "24"))
KNOCK_INVITE_EXPIRE_HOURS = int(os.environ.get("KNOCK_INVITE_EXPIRE_HOURS", "72"))
FOUNDER_DEFAULT_INVITE_QUOTA = int(os.environ.get("FOUNDER_DEFAULT_INVITE_QUOTA", "100"))
INVITE_LIABILITY_WINDOW_DAYS = int(os.environ.get("INVITE_LIABILITY_WINDOW_DAYS", "30"))
INVITE_COOLDOWN_FREEZE_DAYS = int(os.environ.get("INVITE_COOLDOWN_FREEZE_DAYS", "30"))
KNOCK_COOLDOWN_DAYS = int(os.environ.get("KNOCK_COOLDOWN_DAYS", "30"))
KNOCK_EMAIL_COOLDOWN_LIMIT = int(os.environ.get("KNOCK_EMAIL_COOLDOWN_LIMIT", "2"))
KNOCK_IP_DAILY_LIMIT = int(os.environ.get("KNOCK_IP_DAILY_LIMIT", "2"))
KNOCK_MIN_SUBMIT_SECONDS = int(os.environ.get("KNOCK_MIN_SUBMIT_SECONDS", "4"))
# Invite-only by default (both Creators and Players require an invite code,
# unless the player earned a Trap Pony Legend Pass by hitting the daily optimal).
OPEN_REGISTRATION = os.environ.get("OPEN_REGISTRATION", "0") == "1"
KNOCK_OPEN = os.environ.get("KNOCK_OPEN", "1") == "1"
TRUST_CLOUDFLARE_HEADERS = os.environ.get("TRUST_CLOUDFLARE_HEADERS", "0" if DEBUG else "1") == "1"
TURNSTILE_SITE_KEY = os.environ.get("TURNSTILE_SITE_KEY", "").strip()
TURNSTILE_SECRET_KEY = os.environ.get("TURNSTILE_SECRET_KEY", "").strip()

# Transactional email via Resend HTTPS API (falls back to console in local dev)
SITE_BASE_URL = os.environ.get("SITE_BASE_URL", "https://budingu.com").rstrip("/")
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "布丁谷 <bud@budingu.com>").strip()
EMAIL_REPLY_TO = os.environ.get("EMAIL_REPLY_TO", "").strip()
KNOCK_NOTIFY_EMAIL = os.environ.get("KNOCK_NOTIFY_EMAIL", "ibnf@qq.com").strip()
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "10"))
EMAIL_BACKEND = (
    "core.email_backend.ResendEmailBackend"
    if RESEND_API_KEY
    else "django.core.mail.backends.console.EmailBackend"
)

FLAG_PENALTY_THRESHOLD = int(os.environ.get("FLAG_PENALTY_THRESHOLD", "2"))
FLAG_HIDE_THRESHOLD = int(os.environ.get("FLAG_HIDE_THRESHOLD", "3"))

# Security hardening when DEBUG=0
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "SAMEORIGIN"
