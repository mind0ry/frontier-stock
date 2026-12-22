"""테스트 공통 설정: 앱 import 전에 인증을 끈다(인증 동작은 test_auth.py에서 따로 켜서 검사)."""

import os

os.environ.setdefault("AUTH_DISABLED", "true")
