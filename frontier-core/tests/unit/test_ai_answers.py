"""정해진 형식 답변의 순수 규칙 단위 테스트: JSON 검증, 수량 계산, 학습 종료일 구분, 교훈의 일반성, 재확인 판정, 사례 가림, mock 답변 형식."""

import asyncio
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from frontier_core.academy.lesson_checks import CheckAnswer, chance_rate, conclude, hidden_case, tail_probability
from frontier_core.academy.retrospective import LessonDraft, RetrospectiveAnswer, check_general
from frontier_core.config import Settings
from frontier_core.context.builder import build_task_request
from frontier_core.decisions.ai import DecisionAnswer, order_quantity
from frontier_core.decisions.knowledge import classify
from frontier_core.providers.mock import MockProvider
from frontier_core.tasks.structured import InvalidAnswer, parse_json

BUY = {"action": "BUY", "size_percent": 10, "confidence": 0.6, "rationale": "이유", "evidence": [{"ref": "R1", "note": "근거"}]}


def answer(**changes) -> DecisionAnswer:
    return parse_json(json.dumps({**BUY, **changes}), DecisionAnswer)


def test_only_one_valid_json_object_is_accepted():
    assert answer().action == "BUY"
    assert parse_json(f"```json\n{json.dumps(BUY)}\n```", DecisionAnswer).size_percent == 10
    for content in ("매수하세요", f"답변입니다: {json.dumps(BUY)}", "[]", json.dumps({**BUY, "extra": 1})):
        with pytest.raises(InvalidAnswer):
            parse_json(content, DecisionAnswer)
    for changes in ({"evidence": []}, {"size_percent": None}, {"size_percent": 101}, {"confidence": 1.2}, {"action": "SHORT"},
                    {"action": "WAIT"}, {"evidence": [{"ref": "인터넷", "note": "x"}]}):
        with pytest.raises(InvalidAnswer):
            answer(**changes)
    assert answer(action="WAIT", size_percent=None, evidence=[]).action == "WAIT"


def test_quantity_is_computed_within_cash_and_holdings():
    price, equity = Decimal(100), Decimal(100_000)
    assert order_quantity(answer(), price, equity, Decimal(100_000), 0) == 98  # 10,000 / 102
    assert order_quantity(answer(size_percent=100), price, equity, Decimal(5_000), 0) == 49
    assert order_quantity(answer(action="SELL", size_percent=50), price, equity, Decimal(0), 7) == 3
    assert order_quantity(answer(action="SELL", size_percent=1), price, equity, Decimal(0), 7) == 1
    assert order_quantity(answer(action="HOLD", size_percent=None), price, equity, Decimal(0), 7) is None
    with pytest.raises(InvalidAnswer) as short:
        order_quantity(answer(), price, equity, Decimal(50), 0)
    assert short.value.final
    with pytest.raises(InvalidAnswer):
        order_quantity(answer(action="SELL"), price, equity, Decimal(0), 0)


def test_knowledge_needs_margin_after_cutoff():
    cutoffs = {"m": date(2025, 1, 1)}
    assert classify("m", None, cutoffs) is None
    assert classify("m", datetime(2025, 2, 1, tzinfo=timezone.utc), cutoffs) == "before_cutoff"  # 여유 60일 안
    assert classify("m", datetime(2025, 3, 10, tzinfo=timezone.utc), cutoffs) == "after_cutoff"
    assert classify("other", datetime(2025, 3, 10, tzinfo=timezone.utc), cutoffs) == "unknown"
    assert classify(None, datetime(2025, 3, 10, tzinfo=timezone.utc), cutoffs) == "unknown"


def test_learning_settings_are_read_from_environment(monkeypatch):
    monkeypatch.setenv("AI_MODEL_CUTOFFS", '{"m": "2025-01-01"}')
    monkeypatch.setenv("RETROSPECTIVE_HORIZON_DAYS", "7")
    settings = Settings()
    assert settings.ai_model_cutoffs == {"m": date(2025, 1, 1)} and settings.retrospective_horizon_days == 7
    monkeypatch.setenv("RETROSPECTIVE_HORIZON_DAYS", "10")
    with pytest.raises(ValueError):
        Settings()


def test_lesson_must_be_general():
    good = LessonDraft(rule="거래량이 급증한 뒤 5일 동안 오른 종목은 20일 안에 되돌린다", applies_when="거래량 3배 이상")
    check_general(good, "XKRX:005930", "삼성전자")
    for rule in ("2025년에는 반도체가 시장보다 올랐다", "삼성전자는 급등한 뒤 시장보다 내린다", "3월 5일 이후에는 시장보다 내린다",
                 "005930은 급등한 뒤 시장보다 내린다"):
        with pytest.raises(InvalidAnswer):
            check_general(LessonDraft(rule=rule, applies_when="조건 없음"), "XKRX:005930", "삼성전자")


def test_conclusion_needs_more_than_luck():
    assert tail_probability(0, 5, 0.5) == pytest.approx(1) and tail_probability(5, 5, 0.5) == pytest.approx(1 / 32)

    def calls(hits: int, direction: str = "down") -> list[tuple[str, bool]]:
        return [(direction, i < hits) for i in range(20)]

    assert conclude(calls(16), 0.5, 1)[0] == "confirmed"
    assert conclude(calls(16), 0.5, 20)[0] == "inconclusive"  # 교훈을 많이 만들수록 기준이 높아진다
    assert conclude(calls(9), 0.5, 1)[0] == "refuted"
    # 오르기만 한 기간에 "오른다"만 맞힌 교훈은 확인된 것이 아니다
    assert chance_rate(calls(17, "up"), 0.85) == pytest.approx(0.85)
    assert conclude(calls(17, "up"), 0.85, 1)[0] != "confirmed"


def test_case_hides_name_and_dates():
    report = {"currency": "KRW", "period_end": "2025-03-31", "months": 3, "basis": "consolidated", "revenue": "1", "revenue_growth": None,
              "operating_income": "1", "operating_income_growth": None, "operating_margin": None, "net_income": "1", "debt_ratio": None,
              "source": "opendart", "available_at": "2025-05-16T00:00:00Z"}
    text = "\n".join(hidden_case({"name": "삼성전자", "instrument_id": "XKRX:005930", "currency": "KRW", "last_trade_date": "2025-06-02",
                                  "data_source": "kis", "indicators": {"close": "70000"}, "financials": [report]}))
    assert "[시세]" in text and "[재무]" in text
    assert not any(word in text for word in ("삼성전자", "005930", "2025"))


def test_mock_answers_match_every_format():
    for kind, model in (("decision", DecisionAnswer), ("retrospective", RetrospectiveAnswer), ("lesson_check", CheckAnswer)):
        for i in range(30):
            request = build_task_request("cio", f"업무 {i}", "지시", references=["[R1] XKRX:005930 보유 5주"], response_format=kind)
            parse_json(asyncio.run(MockProvider().generate(request)).content, model)
