from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from funding.models import Fund
from user.models import Participant
from .models import Order

KST = timezone.get_fixed_timezone(9 * 60)


def make_user(name):
    return Participant.objects.create_user(
        email="{}@example.com".format(name), username=name, password="pw-for-tests-1!"
    )


def make_order(host, minutes=60, **kwargs):
    fields = dict(
        store="테스트 가게",
        receive_place="309관",
        host=host,
        target_time=timezone.now() + timedelta(minutes=minutes),
        target_people="2",
        target_money="10000",
        chat_room="https://example.com/chat",
    )
    fields.update(kwargs)
    return Order.objects.create(**fields)


def order_post(**kwargs):
    data = {
        "store": "새 가게",
        "target_time": (timezone.localtime() + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
        "target_people": "3",
        "target_money": "20000",
        "receive_place": "308관 정문",
        "chat_room": "https://open.kakao.com/o/test",
    }
    data.update(kwargs)
    return data


class AutoCloseTests(TestCase):
    """README ⑥: 완료 시간이 지나면 구인 완료 상태로 바뀐다."""

    def setUp(self):
        self.host = make_user("host")
        self.expired = make_order(self.host, minutes=-5)
        self.active = make_order(self.host, minutes=30)

    def test_close_expired_only_closes_past_orders(self):
        self.assertEqual(Order.close_expired(), 1)
        self.expired.refresh_from_db()
        self.active.refresh_from_db()
        self.assertTrue(self.expired.order_status)
        self.assertFalse(self.active.order_status)

    def test_order_list_hides_expired_order_by_default(self):
        response = self.client.get(reverse("order:order_list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["orders"]), [self.active])

        response = self.client.get(reverse("order:order_list"), {"status": "0"})
        self.assertEqual(set(response.context["orders"]), {self.active, self.expired})

    def test_order_read_shows_expired_order_as_closed(self):
        self.client.force_login(make_user("guest"))
        response = self.client.get(reverse("order:order_read", args=[self.expired.pk]))
        self.assertContains(response, "진행완료")
        self.assertContains(response, "완료된 주문이라 참여할 수 없습니다.")
        self.assertNotContains(response, "btn__participate\"")


class OrderFormTests(TestCase):
    def setUp(self):
        self.host = make_user("host")
        self.client.force_login(self.host)

    def test_create_order_with_any_people_and_money(self):
        # '무관'을 체크하면 입력칸이 비활성화되어 값이 아예 넘어오지 않는다.
        data = order_post()
        del data["target_people"], data["target_money"]
        response = self.client.post(reverse("order:order_create"), data)
        order = Order.objects.get()
        self.assertRedirects(response, reverse("order:order_read", args=[order.pk]))
        self.assertEqual((order.target_people, order.target_money), ("무관", "무관"))
        self.assertEqual(order.host, self.host)
        self.assertTrue(Fund.objects.filter(order=order, participant=self.host).exists())

    def test_update_order_with_any_people_and_money_saves_무관_not_none(self):
        order = make_order(self.host)
        data = order_post()
        del data["target_people"], data["target_money"]
        response = self.client.post(reverse("order:order_update", args=[order.pk]), data)
        self.assertRedirects(response, reverse("order:order_read", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual((order.target_people, order.target_money), ("무관", "무관"))

    def test_past_target_time_is_rejected_with_message(self):
        past = (timezone.localtime() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        response = self.client.post(reverse("order:order_create"), order_post(target_time=past))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "지금 이후의 날짜와 시간을 입력하세요.")
        self.assertFalse(Order.objects.exists())

    def test_missing_or_bad_chat_room_is_rejected_with_message(self):
        for value in ("", "not a url"):
            response = self.client.post(reverse("order:order_create"), order_post(chat_room=value))
            self.assertContains(response, "오픈채팅방 링크를 주소 형식")
        self.assertFalse(Order.objects.exists())

    def test_target_time_is_read_as_korean_time(self):
        target = (timezone.localtime() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
        self.client.post(reverse("order:order_create"), order_post(target_time=target.strftime("%Y-%m-%dT%H:%M")))
        order = Order.objects.get()
        # 한국 시간 10:00 은 UTC 01:00 이다.
        self.assertEqual(order.target_time.astimezone(KST).hour, 10)
        self.assertEqual(order.target_time.astimezone(timezone.get_fixed_timezone(0)).hour, 1)
        page = self.client.get(reverse("order:order_read", args=[order.pk]))
        self.assertContains(page, "10:00")

    def test_update_form_shows_existing_time(self):
        order = make_order(self.host)
        response = self.client.get(reverse("order:order_update", args=[order.pk]))
        self.assertContains(response, timezone.localtime(order.target_time).strftime("%Y-%m-%dT%H:%M"))

    def test_other_user_cannot_update(self):
        order = make_order(self.host)
        self.client.force_login(make_user("other"))
        response = self.client.post(reverse("order:order_update", args=[order.pk]), order_post(store="해킹"))
        self.assertRedirects(response, reverse("order:order_read", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.store, "테스트 가게")


class EarlyMorningOrderTests(TestCase):
    """예전 CHECK 제약(완료시간 > 생성 '날짜')은 UTC 시각과 한국 날짜를 비교해서
    한국 시간 0~9시 사이 완료 시간을 막았다 (IntegrityError -> 500)."""

    def test_same_day_early_morning_target_time_is_allowed(self):
        order = make_order(make_user("host"), minutes=60 * 24)
        early = datetime.combine(order.created_at, time(8, 40), tzinfo=KST)
        try:
            with transaction.atomic():
                Order.objects.filter(pk=order.pk).update(target_time=early)
        except IntegrityError as e:  # pragma: no cover - 실패 시 메시지
            self.fail("새벽 완료 시간이 DB 제약에 막혔다: {}".format(e))


class HostActionTests(TestCase):
    def setUp(self):
        self.host = make_user("host")
        self.order = make_order(self.host)
        self.client.force_login(self.host)
        self.read_url = reverse("order:order_read", args=[self.order.pk])

    def test_get_delete_and_close_redirect_without_changes(self):
        for name in ("order:order_delete", "order:order_close"):
            response = self.client.get(reverse(name, args=[self.order.pk]))
            self.assertRedirects(response, self.read_url)
        self.order.refresh_from_db()
        self.assertFalse(self.order.order_status)

    def test_post_close_and_delete(self):
        self.client.post(reverse("order:order_close", args=[self.order.pk]))
        self.order.refresh_from_db()
        self.assertTrue(self.order.order_status)

        response = self.client.post(reverse("order:order_delete", args=[self.order.pk]))
        self.assertRedirects(response, reverse("order:order_list"))
        self.assertFalse(Order.objects.exists())

    def test_other_user_cannot_close_or_delete(self):
        self.client.force_login(make_user("other"))
        self.client.post(reverse("order:order_close", args=[self.order.pk]))
        self.client.post(reverse("order:order_delete", args=[self.order.pk]))
        self.order.refresh_from_db()
        self.assertFalse(self.order.order_status)

    def test_anonymous_is_sent_to_login(self):
        self.client.logout()
        for name in ("order:order_read", "order:order_update", "order:order_delete", "order:order_close"):
            response = self.client.get(reverse(name, args=[self.order.pk]))
            self.assertRedirects(response, reverse("user:user_login"))
