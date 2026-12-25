"""체험 사이트(MOA_DEMO=1)의 방문자별 DB 테스트.

서버 인스턴스 두 개(서로 다른 DEMO_SANDBOX_DIR = 서로 다른 DB 파일)를 번갈아 부르며
같은 방문자의 흐름이 이어지는지, 방문자끼리 섞이지 않는지 본다.
"""
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from datetime import timedelta

from django.contrib.auth import SESSION_KEY
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config import sandbox


class _AnyDatabase(frozenset):
    """요청마다 새로 여는 방문자 DB 연결을 테스트가 막지 않게 한다."""

    def __contains__(self, alias):
        return True


class SandboxTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.databases = _AnyDatabase(cls.databases)
        cls._root = tempfile.mkdtemp(prefix="moa-sandbox-test-")
        # 바탕 파일(migrate)은 한 번만 만들고 각 테스트의 폴더로 복사한다.
        cls._template_dir = os.path.join(cls._root, "template")
        with override_settings(DEMO_SANDBOX_DIR=cls._template_dir):
            cls._template = sandbox.prepare_template()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._root, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.dirs = {}
        for name in ("A", "B"):
            path = tempfile.mkdtemp(dir=self._root)
            shutil.copyfile(self._template, os.path.join(path, "template.sqlite3"))
            self.dirs[name] = path
        # 배포(MOA_DEMO=1)와 같게 세션도 쿠키에 담는다.
        demo = override_settings(DEMO_MODE=True, DEMO_SANDBOX_DIR=self.dirs["A"],
                                 SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies")
        demo.enable()
        self.addCleanup(demo.disable)

    @contextmanager
    def on(self, instance):
        """이 안의 요청은 서버 인스턴스 instance('A' 또는 'B')가 받는다."""
        with override_settings(DEMO_SANDBOX_DIR=self.dirs[instance]):
            yield

    def demo_login(self, client, instance="A"):
        with self.on(instance):
            response = client.post(reverse("user:user_demo_login"))
        self.assertRedirects(response, reverse("order:order_list"), fetch_redirect_response=False)
        return response

    def get(self, client, instance, name, *args, **params):
        with self.on(instance):
            return client.get(reverse(name, args=args), params)

    def post(self, client, instance, name, *args, data=None):
        with self.on(instance):
            return client.post(reverse(name, args=args), data or {})

    def stores(self, response):
        return [o.store for o in response.context["orders"]]

    def order_pk(self, client, instance, store):
        response = self.get(client, instance, "order:order_list", status="0")
        return next(o.pk for o in response.context["orders"] if o.store == store)


def order_form(**kwargs):
    data = {
        "store": "새벽 김밥",
        "target_time": (timezone.localtime() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"),
        "target_people": "2",
        "target_money": "9000",
        "receive_place": "309관 로비",
        "chat_room": "https://open.kakao.com/o/demo-visitor",
    }
    data.update(kwargs)
    return data


class SampleDataTests(SandboxTestCase):
    def test_new_visitor_gets_sample_data_for_every_feature(self):
        client = Client()
        self.demo_login(client)
        listing = self.get(client, "A", "order:order_list", status="0")
        orders = {o.store: o for o in listing.context["orders"]}
        self.assertEqual(len(orders), 6)
        me = listing.wsgi_request.user
        self.assertEqual(me.username, "모아체험")
        # 내가 만든 주문, 참여한 주문, 참여할 수 있는 주문, 마감된 주문이 다 있다.
        self.assertEqual(orders["달빛 떡볶이"].host_id, me.pk)
        mine = {f.order.store for f in self.get(client, "A", "funding:funding_list").context["fundings"]}
        self.assertIn("흑석 치킨", mine)
        joinable = [s for s, o in orders.items() if not o.order_status and s not in mine]
        self.assertEqual(sorted(joinable), ["중앙 돈까스", "청룡 마라탕"])
        self.assertEqual(sum(o.order_status for o in orders.values()), 2)

    def test_list_sort_and_filter(self):
        client = Client()
        self.demo_login(client)
        self.assertEqual(len(self.stores(self.get(client, "A", "order:order_list"))), 4)
        by_time = self.stores(self.get(client, "A", "order:order_list", sort="1", status="1"))
        self.assertEqual(by_time[0], "청룡 마라탕")  # 완료 시간이 가장 가까운 주문
        self.assertEqual(len(self.stores(self.get(client, "A", "order:order_list", status="0"))), 6)


class CrossInstanceTests(SandboxTestCase):
    """같은 방문자가 인스턴스 A, B 를 번갈아 거쳐도 한 일이 그대로 이어진다."""

    def test_whole_flow_alternating_instances(self):
        c = Client()
        self.demo_login(c, "A")

        # B 는 이 방문자를 처음 본다 -> 쿠키로 같은 내용을 만든다.
        self.assertEqual(len(self.stores(self.get(c, "B", "order:order_list"))), 4)

        # 주문 만들기(B) -> 상세(A)
        response = self.post(c, "B", "order:order_create", data=order_form())
        new_pk = int(re.search(r"/order/read/(\d+)", response["Location"]).group(1))
        read = self.get(c, "A", "order:order_read", new_pk)
        self.assertContains(read, "새벽 김밥")
        self.assertContains(read, "주문 수정")  # 내가 호스트

        # 수정(A) -> 확인(B)
        self.post(c, "A", "order:order_update", new_pk, data=order_form(store="새벽 김밥집", target_money=""))
        read = self.get(c, "B", "order:order_read", new_pk)
        self.assertContains(read, "새벽 김밥집")
        self.assertContains(read, "무관")

        # 펀딩 참여(B) -> 나의 주문(A) -> 참여 취소(A) -> 확인(B)
        mala = self.order_pk(c, "B", "청룡 마라탕")
        self.post(c, "B", "funding:funding_create", mala)
        read = self.get(c, "A", "order:order_read", mala)
        self.assertContains(read, "오픈채팅방에 참여하세요.")
        fund = read.context["fund"]
        ing = self.get(c, "A", "funding:funding_list", status="1")
        self.assertIn("청룡 마라탕", [f.order.store for f in ing.context["fundings"]])
        self.post(c, "A", "funding:funding_delete", fund.pk)
        self.assertContains(self.get(c, "B", "order:order_read", mala), "펀딩 참여")

        # 구인 완료(B) -> 종료 목록(A)
        self.post(c, "B", "order:order_close", new_pk)
        self.assertContains(self.get(c, "A", "order:order_read", new_pk), "진행완료")
        done = self.get(c, "A", "funding:funding_list", status="2")
        self.assertIn("새벽 김밥집", [f.order.store for f in done.context["fundings"]])

        # 삭제(A) -> B 에서도 없음
        self.post(c, "A", "order:order_delete", new_pk)
        self.assertEqual(self.get(c, "B", "order:order_read", new_pk).status_code, 404)

        # 로그아웃(B) 뒤에는 들어갈 수 없고, 다시 들어오면(A) 이어서 쓴다.
        self.post(c, "A", "order:order_create", data=order_form(store="다시 올 가게"))
        self.post(c, "B", "user:user_logout")
        self.assertRedirects(self.get(c, "A", "order:order_list"), reverse("user:user_login"),
                             fetch_redirect_response=False)
        self.demo_login(c, "A")
        self.assertIn("다시 올 가게", self.stores(self.get(c, "B", "order:order_list")))

        # 두 인스턴스에 각자 방문자 파일이 생겼다.
        for path in self.dirs.values():
            self.assertTrue(any(n.startswith("visitor-") for n in os.listdir(path)))

    def test_stale_copy_on_instance_is_rebuilt(self):
        c = Client()
        self.demo_login(c, "A")
        self.get(c, "B", "order:order_list")              # B 에 지금 내용의 사본이 생김
        self.post(c, "A", "order:order_create", data=order_form(store="A 에서 만든 가게"))
        # B 의 사본은 한 단계 오래됐다 -> 쿠키로 다시 만들어야 보인다.
        self.assertIn("A 에서 만든 가게", self.stores(self.get(c, "B", "order:order_list")))


class VisitorIsolationTests(SandboxTestCase):
    def test_two_visitors_do_not_mix(self):
        one, two = Client(), Client()
        self.demo_login(one, "A")
        self.demo_login(two, "B")

        response = self.post(one, "A", "order:order_create", data=order_form(store="방문자1 가게"))
        pk = int(re.search(r"/order/read/(\d+)", response["Location"]).group(1))
        self.post(one, "B", "order:order_close", self.order_pk(one, "B", "달빛 떡볶이"))

        for instance in ("A", "B"):
            listing = self.get(two, instance, "order:order_list", status="0")
            self.assertNotIn("방문자1 가게", self.stores(listing))
            self.assertEqual(self.get(two, instance, "order:order_read", pk).status_code, 404)
            ttok = self.order_pk(two, instance, "달빛 떡볶이")
            self.assertContains(self.get(two, instance, "order:order_read", ttok), "진행중")

        # 방문자마다 다른 id 와 다른 DB 파일을 쓴다.
        ids = {sandbox._read_cookie(self.get(c, "A", "order:order_list").wsgi_request)["id"] for c in (one, two)}
        self.assertEqual(len(ids), 2)
        for path in self.dirs.values():
            self.assertEqual(sorted(n for n in os.listdir(path) if n.startswith("visitor-")),
                             sorted("visitor-{}.sqlite3".format(i) for i in ids))

        # 방문자2 의 참여도 방문자1 에게 보이지 않는다.
        mala2 = self.order_pk(two, "A", "청룡 마라탕")
        self.post(two, "A", "funding:funding_create", mala2)
        mala1 = self.order_pk(one, "A", "청룡 마라탕")
        self.assertContains(self.get(one, "A", "order:order_read", mala1), "펀딩 참여")

    def test_tampered_cookie_is_not_trusted(self):
        c = Client()
        self.demo_login(c)
        c.cookies[sandbox.COOKIE] = c.cookies[sandbox.COOKIE].value[:-3] + "abc"
        response = self.get(c, "A", "order:order_list")
        self.assertRedirects(response, reverse("user:user_login"), fetch_redirect_response=False)

    def test_cookie_for_another_visitor_id_cannot_be_forged(self):
        from django.core import signing
        c = Client()
        self.demo_login(c)
        forged = signing.dumps({"fmt": 1, "id": "0" * 16, "v": 1, "d": {"o": [], "f": []}},
                               salt=sandbox.COOKIE_SALT, key="not-the-secret", compress=True)
        c.cookies[sandbox.COOKIE] = forged
        self.assertRedirects(self.get(c, "A", "order:order_list"), reverse("user:user_login"),
                             fetch_redirect_response=False)


class DemoOnlyAccessTests(SandboxTestCase):
    """체험 사이트는 체험 계정으로만 들어온다."""

    def test_anonymous_only_sees_demo_login(self):
        c = Client()
        for name in ("order:order_list", "order:order_create", "funding:funding_list",
                     "user:user_signup", "user:user_signup_success", "funding:funding_login"):
            response = c.get(reverse(name))
            self.assertRedirects(response, reverse("user:user_login"), fetch_redirect_response=False)
        page = c.get(reverse("user:user_login"))
        self.assertContains(page, "체험 계정으로 둘러보기")
        self.assertNotContains(page, 'name="password"')
        self.assertNotContains(page, "js/login.js")  # 없는 입력칸을 찾다 오류가 나지 않게
        self.assertNotContains(page, "회원가입")

    def test_password_login_and_signup_are_refused(self):
        from user.models import Participant
        c = Client()
        before = Participant.objects.count()
        c.post(reverse("user:user_signup"), {
            "username": "가입시도", "email": "try@example.com",
            "password1": "Moa-test-2026!", "password2": "Moa-test-2026!", "is_agree": "on"})
        response = c.post(reverse("user:user_login"), {"email": "demo@example.com", "password": "x"})
        self.assertContains(response, "체험 계정으로만")
        self.assertNotIn(SESSION_KEY, c.session)
        self.assertEqual(Participant.objects.count(), before)

        self.demo_login(c)
        for name in ("user:user_signup", "user:user_signup_success", "funding:funding_login"):
            self.assertEqual(c.get(reverse(name)).status_code, 404, name)

    def test_admin_is_closed(self):
        c = Client()
        self.assertEqual(c.get("/admin/").status_code, 404)
        self.demo_login(c)
        self.assertEqual(c.get("/admin/").status_code, 404)
        self.assertEqual(c.get("/admin/login/").status_code, 404)

    def test_static_files_still_served(self):
        response = Client().get("/static/css/login.css")
        self.assertEqual(response.status_code, 200)


class LimitsTests(SandboxTestCase):
    def test_order_limit_and_cookie_size(self):
        from django.conf import settings
        c = Client()
        self.demo_login(c)
        long_url = "https://open.kakao.com/o/" + "x7Qz9" * 34  # 200자 가까운 링크
        for i in range(settings.DEMO_MAX_ORDERS - 6):
            self.post(c, "A", "order:order_create",
                      data=order_form(store="아주긴가게이름{:02d}번 김밥천국 흑석점".format(i),
                                      receive_place="309관 1층 편의점 앞 벤치 옆 자전거 거치대", chat_room=long_url))
        response = self.post(c, "A", "order:order_create", data=order_form(store="한도 넘는 가게"))
        self.assertContains(response, "까지만 둘 수 있습니다")
        # 한도까지 채워도 쿠키에 담기고, 다른 인스턴스에서 그대로 보인다.
        chunks = [k for k in c.cookies if k.startswith(sandbox.COOKIE)]
        self.assertLessEqual(len(chunks), sandbox.COOKIE_MAX_CHUNKS)
        for k in chunks:
            self.assertLess(len(c.cookies[k].value), 4000)
        self.assertEqual(len(self.stores(self.get(c, "B", "order:order_list", status="0"))),
                         settings.DEMO_MAX_ORDERS)

    def test_expired_samples_are_renewed_on_next_demo_login(self):
        from order.models import Order
        c = Client()
        self.demo_login(c)
        self.post(c, "A", "order:order_create", data=order_form(store="내 주문"))
        # 시간이 흘러 샘플이 모두 끝났다고 치고 (방문자 DB 를 직접 고친다)
        snap = sandbox._read_cookie(self.get(c, "A", "order:order_list").wsgi_request)
        with self.on("A"):
            sb = sandbox.Sandbox.open(snap)
            Order.objects.filter(chat_room="https://example.com/moa-demo-chat").update(order_status=True)

            class _R:
                COOKIES = {}
                def is_secure(self):
                    return False
            from django.http import HttpResponse
            resp = HttpResponse()
            sb.finish(_R(), resp)
        for k, morsel in resp.cookies.items():
            c.cookies[k] = morsel.value
        self.assertEqual(self.stores(self.get(c, "B", "order:order_list")), ["내 주문"])
        self.demo_login(c, "B")
        stores = self.stores(self.get(c, "A", "order:order_list"))
        self.assertIn("내 주문", stores)
        self.assertEqual(len(stores), 5)  # 새 샘플 4개 + 내 주문
