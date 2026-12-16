from django.core.management.base import BaseCommand

from config.demo import ensure_demo_data


class Command(BaseCommand):
    help = "체험(샘플) 사이트용 가짜 계정과 가짜 주문을 새로 만든다."

    def handle(self, *args, **options):
        demo = ensure_demo_data(force=True)
        self.stdout.write(self.style.SUCCESS(
            "샘플 데이터를 만들었습니다. 체험 계정: {}".format(demo.username)
        ))
