"""직원 정의·설정 단위 테스트: 5명 구성, 주문 권한 부재, 시드 마이그레이션과 catalog 일치, 실거래 플래그 차단."""

import importlib.util
import pathlib

import pytest
from pydantic import ValidationError

from frontier_core.agents.prompts import ROLE_PROMPTS
from frontier_core.config import Settings
from frontier_core.employees.catalog import EMPLOYEES

MIGRATION = pathlib.Path(__file__).resolve().parents[2] / "migrations" / "versions" / "0001_employees_conversations.py"


def _load_migration():
    spec = importlib.util.spec_from_file_location("core_migration_0001", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_five_employees_with_prompts():
    assert len(EMPLOYEES) == 5
    assert {e.role for e in EMPLOYEES} == set(ROLE_PROMPTS)


def test_no_employee_has_order_permission():
    assert not any(p.startswith("order:") for e in EMPLOYEES for p in e.permissions)


def test_seed_matches_catalog():
    seed = {row[0]: (row[1], row[2], row[3], list(row[4])) for row in _load_migration().SEED}
    catalog = {e.id: (e.role, e.display_name, e.responsibilities, list(e.permissions)) for e in EMPLOYEES}
    assert seed == catalog


def test_live_trading_cannot_be_enabled():
    with pytest.raises(ValidationError):
        Settings(live_trading_enabled=True)


def test_sqlalchemy_url_uses_psycopg():
    assert Settings(database_url="postgresql://u:p@h:5432/d").sqlalchemy_url == "postgresql+psycopg://u:p@h:5432/d"
