"""Django settings for Aster Coach API."""

import os
import secrets
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

INSECURE_DEV_SECRET = (
    "django-insecure-forma-dev-only-change-in-production-2025-rotate-me-please"
)

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if os.getenv("DJANGO_DEBUG", "false").lower() == "true":
        SECRET_KEY = secrets.token_urlsafe(64)
    else:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY deve ser configurada explicitamente em ambiente "
            "não local."
        )

if len(SECRET_KEY) < 32:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY deve ter pelo menos 32 caracteres para cumprir "
        "requisitos mínimos de segurança do JWT e do Django."
    )

DEBUG = os.getenv("DJANGO_DEBUG", "false").lower() == "true"

ALLOWED_HOSTS = [
    h.strip()
    for h in os.getenv(
        "DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver"
    ).split(",")
    if h.strip()
]
if DEBUG and "*" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append("*")

# Produção: falha cedo se configuração insegura.
if not DEBUG:
    if not SECRET_KEY or SECRET_KEY == INSECURE_DEV_SECRET or SECRET_KEY.startswith("troque-por-") or len(set(SECRET_KEY)) < 12:
        raise ImproperlyConfigured(
            "Defina DJANGO_SECRET_KEY forte; o valor de desenvolvimento não é "
            "permitido com DJANGO_DEBUG=false."
        )
    if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
        raise ImproperlyConfigured(
            "Com DJANGO_DEBUG=false, defina DJANGO_ALLOWED_HOSTS explícitos "
            "(sem '*')."
        )

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third-party
    "corsheaders",
    "django_filters",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    # local
    "accounts",
    "catalog",
    "training",
    "live",
    "assistant",
    "movement",
    "notifications",
    "branding",
    "billing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "billing.middleware.ErrorMetricsMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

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

WSGI_APPLICATION = "config.wsgi.application"

if os.getenv("POSTGRES_HOST"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["POSTGRES_DB"],
        "USER": os.environ["POSTGRES_USER"],
        "PASSWORD": os.environ["POSTGRES_PASSWORD"],
        "HOST": os.environ["POSTGRES_HOST"],
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }}
elif DEBUG:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": os.getenv("DJANGO_SQLITE_PATH", str(BASE_DIR / "db.sqlite3"))}}
else:
    raise ImproperlyConfigured("Configure POSTGRES_HOST e credenciais para produção.")

if os.getenv("REDIS_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": os.environ["REDIS_URL"]}}
elif not DEBUG:
    raise ImproperlyConfigured("Configure REDIS_URL para limites compartilhados entre workers.")

SECURE_SSL_REDIRECT = not DEBUG
SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "31536000" if not DEBUG else "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = os.getenv("SECURE_HSTS_INCLUDE_SUBDOMAINS", "false").lower() == "true"
SECURE_HSTS_PRELOAD = os.getenv("SECURE_HSTS_PRELOAD", "false").lower() == "true"
# Optional domain-wide opt-ins can impact unrelated subdomains. The host-only
# HSTS policy remains enabled; document these two consciously waived checks.
SILENCED_SYSTEM_CHECKS = []
if not SECURE_HSTS_INCLUDE_SUBDOMAINS:
    SILENCED_SYSTEM_CHECKS.append("security.W005")
if not SECURE_HSTS_PRELOAD:
    SILENCED_SYSTEM_CHECKS.append("security.W021")

SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CONTENT_TYPE_NOSNIFF = True
if os.getenv("TRUST_HTTPS_PROXY", "false").lower() == "true":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024


AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTH_USER_MODEL = "accounts.User"

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if o.strip()
]
# Em DEBUG, libera origens da LAN (celular na mesma Wi‑Fi), HTTP e HTTPS.
CORS_ALLOWED_ORIGIN_REGEXES = (
    [
        r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        r"^https?://192\.168\.\d{1,3}\.\d{1,3}(:\d+)?$",
        r"^https?://10\.\d{1,3}\.\d{1,3}\.\d{1,3}(:\d+)?$",
    ]
    if DEBUG
    else []
)
CORS_ALLOW_CREDENTIALS = True

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")

_default_csrf_origins = list(CORS_ALLOWED_ORIGINS)
if DEBUG:
    _default_csrf_origins.extend(
        f"https://{origin.removeprefix('http://')}"
        for origin in CORS_ALLOWED_ORIGINS
        if origin.startswith("http://")
    )
_default_csrf_origins = list(dict.fromkeys(_default_csrf_origins))

CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CSRF_TRUSTED_ORIGINS",
        ",".join(_default_csrf_origins) if _default_csrf_origins else FRONTEND_URL,
    ).split(",")
    if o.strip()
]

# JWT em cookies HttpOnly (SameSite=Lax mitiga CSRF cross-site em POST).
JWT_ACCESS_COOKIE = "aster_access"
JWT_REFRESH_COOKIE = "aster_refresh"
JWT_COOKIE_PATH = "/"
JWT_COOKIE_SAMESITE = "Lax"
JWT_COOKIE_SECURE = os.getenv(
    "JWT_COOKIE_SECURE",
    "true" if FRONTEND_URL.startswith("https") else "false",
).lower() in ("1", "true", "yes")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "accounts.authentication.CookieJWTAuthentication",
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "auth": "30/min",
        "anon": "120/min",
        "user": "600/min",
        "assistant": "20/min",
        "billing": "10/min",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "CHECK_REVOKE_TOKEN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "noreply@astercoach.app")
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend" if DEBUG else "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "true").lower() == "true"
EMAIL_TIMEOUT = 10
if not DEBUG:
    if not JWT_COOKIE_SECURE or not FRONTEND_URL.startswith("https://"):
        raise ImproperlyConfigured("Produção requer HTTPS e JWT_COOKIE_SECURE=true.")
    if not os.getenv("EMAIL_HOST") or EMAIL_BACKEND.endswith("console.EmailBackend"):
        raise ImproperlyConfigured("Configure envio real de e-mail para produção.")


