import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables from ENV_PATH if set, else from .env
env_path = os.environ.get('ENV_PATH', '.env')
load_dotenv(dotenv_path=env_path)

SECRET_KEY = os.environ.get('SECRET_KEY', 'django-insecure-1xu-1eff1#51wtk2&p!8l*reua8we4nf+=d!eoz9bt$*f8ah5o')

DEBUG = os.environ.get('DEBUG', 'True') == 'True'

ALLOWED_HOSTS = os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1,testserver').split(',')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'accounts',
    'entities',
    'reports',
    'notifications',

    'mozilla_django_oidc'
]

AUTH_USER_MODEL = 'accounts.User'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'dompetkilat.urls'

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
                'notifications.context_processors.unread_notifications',
                'entities.context_processors.nav_entities',
            ],
        },
    },
]

WSGI_APPLICATION = 'dompetkilat.wsgi.application'

import dj_database_url

DATABASES = {
    'default': dj_database_url.config(default='sqlite:///' + str(BASE_DIR / 'db.sqlite3'))
}

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


LANGUAGE_CODE = 'id'

TIME_ZONE = 'Asia/Jakarta'

USE_I18N = True

USE_TZ = True

STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = 'accounts:login'
LOGIN_REDIRECT_URL = 'reports:dashboard'
LOGOUT_REDIRECT_URL = 'accounts:login'

GOOGLE_DRIVE_FOLDER_ID_REVIEW = '1FEX2RfB9P4gPb6dWgenUY7aKHzE_q7HE' 
GOOGLE_DRIVE_FOLDER_ID_FINAL = '1L_ZOsFOM1Uuoh6loApmmaBeCd95gsKGQ'

GOOGLE_SHEET_ID = '11HSOkcGiibFtHviqGtGdLbqKqqb-WEEDTbLB6KSQcZQ'

# --- Email ---
# Dikirim lewat Mailgun (domain mg.dompetkilat.co.id, sudah terverifikasi dan
# dipakai juga oleh service sirkay) supaya pengirimnya no-reply@dompetkilat.co.id
# dan tidak lagi menumpang akun Gmail pribadi. Kredensial datang dari
# reminder-config di Secret Manager, tidak ditulis di berkas ini.
MAILGUN_API_KEY = os.environ.get('MAILGUN_API_KEY', '')
MAILGUN_DOMAIN = os.environ.get('MAILGUN_DOMAIN', 'mg.dompetkilat.co.id')
MAILGUN_API_BASE = os.environ.get('MAILGUN_API_BASE', 'https://api.mailgun.net')
DEFAULT_FROM_EMAIL = os.environ.get(
    'DEFAULT_FROM_EMAIL', 'DompetKilat <no-reply@dompetkilat.co.id>'
)

# Tanpa API key, jatuh ke console backend supaya kegagalan konfigurasi terlihat
# di log alih-alih menggagalkan permintaan pengguna.
if MAILGUN_API_KEY:
    EMAIL_BACKEND = 'dompetkilat.mailgun.MailgunBackend'
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# --- Telegram ---
# Pengingat deadline dikirim ke grup IFT 3.0 yang memakai fitur forum/topic.
# Token dan chat id datang dari reminder-config (Secret Manager), tidak
# ditulis di sini. Kalau keduanya kosong, pengiriman Telegram dilewati diam-diam
# dan notifikasi web/email tetap berjalan seperti biasa.
TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_CHAT_ID = os.environ.get('TELEGRAM_CHAT_ID', '')

# Entity.code -> message_thread_id topic Telegram.
# Collection dan Credit belum punya topic sendiri, jadi diarahkan ke Operational.
TELEGRAM_TOPIC_BY_ENTITY = {
    'Legal': 3,       # Legal - Compliance
    'IT': 5,          # Information Technology
    'Finance': 6,     # Finance
    'Collection': 7,  # Operational
    'Credit': 7,      # Operational
}
# Laporan tanpa entity (dan entity yang belum dipetakan) masuk ke topic General.
# General adalah topic bawaan forum: pesan tanpa message_thread_id mendarat di
# sana, jadi nilainya sengaja None - bukan sebuah id.
TELEGRAM_DEFAULT_TOPIC_ID = None

