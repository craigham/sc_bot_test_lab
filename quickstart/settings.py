"""
Standalone Django settings for test_lab quickstart.

Provides a minimal Django project configuration for running test_lab as a
standalone app, without the other DjangoLocalApps apps (job_hunt,
do_again_list, etc.).

All database settings can be overridden via environment variables.  The
defaults match the MySQL container in quickstart/docker-compose.yml.
"""

import os
from pathlib import Path

# BASE_DIR is the parent of test_lab/ — the directory that *contains*
# the test_lab package, NOT test_lab/ itself.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.environ.get(
    'SECRET_KEY',
    'django-insecure-quickstart-change-me-in-production',
)

DEBUG = True

# '*' covers LAN (e.g. 192.168.1.15) and the HTTPS reverse-proxy host.
# Override with comma-separated hosts via ALLOWED_HOSTS if needed.
_allowed_hosts_env = os.environ.get('ALLOWED_HOSTS', '').strip()
ALLOWED_HOSTS = (
    [h.strip() for h in _allowed_hosts_env.split(',') if h.strip()]
    if _allowed_hosts_env
    else ['*']
)

# Behind the HTTPS reverse proxy, trust X-Forwarded-Proto so request.is_secure()
# is correct. Local LAN HTTP (no proxy header) is unaffected.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')


def parse_comma_separated_origins(raw_value: str | None) -> list[str]:
    """Parse a comma-separated origins string into a cleaned list."""
    if not raw_value:
        return []
    return [origin.strip() for origin in raw_value.split(',') if origin.strip()]


# Django 4+ Origin check for HTTPS POSTs. Set by Ansible (or locally) via
# DJANGO_CSRF_TRUSTED_ORIGINS — no deployment hostnames are hardcoded here.
CSRF_TRUSTED_ORIGINS = parse_comma_separated_origins(
    os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS')
)

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'test_lab',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'test_lab.quickstart.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'test_lab.quickstart.wsgi.application'

# ---------------------------------------------------------------------------
# Database — override via environment variables
# ---------------------------------------------------------------------------
DB_HOST = os.environ.get('DB_HOST', '127.0.0.1')
DB_PORT = os.environ.get('DB_PORT', '3307')
DB_USER = os.environ.get('DB_USER', 'root')
DB_PASSWORD = os.environ.get('DB_PASSWORD', 'testlab')
DB_NAME = os.environ.get('DB_NAME', 'sc_bot')

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    },
    'sc_bot_test_lab': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': DB_NAME,
        'USER': DB_USER,
        'PASSWORD': DB_PASSWORD,
        'HOST': DB_HOST,
        'PORT': DB_PORT,
    },
}

DATABASE_ROUTERS = ['test_lab.quickstart.db_router.TestLabDatabaseRouter']

# ---------------------------------------------------------------------------
# Auth / i18n / static
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
# Serves sc2-game-renderer's viewer/ (index.html, viewer.js/css, data/*.js) directly
# from its deployed checkout at /static/sc2_viewer/... — no copying, one source of
# truth. Used by the render_match view (views.py) for in-browser replay rendering.
STATICFILES_DIRS = [
    ('sc2_viewer', '/home/craigh/sc2-game-renderer/viewer'),
]
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
