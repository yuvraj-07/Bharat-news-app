"""
Django settings for Bharat News.

Supports SQLite for local development and PostgreSQL (via DATABASE_URL) in production.
"""
import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')


def _env_bool(key: str, default: bool = False) -> bool:
    val = os.getenv(key)
    if val is None:
        return default
    return val.strip().lower() in {'1', 'true', 'yes', 'on'}


IS_VERCEL = bool(os.getenv('VERCEL') or os.getenv('VERCEL_ENV'))

DEBUG = _env_bool('DJANGO_DEBUG', not IS_VERCEL)
_DEV_FALLBACK_KEY = 'django-insecure-dev-only-change-before-production-bharat-news'
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', '').strip() or _DEV_FALLBACK_KEY
if not DEBUG and (SECRET_KEY == _DEV_FALLBACK_KEY or len(SECRET_KEY) < 32):
    raise ImproperlyConfigured('Set a strong DJANGO_SECRET_KEY (>= 32 chars) when DJANGO_DEBUG is False.')

TRUST_PROXY_HEADERS = _env_bool('TRUST_PROXY_HEADERS', IS_VERCEL)
if TRUST_PROXY_HEADERS:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    USE_X_FORWARDED_HOST = True

ALLOWED_HOSTS = [
    h.strip()
    for h in os.getenv('DJANGO_ALLOWED_HOSTS', '127.0.0.1,localhost').split(',')
    if h.strip()
]
for _vercel_host_var in ('VERCEL_URL', 'VERCEL_BRANCH_URL', 'VERCEL_PROJECT_PRODUCTION_URL'):
    _vh = os.getenv(_vercel_host_var, '').strip().replace('https://', '').replace('http://', '').split('/')[0]
    if _vh and _vh not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_vh)
if IS_VERCEL and '.vercel.app' not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append('.vercel.app')

CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.getenv('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',')
    if o.strip()
]
for _host in ALLOWED_HOSTS:
    if _host.startswith('.'):
        _origin = f'https://*{_host}'
        if _origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(_origin)
    elif _host not in {'127.0.0.1', 'localhost', '*'}:
        _origin = f'https://{_host}'
        if _origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(_origin)

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sitemaps',
    # Third-party
    'rest_framework',
    'corsheaders',
    'drf_spectacular',
    # Bharat News apps
    'apps.core',
    'apps.news',
    'apps.ingestion',
    'apps.dashboard',
    'apps.api',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.gzip.GZipMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.core.context_processors.site_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

database_url = (os.getenv('DATABASE_URL') or os.getenv('POSTGRES_URL') or '').strip()
if database_url:
    DATABASES = {
        'default': dj_database_url.parse(
            database_url,
            conn_max_age=0 if IS_VERCEL else 600,
            ssl_require=not DEBUG,
        )
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
            'OPTIONS': {
                'timeout': 20,
            },
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = os.getenv('TIME_ZONE', 'Asia/Kolkata')
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}
WHITENOISE_MAX_AGE = 2592000 if not DEBUG else 0

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
SERVE_MEDIA_LOCALLY = _env_bool('SERVE_MEDIA_LOCALLY', True)

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Auth & Session hardening
LOGIN_URL = '/control-room/login/'
LOGIN_REDIRECT_URL = '/control-room/'
LOGOUT_REDIRECT_URL = '/control-room/login/'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

TESTING = 'test' in sys.argv

# CORS for public mobile/API clients
CORS_ALLOW_ALL_ORIGINS = True
CORS_URLS_REGEX = r'^/api/.*$'

# Django REST Framework + Staff-Only OpenAPI Docs (rate-limited for public API clients)
REST_FRAMEWORK = {
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_AUTHENTICATION_CLASSES': [],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.AllowAny',
    ],
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '60/minute' if not TESTING else '1000/minute',
    },
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'Bharat News Public API',
    'DESCRIPTION': 'REST API for the Bharat News web app and future Java Android mobile client.',
    'VERSION': '2.1.0',
    'SERVE_INCLUDE_SCHEMA': False,
}

# External News Ingestion & Bilingual Config
NEWSDATA_API_KEY = os.getenv('NEWSDATA_API_KEY', '').strip()
GNEWS_API_KEY = os.getenv('GNEWS_API_KEY', '').strip()
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '').strip()
SYNC_SECRET = os.getenv('SYNC_SECRET', '').strip()
CRON_SECRET = os.getenv('CRON_SECRET', '').strip()
NEWS_SYNC_TIMEOUT_SECONDS = 15
NEWS_MAX_ITEMS_PER_FEED = 10
ALLOW_BACKGROUND_THREADS = _env_bool('ALLOW_BACKGROUND_THREADS', not IS_VERCEL)
AUTO_SYNC_ON_REQUEST = _env_bool('AUTO_SYNC_ON_REQUEST', not IS_VERCEL)
AUTO_SYNC_INTERVAL_SECONDS = max(120, int(os.getenv('AUTO_SYNC_INTERVAL_SECONDS', '900')))
AUTO_TRANSLATE_ON_VIEW = _env_bool('AUTO_TRANSLATE_ON_VIEW', True)
