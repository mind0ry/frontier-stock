"""통합 테스트 준비: CORE_TEST_DATABASE_URL이 있을 때만 실행. 테스트 DB에 alembic head를 적용하고 테스트마다 업무·이벤트·대화 테이블을 비운다.

주의: 전용 테스트 DB만 지정한다(replay_comparisons·memory_outbox·decisions·tasks·inbound_events·conversations·messages를 TRUNCATE). memory 연동은 끄고(MEMORY_CONTEXT_ENABLED=false) 실행한다.
비동기 엔진 커넥션이 이벤트 루프에 묶이므로 TestClient는 `with` 블록 하나(같은 루프) 안에서만 사용한다.
"""

import os
import pathlib

import httpx
import pytest

TEST_DB_URL = os.environ.get("CORE_TEST_DATABASE_URL")
APP_ROOT = pathlib.Path(__file__).resolve().parents[2]


def pytest_collection_modifyitems(items):
    for item in items:
        if "integration" in item.nodeid.split("::")[0]:
            item.add_marker(pytest.mark.integration)
            if not TEST_DB_URL:
                item.add_marker(pytest.mark.skip(reason="CORE_TEST_DATABASE_URL 미설정"))


@pytest.fixture(scope="session")
def migrated_db():
    from alembic import command
    from alembic.config import Config

    from frontier_core.config import get_settings
    from frontier_core.db import session_factory, get_engine

    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["MEMORY_CONTEXT_ENABLED"] = "false"
    for cached in (get_settings, get_engine, session_factory):
        cached.cache_clear()
    command.upgrade(Config(toml_file=str(APP_ROOT / "pyproject.toml")), "head")
    # 테스트마다 정리할 때 쓰는 동기 엔진 (같은 URL, psycopg 동기 드라이버)
    from sqlalchemy import create_engine

    return create_engine(get_settings().sqlalchemy_url)


@pytest.fixture
def client(migrated_db):
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from frontier_core.clients.analytics import AnalyticsClient
    from frontier_core.db import session_factory, get_engine
    from frontier_core.main import app

    with migrated_db.begin() as conn:
        conn.execute(text("TRUNCATE control_log, app_settings, replay_comparisons, lesson_checks, lessons, decision_routes, decision_evaluations, policies, meeting_messages, meetings, memory_outbox, decisions, inbound_events, tasks, messages, conversations"))
    # 테스트마다 새 이벤트 루프를 쓰므로 비동기 엔진 캐시를 비운다.
    get_engine.cache_clear()
    session_factory.cache_clear()
    with TestClient(app) as test_client:
        # 없는 서버의 주소를 찾느라 기다리지 않게 한다. 필요한 테스트는 자기 응답으로 바꾼다
        app.state.analytics_client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(lambda _: httpx.Response(503)))
        yield test_client