# Aster / ANS LLM (OpenAI-compatible)
_OPENAI_API_KEY_PRIMARY = os.getenv("OPENAI_API_KEY", "").strip()
_OPENAI_API_KEYS = [
    key.strip()
    for key in os.getenv("OPENAI_API_KEYS", "").split(",")
    if key.strip()
]
for idx in range(1, 11):
    fallback_key = os.getenv(f"OPENAI_API_KEY_{idx}", "").strip()
    if fallback_key and fallback_key not in _OPENAI_API_KEYS:
        _OPENAI_API_KEYS.append(fallback_key)
if _OPENAI_API_KEY_PRIMARY and _OPENAI_API_KEY_PRIMARY not in _OPENAI_API_KEYS:
    _OPENAI_API_KEYS.insert(0, _OPENAI_API_KEY_PRIMARY)
OPENAI_API_KEY = _OPENAI_API_KEYS[0] if _OPENAI_API_KEYS else ""
OPENAI_API_KEYS = _OPENAI_API_KEYS
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
ANS_KNOWLEDGE_PATH = BASE_DIR / "assistant" / "knowledge" / "ans_academia_nutricao_saude_v1.md"
ANS_HASH = (
    "###ΩΨΧ.ANS.ACADEMIA.NUTRICAO.SAUDE.v1.0.ALPHALANG.NATIVE."
    "35BLOCOS.∇∆∞.20260424.ΨΧΩMASTER###"
)

# Pesquisa web (adapter HTTP genérico). Vazio = search_unavailable.
WEB_SEARCH_PROVIDER = os.getenv("WEB_SEARCH_PROVIDER", "")
WEB_SEARCH_API_KEY = os.getenv("WEB_SEARCH_API_KEY", "")
WEB_SEARCH_BASE_URL = os.getenv("WEB_SEARCH_BASE_URL", "")

# Geração de vídeo avatar. Vazio = not_configured.
# local (grátis) | heygen | http | (vazio)
VIDEO_DEMO_PROVIDER = os.getenv("VIDEO_DEMO_PROVIDER", "")
if not DEBUG and VIDEO_DEMO_PROVIDER == "local":
    raise ImproperlyConfigured("Provider de demonstração local é exclusivo de desenvolvimento.")
VIDEO_DEMO_API_KEY = os.getenv("VIDEO_DEMO_API_KEY", "")
VIDEO_DEMO_BASE_URL = os.getenv("VIDEO_DEMO_BASE_URL", "")
VIDEO_DEMO_LOCAL_DIR = os.getenv("VIDEO_DEMO_LOCAL_DIR", "media/demo_samples")
# HeyGen: IDs do dashboard / GET /v3/avatars e /v3/voices
VIDEO_DEMO_AVATAR_NEUTRAL = os.getenv("VIDEO_DEMO_AVATAR_NEUTRAL", "")
VIDEO_DEMO_AVATAR_WOMAN = os.getenv("VIDEO_DEMO_AVATAR_WOMAN", "")
VIDEO_DEMO_AVATAR_MAN = os.getenv("VIDEO_DEMO_AVATAR_MAN", "")
VIDEO_DEMO_VOICE_NEUTRAL = os.getenv("VIDEO_DEMO_VOICE_NEUTRAL", "")
VIDEO_DEMO_VOICE_WOMAN = os.getenv("VIDEO_DEMO_VOICE_WOMAN", "")
VIDEO_DEMO_VOICE_MAN = os.getenv("VIDEO_DEMO_VOICE_MAN", "")

# Asaas: sandbox by default; fixed hosts prevent sending secrets to arbitrary servers.
ASAAS_ENVIRONMENT = os.getenv("ASAAS_ENVIRONMENT", "sandbox").lower()
if ASAAS_ENVIRONMENT not in ("sandbox", "production"):
    raise ImproperlyConfigured("ASAAS_ENVIRONMENT deve ser sandbox ou production.")
ASAAS_BASE_URL = "https://api.asaas.com/v3" if ASAAS_ENVIRONMENT == "production" else "https://api-sandbox.asaas.com/v3"
ASAAS_API_KEY = os.getenv("ASAAS_API_KEY", "")
ASAAS_WEBHOOK_TOKEN = os.getenv("ASAAS_WEBHOOK_TOKEN", "")
BILLING_REQUIRED = os.getenv("BILLING_REQUIRED", "false").lower() == "true"
if BILLING_REQUIRED and (not ASAAS_API_KEY or len(ASAAS_WEBHOOK_TOKEN) < 32):
    raise ImproperlyConfigured("Configure Asaas e webhook antes de exigir assinatura.")
if BILLING_REQUIRED and not DEBUG and ASAAS_ENVIRONMENT != "production":
    raise ImproperlyConfigured("Não exija assinatura real usando Asaas sandbox.")

LOGGING = {
    "version": 1, "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"billing": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}
