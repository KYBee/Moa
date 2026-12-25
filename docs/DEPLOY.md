# 실행과 배포

## 로컬에서 실행 (체험 모드)

Python 3.10 이상이 필요하다 (Django 5.2). 저장소 안의 가상환경에만 설치한다.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
DEBUG=1 MOA_DEMO=1 .venv/bin/python manage.py migrate
DEBUG=1 MOA_DEMO=1 .venv/bin/python manage.py seed_demo      # 샘플 계정 4개, 주문 5개
DEBUG=1 MOA_DEMO=1 .venv/bin/python manage.py runserver 127.0.0.1:8000
```

`http://127.0.0.1:8000/user/login` 에서 **체험 계정으로 둘러보기** 를 누르면 가입 없이 들어간다.

테스트:

```bash
SECRET_KEY=test-only .venv/bin/python manage.py test
```

### 설정값

`secret.json`(예전 방식)에 있으면 그 값을, 없으면 환경변수를 쓴다.

| 이름 | 기본값 | 설명 |
|---|---|---|
| `SECRET_KEY` | 없음 (`DEBUG=1` 이면 개발용 값) | 운영에서는 꼭 넣는다 |
| `DEBUG` | 꺼짐 | `1` 이면 켜짐 |
| `MOA_DEMO` | 꺼짐 | `1` 이면 체험 버튼, 샘플 데이터, 쿠키 세션 |
| `DB_ENGINE` | `django.db.backends.sqlite3` | MySQL 은 `django.db.backends.mysql` (PyMySQL 사용) |
| `DB_NAME` | `db.sqlite3` (Vercel 에서는 `/tmp/moa-demo.sqlite3`) | |
| `DB_USER` `DB_PASSWORD` `DB_HOST` `DB_PORT` | 빈 값 | MySQL 일 때 |
| `CSRF_TRUSTED_ORIGINS` | 빈 값 | `https://a.example.com,https://b.example.com` |

## Vercel 무료(Hobby) 배포

공식 문서: <https://vercel.com/docs/frameworks/full-stack/django>,
<https://vercel.com/docs/functions/runtimes/python>, <https://vercel.com/docs/plans/hobby>

문서로 확인한 것 (2026-12-25)
- `manage.py` 가 있으면 Django 로 알아보고, `WSGI_APPLICATION`(`config.wsgi.application`)을 진입점으로 쓴다. `vercel.json` 은 없어도 된다.
- `STATIC_ROOT` 가 있으면 빌드 때 `collectstatic` 을 돌려 정적 파일을 CDN 에서 내보낸다. WhiteNoise 는 배포에서는 쓰이지 않는다.
- Python 은 `.python-version`(이 저장소는 3.12)으로 고른다. 3.12 가 기본이다.
- Hobby 는 무료다. 함수 호출 월 100만 번, 최대 실행 300초, 번들 500MB.
- migrate 는 Vercel 이 돌려 주지 않는다. 체험 모드 + SQLite 면 서버가 뜰 때 `config/demo.py` 의 `bootstrap()` 이 migrate 와 샘플 데이터를 준비한다.

순서 (KYBee 가 직접 할 일, 계정이 필요하다)
1. <https://vercel.com> 에 GitHub 계정으로 가입한다 (Hobby, 무료).
2. **Add New… → Project** 에서 `KYBee/Moa` 를 가져온다. Framework 는 Django 로 잡혀야 한다.
3. Environment Variables 에 넣는다.
   - `SECRET_KEY` : 아무 긴 임의 문자열 (예: `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`)
   - `MOA_DEMO` : `1`
   - 안전하게 같이 넣기 권장: `DB_NAME` = `/tmp/moa-demo.sqlite3`, `CSRF_TRUSTED_ORIGINS` = `https://<프로젝트>.vercel.app`
     (Vercel 이 넣어 주는 `VERCEL` 변수로 자동 처리하지만, 그 변수가 안 보이는 설정이어도 동작하게 하는 값이다.)
4. **Deploy**. PR 을 머지하기 전이면 Production Branch 를 `claude/moa-prototype-eo58a7` 로 두거나, PR 에 생기는 Preview 주소로 먼저 본다.
5. 배포 주소에서 확인: 로그인 화면 → 체험 계정으로 둘러보기 → 목록, 상세, 펀딩 참여(오픈채팅 주소 보임), 나의 주문 모아 보기, 주문 만들기.

알아 둘 한계
- Vercel 함수의 디스크는 임시라서 SQLite 파일이 서버 인스턴스마다 따로 생긴다. 체험 계정과 샘플 주문은 매번 새로 만들어지지만, **직접 가입한 계정이나 새로 만든 주문은 인스턴스가 바뀌면 사라질 수 있다.** 체험용으로만 쓴다.
- 데이터를 오래 남기려면 외부 DB 가 필요하다. MySQL 은 `DB_*` 값만 넣으면 된다(PyMySQL 로 MySQL 8.4 에서 테스트 통과). 외부 DB 는 별도 계정이 필요하다.
- Hobby 플랜의 상업적 이용 제한 여부는 이번에 읽은 문서에서 확인하지 못했다.

## 예전 방식 (EC2 + NGINX + MySQL)

`secret.json` 에 `SECRET_KEY`, `DB_*` 를 넣으면 이전처럼 동작한다. 정적 파일은 WhiteNoise 가 내보내므로 NGINX 설정은 없어도 된다. `gunicorn config.wsgi:application -b 127.0.0.1:8000` 처럼 띄우고 NGINX 가 프록시한다면 `CSRF_TRUSTED_ORIGINS` 에 실제 https 주소를 넣는다.
