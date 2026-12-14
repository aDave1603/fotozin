"""
Django settings for FotoZin multi-tenant SaaS platform.

Supports SQLite for local development and PostgreSQL in production via DATABASE_URL.
"""

from datetime import timedelta
import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured
import dj_database_url
from dotenv import load_dotenv
from corsheaders.defaults import default_headers

BASE_DIR = Path(__file__).resolve().parent.parent

# `.env.example` is a template; runtime configuration is loaded from `.env`.
load_dotenv(BASE_DIR / ".env")

DEBUG = os.getenv("DJANGO_DEBUG", "False").lower() in ("true", "1", "yes")
# Environment configuration
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is disabled."
        )
    SECRET_KEY = "development-only-secret-key-do-not-use-in-production"

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party apps
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    # Local FotoZin apps
    "common",
    "accounts",
    "subscriptions",
    "events",
    "galleries",
    "ai_processing",
    "analytics",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "fotozin_core.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "fotozin_core.wsgi.application"
ASGI_APPLICATION = "fotozin_core.asgi.application"

# Database configuration: SQLite locally, PostgreSQL when DATABASE_URL is provided.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=600,
            conn_health_checks=True,
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
            "OPTIONS": {
                "timeout": 30,
                "transaction_mode": "IMMEDIATE",
            },
        }
    }

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(
    os.getenv("MEDIA_ROOT", str(BASE_DIR / "media"))
)
PUBLIC_GALLERY_BASE_URL = os.getenv(
    "PUBLIC_GALLERY_BASE_URL",
    "http://localhost:5173"
).strip().rstrip("/")
_public_gallery_url = urlsplit(PUBLIC_GALLERY_BASE_URL)
if (
    _public_gallery_url.scheme not in ("http", "https")
    or not _public_gallery_url.netloc
    or _public_gallery_url.username
    or _public_gallery_url.password
    or _public_gallery_url.query
    or _public_gallery_url.fragment
):
    raise ImproperlyConfigured(
        "PUBLIC_GALLERY_BASE_URL must be an HTTP(S) origin or base path."
    )
PRIVATE_MEDIA_ROOT = Path(
    os.getenv("PRIVATE_MEDIA_ROOT", str(BASE_DIR / "private_media"))
)
MEDIA_IMAGE_MAX_BYTES = int(os.getenv("MEDIA_IMAGE_MAX_BYTES", str(50 * 1024 * 1024)))
MEDIA_VIDEO_MAX_BYTES = int(os.getenv("MEDIA_VIDEO_MAX_BYTES", str(500 * 1024 * 1024)))
MEDIA_MAX_FILES_PER_BATCH = int(os.getenv("MEDIA_MAX_FILES_PER_BATCH", "1000"))
MEDIA_MAX_IMAGE_PIXELS = int(os.getenv("MEDIA_MAX_IMAGE_PIXELS", "80000000"))
MEDIA_THUMBNAIL_SIZE = int(os.getenv("MEDIA_THUMBNAIL_SIZE", "480"))
MEDIA_ALLOWED_IMAGE_FORMATS = tuple(
    value.strip().upper()
    for value in os.getenv("MEDIA_ALLOWED_IMAGE_FORMATS", "JPEG,PNG,WEBP").split(",")
    if value.strip()
)
MEDIA_ALLOWED_VIDEO_FORMATS = tuple(
    value.strip().upper()
    for value in os.getenv("MEDIA_ALLOWED_VIDEO_FORMATS", "MP4,MOV").split(",")
    if value.strip()
)
MEDIA_FFPROBE_PATH = os.getenv("MEDIA_FFPROBE_PATH", "").strip()
MEDIA_FFMPEG_PATH = os.getenv("MEDIA_FFMPEG_PATH", "").strip()
AI_MODELS_DIR = Path(
    os.getenv("AI_MODELS_DIR", str(BASE_DIR / "ai_models"))
)
AI_YUNET_MODEL_PATH = Path(
    os.getenv(
        "AI_YUNET_MODEL_PATH",
        str(AI_MODELS_DIR / "face_detection_yunet_2023mar.onnx"),
    )
)
AI_SFACE_MODEL_PATH = Path(
    os.getenv(
        "AI_SFACE_MODEL_PATH",
        str(AI_MODELS_DIR / "face_recognition_sface_2021dec.onnx"),
    )
)
AI_FACE_MODEL_VERSION = os.getenv(
    "AI_FACE_MODEL_VERSION",
    "yunet-2023mar+sface-2021dec-v1",
).strip()
AI_EMBEDDING_ENCRYPTION_KEY = os.getenv(
    "AI_EMBEDDING_ENCRYPTION_KEY",
    "",
).strip()
AI_FACE_PROCESSING_NOTICE_VERSION = os.getenv(
    "AI_FACE_PROCESSING_NOTICE_VERSION",
    "event-face-processing-v1",
).strip()
AI_FACE_RETENTION_DAYS = int(os.getenv("AI_FACE_RETENTION_DAYS", "90"))
AI_FACE_DETECTOR_THRESHOLD = float(
    os.getenv("AI_FACE_DETECTOR_THRESHOLD", "0.7")
)
AI_FACE_CLUSTER_SIMILARITY_THRESHOLD = float(
    os.getenv("AI_FACE_CLUSTER_SIMILARITY_THRESHOLD", "0.45")
)
AI_FACE_CLUSTER_AMBIGUITY_MARGIN = float(
    os.getenv("AI_FACE_CLUSTER_AMBIGUITY_MARGIN", "0.05")
)
if AI_FACE_RETENTION_DAYS < 1:
    raise ImproperlyConfigured("AI_FACE_RETENTION_DAYS must be at least one.")
