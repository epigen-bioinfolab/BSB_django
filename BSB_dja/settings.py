import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-key")

DEBUG = False

ALLOWED_HOSTS = ["104.207.70.45", "bsb-bd.org", "www.bsb-bd.org"]
CSRF_TRUSTED_ORIGINS = [
    "https://104.207.70.45",
    "https://bsb-bd.org",
    "https://www.bsb-bd.org",
]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'core'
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

ROOT_URLCONF = 'BSB_dja.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.site_menu',
            ],
        },
    },
]

WSGI_APPLICATION = 'BSB_dja.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Dhaka'
USE_I18N = True
USE_TZ = True

AUTHENTICATION_BACKENDS = ['core.backends.UsernameOrEmailBackend']

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Email. Until EMAIL_HOST is set (in /etc/bsb.env on the server), emails are only
# printed in the server log, so give approved members their sign-up code by hand
# (the admin shows it). To send real email add these lines to /etc/bsb.env:
#   EMAIL_HOST=smtp.example.com   EMAIL_PORT=587
#   EMAIL_HOST_USER=...           EMAIL_HOST_PASSWORD=...
#   DEFAULT_FROM_EMAIL="Bangladesh Society for Bioinformatics <no-reply@your-domain>"
if os.environ.get('EMAIL_HOST'):
    MAILERS = {
        'default': {
            'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
            'OPTIONS': {
                'host': os.environ['EMAIL_HOST'],
                'port': int(os.environ.get('EMAIL_PORT', '587')),
                'username': os.environ.get('EMAIL_HOST_USER', ''),
                'password': os.environ.get('EMAIL_HOST_PASSWORD', ''),
                'use_tls': os.environ.get('EMAIL_USE_TLS', '1') == '1',
            },
        },
    }
else:
    MAILERS = {
        'default': {
            'BACKEND': 'django.core.mail.backends.console.EmailBackend',
        },
    }
DEFAULT_FROM_EMAIL = os.environ.get(
    'DEFAULT_FROM_EMAIL', 'Bangladesh Society for Bioinformatics <no-reply@bsb-bd.org>')

# Shown under the membership application form (one line per item). Leave the list
# empty to hide the box. Example:
#   MEMBERSHIP_PAYMENT_INFO = ['bKash (Payment): 01XXXXXXXXX', 'Bank: ..., Account No.: ...']
MEMBERSHIP_PAYMENT_INFO = []

LOGIN_URL = 'core:signin'
LOGIN_REDIRECT_URL = 'core:home'
LOGOUT_REDIRECT_URL = 'core:home'

# Uncomment these ONLY after https://104.207.70.45 works (padlock shows),
# then push, git pull on the server, and restart: sudo systemctl restart bsb
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