# OWASP & Security settings 
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
# The production ingress terminates TLS and forwards the original scheme.
# Trust that header so Django builds HTTPS OIDC callback URLs.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_X_FORWARDED_HOST = True
if not DEBUG:
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_SSL_REDIRECT = False
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    CSRF_COOKIE_HTTPONLY = True
    SESSION_COOKIE_HTTPONLY = True

# --- Penyimpanan lampiran dokumen ---
# Lampiran disimpan di Cloud Storage, bukan di dalam container. Pod reminder
# tidak punya volume persisten, sehingga berkas yang ditulis ke MEDIA_ROOT
# hilang setiap kali pod dijadwal ulang; dan dengan DEBUG=False Django tidak
# menyajikan MEDIA_URL sama sekali, jadi tautannya pun mati.
#
# Autentikasi memakai Workload Identity (KSA reminder -> reminder@...), jadi
# tidak ada berkas kunci JSON yang perlu disimpan atau dirotasi.
GS_BUCKET_NAME = os.environ.get('GS_BUCKET_NAME', '')

# Dipakai untuk menyusun tautan absolut di luar konteks request, misalnya saat
# mengekspor daftar dokumen ke Google Sheets.
SITE_BASE_URL = os.environ.get('SITE_BASE_URL', 'https://reminder.dompetkilat.id')

MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

if GS_BUCKET_NAME:
    STORAGES = {
        'default': {
            'BACKEND': 'storages.backends.gcloud.GoogleCloudStorage',
            'OPTIONS': {
                'bucket_name': GS_BUCKET_NAME,
                # Bucket memakai uniform bucket-level access, sehingga ACL per
                # objek ditolak API. default_acl harus None, bukan 'private'.
                'default_acl': None,
                # Nama berkas yang bentrok diberi akhiran acak, tidak ditimpa.
                'file_overwrite': False,
            },
        },
        # Berkas statis tetap dilayani whitenoise dari dalam image.
        'staticfiles': {
            'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
        },
    }

OIDC_RP_CLIENT_ID = os.environ.get('OIDC_RP_CLIENT_ID', 'dompetkilat-app')
# Tanpa nilai bawaan: secret datang dari reminder-config (Secret Manager).
# Sebelumnya nilai aslinya tertulis di sini, sehingga ikut tersimpan di repo.
OIDC_RP_CLIENT_SECRET = os.environ.get('OIDC_RP_CLIENT_SECRET', '')

OIDC_RP_SIGN_ALGO = 'RS256'

# Support dynamic OIDC OP domain
OIDC_DOMAIN = os.environ.get('OIDC_DOMAIN', 'http://localhost:8080/realms/master')
OIDC_OP_AUTHORIZATION_ENDPOINT = f'{OIDC_DOMAIN}/protocol/openid-connect/auth'
OIDC_OP_TOKEN_ENDPOINT = f'{OIDC_DOMAIN}/protocol/openid-connect/token'
OIDC_OP_USER_ENDPOINT = f'{OIDC_DOMAIN}/protocol/openid-connect/userinfo'
OIDC_OP_JWKS_ENDPOINT = f'{OIDC_DOMAIN}/protocol/openid-connect/certs'

LOGIN_REDIRECT_URL = 'reports:dashboard'
LOGOUT_REDIRECT_URL = 'accounts:login'

AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
    'accounts.oidc_backend.MyOIDCABackend',
]

# sesi selalu disimpan agar state OIDC ga hilang saat callback
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_AGE = 86400 # 1 hari
SESSION_EXPIRE_AT_BROWSER_CLOSE = False

# konfigurasi OIDC tambahan untuk mencegah state loss
OIDC_STATE_SIZE = 32
OIDC_NONCE_SIZE = 32
OIDC_STORE_NONCE = True

OIDC_CREATE_USER = True

import os
STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')
