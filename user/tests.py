from django.core.management import call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.demo import DEMO_CHAT_ROOM, DEMO_EMAIL, DEMO_USERS, bootstrap, ensure_demo_data
from funding.models import Fund
from order.models import Order
from .models import Participant


class SignupLoginTests(TestCase):
    """README ①: 회원 가입, 로그인, 로그아웃."""

    def test_signup_login_logout(self):
        response = self.client.post(reverse("user:user_signup"), {
            "username": "새내기",
            "email": "new@example.com",
            "password1": "Moa-test-2026!",
            "password2": "Moa-test-2026!",
            "is_agree": "on",
        })
        self.assertRedirects(response, reverse("user:user_signup_success"))

        response = self.client.post(reverse("user:user_login"), {
            "email": "new@example.com", "password": "Moa-test-2026!",
        })
        self.assertRedirects(response, reverse("order:order_list"))
        self.assertIn("_auth_user_id", self.client.session)

        self.client.post(reverse("user:user_logout"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_signup_requires_agreement(self):
        self.client.post(reverse("user:user_signup"), {
            "username": "새내기", "email": "new@example.com",
            "password1": "Moa-test-2026!", "password2": "Moa-test-2026!",
        })
        self.assertFalse(Participant.objects.exists())


class DemoModeTests(TestCase):
    def test_demo_button_hidden_and_login_404_when_off(self):
        self.assertNotContains(self.client.get(reverse("user:user_login")), "체험 계정으로 둘러보기")
        response = self.client.post(reverse("user:user_demo_login"))
        self.assertEqual(response.status_code, 404)

    @override_settings(DEMO_MODE=True)
    def test_demo_login(self):
        self.assertContains(self.client.get(reverse("user:user_login")), "체험 계정으로 둘러보기")
        response = self.client.post(reverse("user:user_demo_login"))
        self.assertRedirects(response, reverse("order:order_list"))
        self.assertEqual(self.client.session["_auth_user_id"], str(Participant.objects.get(email=DEMO_EMAIL).pk))

        response = self.client.get(reverse("order:order_list"))
        self.assertEqual(len(response.context["orders"]), 3)

        response = self.client.get(reverse("funding:funding_list"), {"status": "2"})
        self.assertEqual([f.order.store for f in response.context["fundings"]], ["한강 피자"])

    @override_settings(DEMO_MODE=True)
    def test_get_demo_login_does_not_log_in(self):
        response = self.client.get(reverse("user:user_demo_login"))
        self.assertRedirects(response, reverse("user:user_login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_demo_users_cannot_log_in_with_password(self):
        ensure_demo_data()
        for email, _ in DEMO_USERS:
            user = Participant.objects.get(email=email)
            self.assertFalse(user.has_usable_password())
            for password in ("", "!moa-demo-unusable", "moa-demo-unusable"):
                response = self.client.post(reverse("user:user_login"), {"email": email, "password": password})
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_demo_user_session_hash_is_same_on_every_server(self):
        # 서버마다 DB 가 따로 생겨도 쿠키 로그인이 유지되려면 값이 같아야 한다.
        first = ensure_demo_data().get_session_auth_hash()
        Participant.objects.all().delete()
        self.assertEqual(ensure_demo_data().get_session_auth_hash(), first)


class SeedDemoTests(TestCase):
    def test_seed_demo_creates_sample_users_and_orders(self):
        call_command("seed_demo", stdout=open("/dev/null", "w"))
        self.assertEqual(Participant.objects.count(), 4)
        samples = Order.objects.filter(chat_room=DEMO_CHAT_ROOM)
        self.assertEqual(samples.count(), 5)

        closed = samples.filter(order_status=True)
        self.assertEqual(closed.count(), 2)
        # 지난 주문은 완료 시간이 과거이고, 생성일은 그보다 앞선다.
        for order in closed:
            self.assertLess(order.target_time, timezone.now())
            self.assertLess(order.created_at, timezone.localdate())
        for order in samples.filter(order_status=False):
            self.assertGreater(order.target_time, timezone.now())
        # 호스트도 참여자로 들어가 있다.
        for order in samples:
            self.assertTrue(Fund.objects.filter(order=order, participant=order.host).exists())

    def test_seed_demo_twice_replaces_samples(self):
        call_command("seed_demo", stdout=open("/dev/null", "w"))
        call_command("seed_demo", stdout=open("/dev/null", "w"))
        self.assertEqual(Participant.objects.count(), 4)
        self.assertEqual(Order.objects.count(), 5)

    def test_ensure_demo_data_keeps_fresh_samples(self):
        ensure_demo_data()
        ids = set(Order.objects.values_list("pk", flat=True))
        ensure_demo_data()
        self.assertEqual(set(Order.objects.values_list("pk", flat=True)), ids)

    def test_ensure_demo_data_renews_when_samples_expire(self):
        ensure_demo_data()
        Order.objects.update(order_status=True)
        ensure_demo_data()
        self.assertEqual(Order.objects.filter(order_status=False).count(), 3)

    @override_settings(DEMO_MODE=False)
    def test_bootstrap_does_nothing_when_demo_off(self):
        bootstrap()
        self.assertFalse(Participant.objects.exists())

    @override_settings(DEMO_MODE=True)
    def test_bootstrap_prepares_data_when_demo_on(self):
        bootstrap()
        # 체험 데이터 자동 준비는 SQLite 일 때만 한다 (MySQL 등 실제 DB 는 건드리지 않는다).
        expected = 5 if connection.vendor == "sqlite" else 0
        self.assertEqual(Order.objects.count(), expected)


class StaticFilesTests(TestCase):
    """NGINX 없이 WhiteNoise 가 config/static 을 내보낸다."""

    def test_css_js_img_are_served(self):
        for path in ("/static/css/login.css", "/static/js/order_create.js", "/static/img/login-logo.png"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertGreater(len(b"".join(response.streaming_content)), 0, path)
