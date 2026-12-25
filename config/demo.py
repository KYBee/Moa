"""체험(샘플) 사이트 모드.

MOA_DEMO=1 일 때만 동작한다. 실제 사람 정보 없이 가짜 계정과 가짜 주문으로
주요 화면(목록, 상세, 참여, 주문 만들기, 나의 주문)을 눌러 볼 수 있게 한다.
"""
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

DEMO_EMAIL = "demo@example.com"
DEMO_CHAT_ROOM = "https://example.com/moa-demo-chat"

# (이메일, 닉네임) - 모두 가짜 계정이며 비밀번호 로그인은 막혀 있다.
DEMO_USERS = [
    (DEMO_EMAIL, "모아체험"),
    ("mate1@example.com", "야식메이트"),
    ("mate2@example.com", "새내기푸앙"),
    ("mate3@example.com", "기숙사309"),
]


def demo_mode(request):
    """템플릿에서 체험 모드 여부를 알 수 있게 한다."""
    return {"demo_mode": settings.DEMO_MODE}


def _demo_user(email, username):
    from user.models import Participant

    user = Participant.objects.filter(email=email).first()
    if user is None:
        user = Participant(email=email, username=username, is_agree=True)
        # "!" 로 시작하면 비밀번호 로그인이 안 된다. set_unusable_password() 는 값이
        # 매번 달라서, 서버가 여러 개로 떠 DB 가 따로 생기면 쿠키 로그인이 풀린다.
        user.password = "!moa-demo-unusable"
        user.save()
    return user


def _demo_order(store, host, minutes, people, money, place,
                closed=False, days_ago=0, joiners=()):
    from funding.models import Fund
    from order.models import Order

    now = timezone.now()
    order = Order.objects.create(
        store=store,
        host=host,
        target_time=now + timedelta(minutes=minutes),
        order_status=closed,
        target_people=people,
        target_money=money,
        receive_place=place,
        chat_room=DEMO_CHAT_ROOM,
    )
    Fund.objects.create(order=order, participant=host)
    for joiner in joiners:
        Fund.objects.create(order=order, participant=joiner)

    if days_ago:
        # 생성일은 auto_now_add 라서 만든 뒤에 지난 날짜로 바꾼다.
        created = timezone.localdate() - timedelta(days=days_ago)
        Order.objects.filter(pk=order.pk).update(created_at=created, updated_at=created)
    return order


@contextmanager
def _sqlite_lock():
    """SQLite 파일 하나를 여러 서버 프로세스가 같이 쓸 때, 준비 작업을 한 번에 하나만 한다.

    (gunicorn -w 2 로 띄우면 두 프로세스가 동시에 migrate 를 돌려 부팅이 깨졌다.)
    """
    db = settings.DATABASES["default"]
    if fcntl is None or "sqlite" not in db["ENGINE"] or str(db["NAME"]).startswith(":memory:") \
            or "mode=memory" in str(db["NAME"]):
        yield
        return
    with open("{}.lock".format(db["NAME"]), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def ensure_demo_data(force=False):
    """샘플 계정과 샘플 주문을 준비하고 체험 계정을 돌려준다.

    진행 중인 샘플 주문이 시간이 지나 모두 마감됐으면 샘플 주문을 새로 만든다.
    """
    with _sqlite_lock(), transaction.atomic():
        return _ensure_demo_data(force)


def _ensure_demo_data(force):
    from order.models import Order

    users = [_demo_user(email, username) for email, username in DEMO_USERS]
    demo, mate1, mate2, mate3 = users

    samples = Order.objects.filter(chat_room=DEMO_CHAT_ROOM)
    fresh = samples.filter(
        order_status=False,
        target_time__gt=timezone.now() + timedelta(minutes=10),
    ).exists()
    if fresh and not force:
        return demo

    samples.delete()
    # 지난 주문 (나의 주문 모아 보기의 "종료된 펀딩 목록"에 보인다)
    _demo_order("한강 피자", mate3, -20 * 60, "3", "25000", "309관 1층 로비",
                closed=True, days_ago=2, joiners=[demo, mate1])
    _demo_order("푸른 초밥", mate1, -44 * 60, "2", "무관", "308관 정문",
                closed=True, days_ago=3, joiners=[mate2])
    # 진행 중인 주문
    _demo_order("달빛 떡볶이", demo, 3 * 60, "2", "15000", "309관 편의점 앞",
                joiners=[mate2])
    _demo_order("흑석 치킨", mate2, 2 * 60, "4", "무관", "308관 정문",
                joiners=[demo, mate3])
    _demo_order("청룡 마라탕", mate1, 40, "3", "20000", "309관 1층 로비")
    return demo


def bootstrap():
    """체험 모드 + SQLite 일 때, 서버가 뜨면서 테이블과 샘플 데이터를 준비한다.

    서버리스처럼 디스크가 임시인 곳에서는 DB 파일이 매번 새로 생기기 때문이다.
    """
    if not settings.DEMO_MODE:
        return
    if "sqlite" not in settings.DATABASES["default"]["ENGINE"]:
        return
    from django.core.management import call_command

    with _sqlite_lock():
        call_command("migrate", interactive=False, verbosity=0)
        with transaction.atomic():
            _ensure_demo_data(force=False)
