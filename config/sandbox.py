"""체험(샘플) 사이트: 방문자마다 따로 쓰는 SQLite 와, 그 내용을 담은 서명 쿠키.

Vercel 처럼 서버 인스턴스마다 디스크(/tmp)가 따로이고 외부 DB 가 없는 곳에서도
- 방문자가 한 일(주문 만들기·수정·삭제·완료, 참여·취소)이 다음 요청이 다른
  인스턴스로 가도 그 방문자에게는 그대로 보이고
- 방문자끼리 데이터가 섞이지 않게 한다.

방법
- 방문자마다 SQLite 파일을 하나씩 쓴다 (DEMO_SANDBOX_DIR/visitor-<id>.sqlite3).
  요청 동안 SandboxRouter 가 모든 읽기·쓰기를 그 파일로 보낸다.
- 요청이 DB 를 바꾸면, 그 방문자의 주문·참여 기록을 압축·서명해서 쿠키(moa_demo)에
  담고 버전을 하나 올린다. 버전은 파일의 PRAGMA user_version 에도 적는다.
- 다른 인스턴스에 그 파일이 없거나 버전이 쿠키와 다르면, 쿠키 내용으로 파일을 다시 만든다.
- 쿠키는 SECRET_KEY 로 서명해서 방문자가 고치거나 남의 것을 지어낼 수 없다.

한계: 내용이 쿠키에 담기므로 브라우저(쿠키)가 바뀌면 처음부터 다시 시작한다.
"""
import contextvars
import os
import secrets
import shutil
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone as dt_timezone

from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.core import signing
from django.core.management import call_command
from django.db import connections, transaction
from django.http import HttpResponseNotFound
from django.shortcuts import redirect
from django.urls import reverse

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

COOKIE = "moa_demo"
COOKIE_SALT = "moa.demo.sandbox"
COOKIE_CHUNK = 3800        # 쿠키 하나는 4KB 를 넘지 않게
COOKIE_MAX_CHUNKS = 4
COOKIE_MAX_AGE = 30 * 24 * 3600
SNAPSHOT_FORMAT = 1
VISITOR_FILE_TTL = 24 * 3600  # 이보다 오래 안 쓴 방문자 파일은 지운다 (쿠키로 다시 만들 수 있다)

_current_alias = contextvars.ContextVar("moa_demo_alias", default=None)


class SandboxRouter:
    """체험 방문자의 요청 동안에는 모든 쿼리를 그 방문자 DB 로 보낸다. 그 밖에는 관여하지 않는다."""

    def db_for_read(self, model, **hints):
        if model._meta.app_label == "sessions":  # 세션은 방문자 DB 에 두지 않는다
            return None
        return _current_alias.get()

    db_for_write = db_for_read


# ---------------------------------------------------------------- 파일과 DB 연결

def _dir():
    path = str(settings.DEMO_SANDBOX_DIR)
    os.makedirs(path, exist_ok=True)
    return path


def _template_path():
    return os.path.join(_dir(), "template.sqlite3")


def _visitor_path(vid):
    return os.path.join(_dir(), "visitor-{}.sqlite3".format(vid))