if not 0 <= AI_FACE_DETECTOR_THRESHOLD <= 1:
    raise ImproperlyConfigured("AI_FACE_DETECTOR_THRESHOLD must be between zero and one.")
if not 0 <= AI_FACE_CLUSTER_SIMILARITY_THRESHOLD <= 1:
    raise ImproperlyConfigured(
        "AI_FACE_CLUSTER_SIMILARITY_THRESHOLD must be between zero and one."
    )
if not 0 <= AI_FACE_CLUSTER_AMBIGUITY_MARGIN <= 1:
    raise ImproperlyConfigured(
        "AI_FACE_CLUSTER_AMBIGUITY_MARGIN must be between zero and one."
    )

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Production security settings
if not DEBUG:
    SECURE_SSL_REDIRECT = True

    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"

    SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

# CORS settings for React + Vite frontend
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = (*default_headers, "x-gallery-access")

CSRF_TRUSTED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv(
        "CSRF_TRUSTED_ORIGINS",
        "",
    ).split(",")
    if origin.strip()
]

# Django REST Framework
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_RATES": {
        "public_gallery_access": "120/minute",
        "public_gallery": "600/minute",
        "gallery_password_verify": "5/minute",
    },
}

PUBLIC_GALLERY_ACCESS_TOKEN_MAX_AGE = int(
    os.getenv("PUBLIC_GALLERY_ACCESS_TOKEN_MAX_AGE", "900")
)
if PUBLIC_GALLERY_ACCESS_TOKEN_MAX_AGE < 60:
    raise ImproperlyConfigured(
        "PUBLIC_GALLERY_ACCESS_TOKEN_MAX_AGE must be at least 60 seconds."
    )

def _env_bool(name, default):
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("true", "1", "yes")


RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "").strip()
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()
RAZORPAY_API_BASE_URL = os.getenv(
    "RAZORPAY_API_BASE_URL",
    "https://api.razorpay.com/v1",
).strip().rstrip("/")
SUBSCRIPTION_PLAN_CHANGE_POLICY = os.getenv(
    "SUBSCRIPTION_PLAN_CHANGE_POLICY",
    "immediate_no_proration",
).strip()
SUBSCRIPTION_CANCELLATION_POLICY = os.getenv(
    "SUBSCRIPTION_CANCELLATION_POLICY",
    "immediate",
).strip()
if SUBSCRIPTION_PLAN_CHANGE_POLICY != "immediate_no_proration":
    raise ImproperlyConfigured(
        "SUBSCRIPTION_PLAN_CHANGE_POLICY currently supports immediate_no_proration."
    )
if SUBSCRIPTION_CANCELLATION_POLICY not in ("immediate", "end_of_term"):
    raise ImproperlyConfigured(
        "SUBSCRIPTION_CANCELLATION_POLICY must be immediate or end_of_term."
    )
SUBSCRIPTION_EMAIL_ENABLED = _env_bool("SUBSCRIPTION_EMAIL_ENABLED", False)
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "billing@fotozin.local").strip()
EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG
    else "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = os.getenv("EMAIL_HOST", "").strip()
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "").strip()
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = _env_bool("EMAIL_USE_TLS", True)


# SimpleJWT Configuration. Lifetimes and the signing key come from the environment.
ACCESS_MINUTES = int(os.getenv("JWT_ACCESS_TOKEN_MINUTES", "30"))
REFRESH_DAYS = int(os.getenv("JWT_REFRESH_TOKEN_DAYS", "7"))

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=ACCESS_MINUTES),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=REFRESH_DAYS),
    "ROTATE_REFRESH_TOKENS": _env_bool("JWT_ROTATE_REFRESH_TOKENS", True),
    "BLACKLIST_AFTER_ROTATION": _env_bool("JWT_BLACKLIST_AFTER_ROTATION", True),
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": os.getenv("JWT_SIGNING_KEY", SECRET_KEY),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_HEADER_NAME": "HTTP_AUTHORIZATION",
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}
