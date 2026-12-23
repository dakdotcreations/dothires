from pathlib import Path

import environ

from scaffold.appsConfig import getAppNames

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Uses environ to interface with environment variables
env = environ.Env(DEBUG=(bool, False))
environ.Env.read_env(env("DOTENV", default=BASE_DIR / ".env"))

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = env("SECRET_KEY")
# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = env("DEBUG")
# allowed urls
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
# for debug toolbar
INTERNAL_IPS = env.list("INTERNAL_IPS", default=["127.0.0.1"])
# CORS: Requires django-cors-headers
if DEBUG:
    CORS_ALLOW_ALL_ORIGINS = True
    CORS_ALLOWED_ORIGINS = []
else:
    CORS_ALLOW_ALL_ORIGINS = False
    CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])

# for railway
USE_X_FORWARDED_HOST = False
if env.bool("TRUST_PROXY", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = not DEBUG
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG


# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",  # Required for allauth MFA templates
    "django.forms",
    "allauth",
    "allauth.account",
    "allauth.mfa",  # Enables 2FA and Passkeys
    "hiring",
    "storages",
    "django_htmx",
    "django_extensions",
    "django_cotton",
    "django_cotton_ui",
    "django_filters",
    "django_tables2",
]

APPS = getAppNames()
INSTALLED_APPS += APPS

SITE_ID = 1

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
    # Add the account middleware:
    "allauth.account.middleware.AccountMiddleware",
    "hiring.policy.AccessPolicy",
]

ROOT_URLCONF = "scaffold.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "hiring.policy.site",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "scaffold.wsgi.application"


# Database
# https://docs.djangoproject.com/en/6.0/ref/settings/#databases

DATABASES = {"default": env.db(default="sqlite:///db.sqlite3")}


# Password validation
# https://docs.djangoproject.com/en/6.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]


# Internationalization
# https://docs.djangoproject.com/en/6.0/topics/i18n/

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Kampala"
USE_I18N = True
USE_TZ = True


AUTH_USER_MODEL = "accounts.User"

# --- ALLAUTH & CUSTOM USER CONFIGURATION ---
ACCOUNT_USER_MODEL_USERNAME_FIELD = "username"  # Model has the field, but it's optional
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_LOGIN_METHODS = {"email"}  # Enforce Email-only login
ACCOUNT_EMAIL_VERIFICATION = "none"  # Options: 'mandatory', 'optional', 'none'

# --- MFA & PASSKEY CONFIGURATION ---
MFA_SUPPORTED_TYPES = ["totp", "webauthn", "recovery_codes"]
MFA_PASSKEY_LOGIN_ENABLED = (
    True  # Allows passwordless login via WebAuthn Autofill / Button
)

MFA_ADAPTER = "hiring.identity.SecurityAdapter"
MFA_TOTP_ISSUER = "Dothires"
MFA_FORMS = {"add_webauthn": "hiring.identity.PasskeyForm"}
MFA_WEBAUTHN_ALLOW_INSECURE_ORIGIN = False
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "desk"
ACCOUNT_LOGOUT_REDIRECT_URL = "account_login"
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_AGE = 86400 * 14
MFA_KEY = env("MFA_KEY")
EMAIL_BACKEND = env(
    "EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend"
)
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="team@dothires.local")
PUBLIC_URL = env("PUBLIC_URL", default="http://localhost:8000")
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "static/staticfiles"
MEDIA_ROOT = BASE_DIR / "private"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
if env("AWS_STORAGE_BUCKET_NAME", default=""):
    STORAGES["default"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env("AWS_STORAGE_BUCKET_NAME"),
            "endpoint_url": env("AWS_S3_ENDPOINT_URL", default=None),
            "querystring_expire": 60,
            "file_overwrite": False,
        },
    }
SCAN_UPLOADS = env.bool("SCAN_UPLOADS", default=True)
if not DEBUG and not SCAN_UPLOADS:
    raise ValueError("Malware scanning must be enabled in production")
FEE_PERCENT = env.int("FEE_PERCENT", default=10)
GUARANTEE_DAYS = env.int("GUARANTEE_DAYS", default=90)
if env("REDIS_URL", default=""):
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": env("REDIS_URL"),
        }
    }
MFA_FORMS["login_webauthn"] = "hiring.identity.VerifiedLogin"
CLAMD_HOST = env("CLAMD_HOST", default="")
SECURE_HSTS_SECONDS = 0 if DEBUG else 31536000
SECURE_REFERRER_POLICY = "same-origin"
EMAIL_TIMEOUT = 10
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = env.bool("HSTS_PRELOAD", default=False)

# Local development only. Never enable password entry on production deployments.
DEV_PASSWORD_LOGIN = env.bool("DEV_PASSWORD_LOGIN", default=False)
