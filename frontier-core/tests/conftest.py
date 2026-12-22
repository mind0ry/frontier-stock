"""테스트 공통 설정: 앱 import 전에 인증을 끈다(인증 동작은 test_auth.py에서 따로 켜서 검사)."""

import asyncio
import os
import sys

os.environ.setdefault("AUTH_DISABLED", "true")
# psycopg 비동기 모드는 Windows 기본 이벤트 루프(Proactor)를 지원하지 않는다 (실제 실행 환경은 Linux 컨테이너)
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
