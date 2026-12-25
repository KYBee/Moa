import re

from django.test import TestCase
from django.urls import reverse

from order.models import Order
from order.tests import make_order, make_user
from .models import Fund


class JoinOrderTests(TestCase):
    """README ⑤: 참여하면 오픈채팅방 주소가 보인다. 끝난 주문과 중복 참여는 막는다."""

    def setUp(self):
        self.host = make_user("host")
        self.guest = make_user("guest")
        self.order = make_order(self.host)
        Fund.objects.create(order=self.order, participant=self.host)
        self.client.force_login(self.guest)
        self.join_url = reverse("funding:funding_create", args=[self.order.pk])
        self.read_url = reverse("order:order_read", args=[self.order.pk])

    def test_join_shows_chat_room(self):
        before = self.client.get(self.read_url)
        self.assertNotContains(before, "https://example.com/chat")

        response = self.client.post(self.join_url)
        self.assertRedirects(response, self.read_url)
        self.assertTrue(Fund.objects.filter(order=self.order, participant=self.guest).exists())
        self.assertContains(self.client.get(self.read_url), "https://example.com/chat")

    def test_join_twice_makes_one_fund(self):
        self.client.post(self.join_url)
        self.client.post(self.join_url)
        self.assertEqual(Fund.objects.filter(order=self.order, participant=self.guest).count(), 1)

    def test_host_join_does_not_duplicate(self):
        self.client.force_login(self.host)
        self.client.post(self.join_url)
        self.assertEqual(Fund.objects.filter(order=self.order, participant=self.host).count(), 1)

    def test_cannot_join_closed_order(self):
        Order.objects.filter(pk=self.order.pk).update(order_status=True)
        self.client.post(self.join_url)
        self.assertFalse(Fund.objects.filter(participant=self.guest).exists())

    def test_cannot_join_expired_order(self):
        expired = make_order(self.host, minutes=-1)
        self.client.post(reverse("funding:funding_create", args=[expired.pk]))
        self.assertFalse(Fund.objects.filter(participant=self.guest).exists())
        expired.refresh_from_db()
        self.assertTrue(expired.order_status)

    def test_get_does_not_join(self):
        self.client.get(self.join_url)
        self.assertFalse(Fund.objects.filter(participant=self.guest).exists())

    def test_anonymous_join_goes_to_login(self):
        self.client.logout()
        response = self.client.post(self.join_url)
        self.assertRedirects(response, reverse("user:user_login"))
        self.assertEqual(Fund.objects.count(), 1)

    def test_cancel_join_only_own_fund(self):
        fund = Fund.objects.create(order=self.order, participant=self.guest)
        host_fund = Fund.objects.get(participant=self.host)
        self.client.post(reverse("funding:funding_delete", args=[host_fund.pk]))
        self.assertTrue(Fund.objects.filter(pk=host_fund.pk).exists())
        self.client.post(reverse("funding:funding_delete", args=[fund.pk]))
        self.assertFalse(Fund.objects.filter(pk=fund.pk).exists())


class MyFundingListTests(TestCase):
    """README ⑦: 나의 주문 모아 보기."""

    def setUp(self):
        self.user = make_user("me")
        other = make_user("other")
        self.active = make_order(other, store="진행 가게")
        self.closed = make_order(other, minutes=-30, store="지난 가게")
        # 참여(Fund) 번호가 주문 번호와 겹치지 않게, 참여 번호를 주문 번호보다 크게 만든다.
        while Fund.objects.create(order=self.active, participant=other).pk <= self.closed.pk:
            pass
        self.fund_active = Fund.objects.create(order=self.active, participant=self.user)
        self.fund_closed = Fund.objects.create(order=self.closed, participant=self.user)
        self.client.force_login(self.user)

    def test_cards_link_to_the_order_not_the_fund(self):
        response = self.client.get(reverse("funding:funding_list"))
        links = set(re.findall(r'href="/order/read/(\d+)"', response.content.decode()))
        self.assertEqual(links, {str(self.active.pk), str(self.closed.pk)})

    def test_status_filter(self):
        url = reverse("funding:funding_list")
        self.assertEqual(self.client.get(url, {"status": "1"}).context["fundings"], [self.fund_active])
        self.assertEqual(self.client.get(url, {"status": "2"}).context["fundings"], [self.fund_closed])
        self.assertEqual(len(self.client.get(url).context["fundings"]), 2)

    def test_anonymous_goes_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("funding:funding_list"))
        self.assertRedirects(response, reverse("funding:funding_login"))
