from pathlib import Path
import os, json
from django.core.exceptions import ImproperlyConfigured

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# 설정값은 secret.json (기존 방식) -> 환경변수 순서로 찾는다.
# 둘 다 없으면 default 를 쓰고, default 도 없으면 오류를 낸다.
secret_file = os.path.join(BASE_DIR, 'secret.json')
secrets = {}
if os.path.exists(secret_file):
    with open(secret_file) as f:
        secrets = json.loads(f.read())

_MISSING = object()

def get_secret(setting, default=_MISSING, secrets=secrets):
    if setting in secrets:
        return secrets[setting]
    if setting in os.environ:
        return os.environ[setting]
    if default is not _MISSING:
        return default
    error_msg = "Set the {} enviroment variable".format(setting)
    raise ImproperlyConfigured(error_msg)

def get_flag(setting):
    return str(get_secret(setting, "")).lower() in ("1", "true", "yes", "on")

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = get_flag("DEBUG")

# 체험(샘플) 사이트 모드: 샘플 데이터와 "체험 계정으로 둘러보기" 버튼을 켠다.
DEMO_MODE = get_flag("MOA_DEMO")

if DEBUG:
    SECRET_KEY = get_secret("SECRET_KEY", "moa-local-development-only-key")
else:
    SECRET_KEY = get_secret("SECRET_KEY")

# Vercel 이 빌드와 실행 때 VERCEL=1 을 넣어 준다. (docs/DEPLOY.md)
ON_VERCEL = "VERCEL" in os.environ

# DB 설정이 없으면 SQLite 로 뜬다. 기존 MySQL 설정(secret.json)은 그대로 쓸 수 있다.
# Vercel 에서는 /tmp 만 쓸 수 있어서 SQLite 파일을 거기에 둔다.
DB_ENGINE = get_secret("DB_ENGINE", "django.db.backends.sqlite3")
DB_NAME = get_secret("DB_NAME", "/tmp/moa-demo.sqlite3" if ON_VERCEL else str(BASE_DIR / "db.sqlite3"))
DB_USER = get_secret("DB_USER", "")
DB_PASSWORD = get_secret("DB_PASSWORD", "")
DB_HOST = get_secret("DB_HOST", "")
DB_PORT = get_secret("DB_PORT", "")

if "mysql" in DB_ENGINE:
    import pymysql
    pymysql.install_as_MySQLdb()

ALLOWED_HOSTS = ['*']

# HTTPS 프록시(Vercel) 뒤에서 POST 가 CSRF 검사에 막히지 않게 원래 https 였음을 알려 준다.
if ON_VERCEL:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# 다른 곳에 올릴 때 필요하면 "https://a.example.com,https://b.example.com" 처럼 넣는다.
CSRF_TRUSTED_ORIGINS = [o for o in get_secret("CSRF_TRUSTED_ORIGINS", "").split(",") if o]

# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    
    'funding',
    'order',
    'place',
    'user',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # NGINX 없이도 정적 파일(css, js, img)이 나오게 한다.
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    # 체험 모드(MOA_DEMO=1)에서만 동작: 방문자마다 따로 쓰는 DB (config/sandbox.py)
    'config.sandbox.DemoSandboxMiddleware',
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
        'DIRS': [os.path.join(BASE_DIR, 'config', 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'config.demo.demo_mode',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': DB_ENGINE,
        'NAME': DB_NAME,
        'USER': DB_USER,
        'PASSWORD': DB_PASSWORD,
        'HOST': DB_HOST,
        'PORT': DB_PORT,
    }
}

# 체험 방문자의 요청 동안에만 그 방문자 DB 로 보낸다. 그 밖에는 아무 일도 하지 않는다.
DATABASE_ROUTERS = ['config.sandbox.SandboxRouter']

if DEMO_MODE:
    # 체험 사이트는 서버가 여러 개로 나뉘어 떠도 로그인이 유지되도록 세션을 쿠키에 담는다.
    SESSION_ENGINE = 'django.contrib.sessions.backends.signed_cookies'

# 체험 방문자 DB 를 두는 폴더. Vercel 에서는 /tmp 만 쓸 수 있다.
DEMO_SANDBOX_DIR = get_secret(
    "DEMO_SANDBOX_DIR", "/tmp/moa-sandboxes" if ON_VERCEL else str(BASE_DIR / ".demo-sandboxes"))
# 방문자 한 명이 가질 수 있는 주문 수 (내용을 쿠키에 담기 때문에 둔 한도)
DEMO_MAX_ORDERS = 20


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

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


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'ko-kr'

# 완료 시간을 한국 시간으로 입력받고 한국 시간으로 보여 준다.
TIME_ZONE = 'Asia/Seoul'

USE_I18N = True

USE_TZ = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTH_USER_MODEL = "user.Participant"

STATIC_URL = '/static/'
STATICFILES_DIRS = [
    os.path.join(BASE_DIR, 'config', 'static')
]
STATIC_ROOT = os.path.join(BASE_DIR, 'static/')

# collectstatic 없이 config/static 에서 바로 서빙한다.
WHITENOISE_USE_FINDERS = True

MEDIA_ROOT = os.path.join(BASE_DIR, "media")
MEDIA_URL = "/media/"
