"""회의·정책 단위 테스트: 회의 요청 제한(참여 2~5, 라운드 1~3), 정책 값 검증, 모의 주문 한도 검사."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from frontier_core.errors import DomainError
from frontier_core.meetings.schemas import MeetingCreate
from frontier_core.policies.models import Policy
from frontier_core.policies.service import check_paper_order, validate_value


def test_meeting_limits():
    MeetingCreate(topic="t", participants=["cio", "risk-manager"])
    with pytest.raises(ValidationError):
        MeetingCreate(topic="t", participants=["cio"])
    with pytest.raises(ValidationError):
        MeetingCreate(topic="t", participants=["a", "b"], max_rounds=4)
    with pytest.raises(ValidationError):
        MeetingCreate(topic="t", participants=["a", "b", "c", "d", "e", "f"])


def test_risk_paper_value_validation():
    assert validate_value("risk.paper", {"currency": "KRW", "max_order_value": "1000000.00"})["max_order_value"] == "1000000"
    for bad in ({"currency": "EUR", "max_order_value": "1"}, {"currency": "KRW", "max_order_value": "-1"},
                {"currency": "KRW", "max_order_value": "abc"}):
        with pytest.raises(DomainError):
            validate_value("risk.paper", bad)
    assert validate_value("other.key", {"anything": 1}) == {"anything": 1}


def test_check_paper_order():
    policy = Policy(key="risk.paper", version=1, value={"currency": "KRW", "max_order_value": "100000"})
    assert check_paper_order(None, 10, None, None) is None
    assert check_paper_order(policy, 1, Decimal("70000"), "KRW") is None
    assert "exceeds" in check_paper_order(policy, 2, Decimal("70000"), "KRW")
    assert "currency" in check_paper_order(policy, 1, Decimal("100"), "USD")
    assert "unknown" in check_paper_order(policy, 1, None, "KRW")
