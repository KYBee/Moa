# MOA 프로토타입 마무리 (실행 확인, 테스트, 전후 화면, 배포 준비, PR)

- 작성일: 2026-12-25
- 프로젝트: 이 저장소 (KYBee/Moa)
- 상태: 완료

## 목표

앞 작업자가 문법 검사만 하고 실행하지 않은 코드(브랜치 `claude/moa-prototype-eo58a7`)를 실제로 띄워 확인하고, 테스트와 전후 화면을 붙여 master 로 PR 을 올린다. 체험(샘플) 사이트로 볼 수 있는 상태까지.

## 배경

KYBee(12-16): 사이트는 크게 고치지 말고 README 에 설명돼 있는데 구현 안 된 부분만 조금 구현해서 샘플 사이트로 확인할 수 있는 정도까지. 12-25: 이어서 진행. 설치·빌드는 이 맥미니에서 해도 된다.

## 범위

한다
- 저장소 전용 가상환경(`.venv`)에 설치하고 실행
- Django 5.2 ModelForm 제약 검사, PyMySQL 호환, WhiteNoise 정적 파일, 샘플 주문과 CHECK 제약 확인
- 기능·고친 곳 테스트, 컴퓨터·휴대폰 폭 확인과 전후 그림, 무료 배포 설정과 순서, master 로 PR

하지 않는다
- 머지, 실제 배포, 계정 만들기, 돈 드는 일
- 디자인 큰 변경, 장소 기능, 목록 페이지 나누기 (README 에 없는 기능)

## 완료 조건

- [x] `.venv` 에 requirements 설치, 서버 실행 — 확인: Python 3.12 venv, Django 5.2.20 / PyMySQL 1.2.4 / whitenoise 6.12.0 / gunicorn 27.0.1, `gunicorn -w 3` 로 띄워 모든 화면 200
- [x] ModelForm 제약 검사가 폼을 막지 않음 — 확인: `OrderForm(...).is_valid()` 가 미래·과거·당일 새벽 시간 모두 True (updated_at 이 폼 밖이라 Django 가 제약 검사를 건너뜀). 대신 DB CHECK 제약이 한국 시간 새벽 주문을 막는 버그를 찾아 제거 (결정 기록 1)
- [x] PyMySQL 호환 — 확인: MySQL 8.4 컨테이너(127.0.0.1 전용)에서 migrate 0001~0007 성공, 테스트 44개 통과
- [x] WhiteNoise 정적 파일 — 확인: `user.tests.StaticFilesTests`, gunicorn 에서 `/static/css/*.css` 200, `collectstatic` 154개 성공
- [x] 과거 완료 시간 샘플 주문이 CHECK 제약에 안 걸림 — 확인: `user.tests.SeedDemoTests` (제약을 되돌리면 실패하는 것도 확인)
- [x] 새 기능·고친 곳 테스트 통과 — 확인: `SECRET_KEY=test-only .venv/bin/python manage.py test` 44개 OK (SQLite, MySQL 둘 다). 링크 고침·새벽 제약은 고친 코드를 되돌리면 실패함을 확인
- [x] 컴퓨터(1280)·휴대폰(iPhone 13) 폭으로 눌러 보고 전후 그림 — 확인: Playwright 로 가입·로그인·목록·상세·참여·나의 주문·카드 클릭·삭제 GET·주문 만들기 오류. 이 PR 쪽 콘솔 오류·4xx/5xx 0건. 전 화면은 master 를 따로 띄워 찍음
- [x] 무료 배포 설정과 순서 — 확인: [docs/DEPLOY.md](../docs/DEPLOY.md), Vercel 공식 문서 기준. Vercel 환경 흉내(VERCEL=1)로 collectstatic, /tmp DB, HTTPS 프록시 뒤 CSRF 확인
- [x] master 로 PR, 전후 그림이 PR 에 보임 — 확인: 결과 보고의 PR 링크

## 제약

- 브랜치 `claude/moa-prototype-eo58a7` 에서만 작업, master 에 push·머지 금지
- 서버는 127.0.0.1 에만 띄우고, 직접 띄운 것만 PID 로 끈다

## 멈춰야 하는 경우

- 실제 배포, Vercel 계정·프로젝트 만들기, 외부 DB 가입 → KYBee 에게 묻는다

## 교차 검증

생략: 앞 작업자가 시작한 작업을 이어 하는 것이고, 할 일이 KYBee 의 요청에 정해져 있어 새 기획이 없다. 같은 이유로 스킬 검색도 생략.