@contextmanager
def _dir_lock():
    """같은 인스턴스의 여러 프로세스가 파일을 동시에 만들지 않게 한다."""
    if fcntl is None:
        yield
        return
    with open(os.path.join(_dir(), ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _open_alias(path):
    """SQLite 파일 하나를 이 요청에서만 쓰는 DB 이름(alias)으로 연다."""
    alias = "moa_demo_{}".format(uuid.uuid4().hex[:12])
    config = dict(connections.settings["default"])
    config.update(ENGINE="django.db.backends.sqlite3", NAME=path, USER="", PASSWORD="",
                  HOST="", PORT="", OPTIONS={}, ATOMIC_REQUESTS=False, CONN_MAX_AGE=0)
    connections.settings[alias] = config
    return alias


def _close_alias(alias):
    connections[alias].close()
    del connections[alias]
    connections.settings.pop(alias, None)


def _user_version(path):
    try:
        with sqlite3.connect(path) as conn:
            return conn.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.Error:
        return None


@contextmanager
def _using(alias):
    token = _current_alias.set(alias)
    try:
        yield
    finally:
        _current_alias.reset(token)


def prepare_template():
    """빈 테이블만 있는 바탕 파일을 만든다. 방문자 파일은 이것을 복사해서 빨리 만든다."""
    with _dir_lock():
        return _ensure_template()


def _ensure_template():
    path = _template_path()
    if os.path.exists(path):
        return path
    tmp = "{}.{}.tmp".format(path, uuid.uuid4().hex[:8])
    alias = _open_alias(tmp)
    try:
        with _using(None):
            call_command("migrate", database=alias, interactive=False, verbosity=0)
    finally:
        _close_alias(alias)
    os.replace(tmp, path)
    return path


def _prune_old_files():
    now = time.time()
    for name in os.listdir(_dir()):
        if name.startswith("visitor-"):
            full = os.path.join(_dir(), name)
            try:
                if now - os.path.getmtime(full) > VISITOR_FILE_TTL:
                    os.remove(full)
            except OSError:
                pass


# ---------------------------------------------------------------- 내용 <-> 쿠키

def _dump():
    """지금 방문자 DB 의 주문과 참여 기록을 짧은 목록으로 만든다 (계정은 고정이라 담지 않는다)."""
    from funding.models import Fund
    from order.models import Order

    orders = [
        [o.pk, o.store, o.receive_place, o.host_id, int(o.order_status), o.target_people,
         o.target_money, int(o.target_time.timestamp()), o.chat_room,
         o.created_at.toordinal(), o.updated_at.toordinal()]
        for o in Order.objects.order_by("pk")
    ]
    funds = [
        [f.pk, f.order_id, f.participant_id, int(f.is_complete),
         f.created_at.toordinal(), f.updated_at.toordinal()]
        for f in Fund.objects.order_by("pk")
    ]
    return {"o": orders, "f": funds}


def _restore(data):
    from config.demo import ensure_demo_users
    from funding.models import Fund
    from order.models import Order

    ensure_demo_users()
    Order.objects.bulk_create([
        Order(pk=pk, store=store, receive_place=place, host_id=host, order_status=bool(status),
              target_people=people, target_money=money,
              target_time=datetime.fromtimestamp(ts, tz=dt_timezone.utc), chat_room=chat)
        for pk, store, place, host, status, people, money, ts, chat, _c, _u in data["o"]
    ])
    Fund.objects.bulk_create([
        Fund(pk=pk, order_id=order, participant_id=who, is_complete=bool(done))
        for pk, order, who, done, _c, _u in data["f"]
    ])
    # 생성일은 auto_now_add 라서 넣은 뒤에 원래 날짜로 맞춘다.
    for row in data["o"]:
        Order.objects.filter(pk=row[0]).update(
            created_at=date.fromordinal(row[9]), updated_at=date.fromordinal(row[10]))
    for row in data["f"]:
        Fund.objects.filter(pk=row[0]).update(
            created_at=date.fromordinal(row[4]), updated_at=date.fromordinal(row[5]))


def _read_cookie(request):
    first = request.COOKIES.get(COOKIE)
    if not first:
        return None
    parts = [first]
    for i in range(1, COOKIE_MAX_CHUNKS):
        part = request.COOKIES.get("{}_{}".format(COOKIE, i))
        if not part:
            break
        parts.append(part)
    try:
        value = signing.loads("".join(parts), salt=COOKIE_SALT, max_age=COOKIE_MAX_AGE)
    except signing.BadSignature:
        return None
    if not isinstance(value, dict) or value.get("fmt") != SNAPSHOT_FORMAT:
        return None
    return value


def encode_snapshot(vid, version, data):
    return signing.dumps({"fmt": SNAPSHOT_FORMAT, "id": vid, "v": version, "d": data},
                         salt=COOKIE_SALT, compress=True)


def _write_cookie(request, response, value):
    chunks = [value[i:i + COOKIE_CHUNK] for i in range(0, len(value), COOKIE_CHUNK)]
    if len(chunks) > COOKIE_MAX_CHUNKS:
        raise ValueError("체험 데이터가 쿠키에 담기에 너무 크다")
    for i, chunk in enumerate(chunks):
        name = COOKIE if i == 0 else "{}_{}".format(COOKIE, i)
        response.set_cookie(name, chunk, max_age=COOKIE_MAX_AGE, httponly=True,
                            samesite="Lax", secure=request.is_secure())
    for i in range(len(chunks), COOKIE_MAX_CHUNKS):
        name = "{}_{}".format(COOKIE, i)
        if name in request.COOKIES:
            response.delete_cookie(name, samesite="Lax")


# ---------------------------------------------------------------- 방문자 DB

class Sandbox:
    """한 요청 동안 한 방문자의 DB 를 연다."""

    def __init__(self, vid, version, path, new=False):
        self.vid = vid
        self.version = version
        self.alias = _open_alias(path)
        self.new = new
        self._token = _current_alias.set(self.alias)
        self._changes_before = self._changes()

    @classmethod
    def open(cls, snapshot):
        """쿠키 내용으로 방문자 DB 를 연다. 이 인스턴스에 없거나 오래됐으면 다시 만든다."""
        vid, version = snapshot["id"], snapshot["v"]
        path = _visitor_path(vid)
        if _user_version(path) != version:
            with _dir_lock():
                if _user_version(path) != version:
                    _build(path, version, snapshot["d"])
        return cls(vid, version, path)

    @classmethod
    def create(cls):
        """처음 온 방문자: 바탕 파일에 샘플 데이터를 넣은 새 DB 를 만든다."""
        vid = secrets.token_hex(8)
        path = _visitor_path(vid)
        with _dir_lock():
            _prune_old_files()
            _build(path, 0, None)
        return cls(vid, 0, path, new=True)

    def _changes(self):
        conn = connections[self.alias]
        conn.ensure_connection()
        return conn.connection.total_changes

    def finish(self, request, response):
        """이번 요청이 DB 를 바꿨으면 버전을 올리고 쿠키에 담는다."""
        try:
            if self.new or self._changes() != self._changes_before:
                self.version += 1
                value = encode_snapshot(self.vid, self.version, _dump())
                with connections[self.alias].cursor() as cursor:
                    cursor.execute("PRAGMA user_version = {:d}".format(self.version))
                _write_cookie(request, response, value)
        finally:
            self.close()

    def close(self):
        if self._token is not None:
            _current_alias.reset(self._token)
            self._token = None
            _close_alias(self.alias)


def _build(path, version, data):
    """바탕 파일을 복사해서 방문자 DB 를 만들고 내용(없으면 샘플)을 넣는다. _dir_lock 안에서 부른다."""
    from config.demo import _ensure_demo_data

    template = _ensure_template()
    tmp = "{}.{}.tmp".format(path, uuid.uuid4().hex[:8])
    shutil.copyfile(template, tmp)
    alias = _open_alias(tmp)
    try:
        with _using(alias), transaction.atomic(using=alias):
            if data is None:
                _ensure_demo_data(force=True)
            else:
                _restore(data)
        with connections[alias].cursor() as cursor:
            cursor.execute("PRAGMA user_version = {:d}".format(version))
    finally:
        _close_alias(alias)
    os.replace(tmp, path)


def current_sandbox(request):
    return getattr(request, "demo_sandbox", None)


def start_sandbox(request):
    """체험 로그인: 쿠키에 이전 내용이 있으면 그것을, 없으면 새 방문자 DB 를 쓴다."""
    sandbox = current_sandbox(request)
    if sandbox is None:
        sandbox = Sandbox.create()
        request.demo_sandbox = sandbox
    return sandbox


# ---------------------------------------------------------------- 미들웨어

class DemoSandboxMiddleware:
    """MOA_DEMO=1 일 때만 동작한다.

    - 체험 계정으로 들어오기 전에는 로그인 화면(체험 버튼)만 열린다.
    - admin 은 열지 않는다.
    - 들어온 방문자의 요청은 그 방문자 DB 에서 처리하고, 바뀐 내용을 쿠키에 담는다.
    SessionMiddleware 뒤, AuthenticationMiddleware 앞에 둔다.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not settings.DEMO_MODE:
            return self.get_response(request)

        path = request.path_info
        if path.startswith("/admin"):
            return HttpResponseNotFound()

        snapshot = _read_cookie(request)
        request.demo_sandbox = Sandbox.open(snapshot) if snapshot else None
        if request.demo_sandbox is None and SESSION_KEY in request.session:
            # 방문자 DB 가 없는 로그인은 이어 갈 수 없다 (쿠키가 지워졌거나 바뀜).
            request.session.flush()

        try:
            public = path in (reverse("user:user_login"), reverse("user:user_demo_login")) \
                or path.startswith(settings.STATIC_URL)
            if not public and SESSION_KEY not in request.session:
                response = redirect("user:user_login")
            else:
                response = self.get_response(request)
            sandbox = current_sandbox(request)
            if sandbox is not None:
                sandbox.finish(request, response)
            return response
        finally:
            sandbox = current_sandbox(request)
            if sandbox is not None:
                sandbox.close()
