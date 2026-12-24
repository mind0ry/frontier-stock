"""통합 테스트 준비: ANALYTICS_TEST_DATABASE_URL이 있을 때만 실행. 테스트 DB에 alembic head를 적용하고 테스트마다 테이블을 비운다.

주의: 운영/개발 DB가 아닌 **전용 테스트 DB**를 지정한다. 이 픽스처는 analytics 전체 테이블을 TRUNCATE 한다.
"""

import os
import pathlib

import pytest

TEST_DB_URL = os.environ.get("ANALYTICS_TEST_DATABASE_URL")
APP_ROOT = pathlib.Path(__file__).resolve().parents[2]


def pytest_collection_modifyitems(items):
    for item in items:
        if "integration" in item.nodeid.split("::")[0]:
            item.add_marker(pytest.mark.integration)
            if not TEST_DB_URL:
                item.add_marker(pytest.mark.skip(reason="ANALYTICS_TEST_DATABASE_URL 미설정"))


@pytest.fixture(scope="session")
def migrated_db():
    from alembic import command
    from alembic.config import Config

    from frontier_analytics.config import get_settings
    from frontier_analytics.db import session_factory, get_engine

    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["ALLOW_SYNTHETIC_PROVIDERS"] = "true"
    for cached in (get_settings, get_engine, session_factory):
        cached.cache_clear()
    command.upgrade(Config(toml_file=str(APP_ROOT / "pyproject.toml")), "head")
    return get_engine()


@pytest.fixture
def client(migrated_db):
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from frontier_analytics.main import app

    with migrated_db.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE issue_playbooks, minute_bars, listed_shares, paper_cash_flows, paper_selections, pattern_studies, paper_dividend_payments, cash_dividends, macro_observations, financial_reports, price_adjustments, paper_corporate_actions, news_item_instruments, news_items, job_schedules, paper_equity_snapshots, analytics_jobs, replay_runs, paper_orders, paper_positions, paper_accounts, backtest_runs, outbox_messages, "
                "market_events, daily_bars, ingestion_runs, instruments"
            )
        )
    return TestClient(app)