## 결정 기록

| 애매했던 점 | 선택 | 이유 | 되돌리는 방법 |
|---|---|---|---|
| CHECK 제약 `target_time > updated_at` 이 `TIME_ZONE=Asia/Seoul` 로 바꾼 뒤 UTC 시각과 한국 날짜를 비교해, 한국 시간 0~9시 완료 시간을 IntegrityError(500)로 막음. 체험 데이터 준비도 0~8시대에 실패 | 마이그레이션 0007 로 제약 제거. "지금 이후" 검사는 원래대로 뷰(`_check_order_form`)에서 | DB 마다 시간대 변환 함수가 달라 제약을 바르게 고치기 어렵고, 같은 검사가 뷰에 이미 있음 | `migrate order 0006` 후 모델에 제약 다시 추가 |
| Django 5.2 는 Python 3.10+ 필요, 시스템 python3 은 3.9 | uv 가 이미 받아 둔 Python 3.12 로 `.venv` 생성, `.python-version` 3.12 | Vercel 기본도 3.12 | `.venv`, `.python-version` 삭제 |
| 체험 계정 `set_unusable_password()` 값이 매번 달라, 서버(인스턴스)마다 DB 가 따로면 쿠키 로그인이 풀림 | 고정값 `!moa-demo-unusable` (앞이 `!` 라 비밀번호 로그인 불가) | Vercel 처럼 인스턴스가 여러 개일 때 체험 로그인 유지 | `config/demo.py` 에서 `set_unusable_password()` 로 되돌림 |
| `gunicorn -w 2` 이상이면 프로세스들이 동시에 migrate 해서 부팅 실패 | 체험 준비(migrate+샘플)를 SQLite 파일 옆 `.lock` 파일 잠금으로 한 번에 하나씩 | 실제로 재현됨, 작은 변경 | `config/demo.py` 의 `_sqlite_lock` 제거 |
| 휴대폰 폭에서 주문 상세의 수정·삭제·완료 버튼이 푸터에 가려짐 (master 부터 있던 문제, 인라인 `height: 75vh`) | 인라인 스타일만 제거 (CSS 에 이미 `min-height: 75vh`) | 디자인 변경 없이 버튼만 보이게 | 템플릿에 인라인 스타일 다시 추가 |
| Vercel HTTPS 프록시 뒤에서 POST 가 CSRF 로 막힐 수 있음 | `VERCEL` 환경변수가 있으면 `SECURE_PROXY_SSL_HEADER`, DB 기본 경로 `/tmp/moa-demo.sqlite3`. `CSRF_TRUSTED_ORIGINS` 환경변수도 받음 | 테스트로 설정 유무에 따른 403/302 확인 | `config/settings.py` 해당 줄 삭제 |
| master 는 Django 3.2 + Python 3.10 이하용 | 전 화면은 별도 worktree 에서 Python 3.11 + Django 3.2.25(같은 3.2 계열 패치판)로 실행, `secret.json` 은 임시 SQLite 값 | 3.2.0 은 3.11 미지원. 화면에는 영향 없는 차이 | — (임시 폴더라 정리함) |
| 전후 그림을 PR 에 보이게 할 곳 | 코드 없는 별도 브랜치 `claude/moa-prototype-screenshots` 에 그림만 올리고 PR 본문에서 링크 | 머지할 코드에 그림 파일이 섞이지 않게 | PR 정리 후 그 브랜치 삭제 |

## 결과 보고

- 결과: 체험 사이트로 끝까지 눌러 볼 수 있는 상태. 테스트 44개(SQLite·MySQL) 통과. PR: https://github.com/KYBee/Moa/pull/9 (머지 안 함)
- 바뀐 것: CHECK 제약 제거(0007), 체험 준비 잠금·고정 비밀번호 값, 주문 상세 인라인 높이 제거, Vercel 대비 설정, 테스트 3개 파일, `docs/DEPLOY.md`, README 실행 안내 한 단락, `.python-version`
- 검증 방법: `manage.py test` (SQLite, MySQL 8.4), `makemigrations --check`, Playwright 로 컴퓨터·휴대폰 폭 클릭 확인과 전후 그림, VERCEL=1 흉내 실행
- 남은 일: Vercel 가입·배포(KYBee), 데이터를 오래 남길지(외부 DB) 결정, 머지
