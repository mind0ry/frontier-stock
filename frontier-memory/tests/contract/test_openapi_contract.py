"""API 계약 스냅샷 테스트: 현재 앱의 OpenAPI가 contracts/openapi-v1.json과 같은지 확인.

API를 의도적으로 바꿨다면 아래 명령으로 계약 파일을 갱신하고, 하위 호환성 영향을 DECISIONS.md에 기록한다.
    python -m frontier_memory.export_openapi
"""

import json
import pathlib

from frontier_memory.main import app

CONTRACT = pathlib.Path(__file__).resolve().parents[2] / "contracts" / "openapi-v1.json"


def test_openapi_matches_contract():
    assert json.loads(CONTRACT.read_text(encoding="utf-8")) == json.loads(json.dumps(app.openapi()))
