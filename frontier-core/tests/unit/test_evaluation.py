"""판단 평가 단위 테스트: 가격 추출·사용 조건, 적중 계산, 직원·검토자 집계, 평가 가능 여부 분류(analytics 대역)."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import httpx
import pytest

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.evaluation.rules import Scored, market_return, parse_quote, rebase, score, summarize, usable_later_quote
from frontier_core.evaluation.service import GIVE_UP_AFTER, _outcome

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)


def _context(close="100", day="2026-12-01", source="kis", synthetic=False, stale=1):
    return {"indicators": {"close": close}, "last_trade_date": day, "data_source": source, "synthetic": synthetic,
            "staleness_days": stale}


def test_parse_quote_requires_price():
    assert parse_quote(_context()).close == D(100)
    for bad in (None, {}, _context(close="0"), _context(close="abc"), _context(close=None), _context(day=None),
                {**_context(), "indicators": {}}):
        assert parse_quote(bad) is None


def test_later_quote_must_be_newer_same_source_and_fresh():
    base = parse_quote(_context())
    assert usable_later_quote(base, _context(day="2026-12-08")).trade_date.day == 8
    for bad in (_context(), _context(day="2026-12-08", source="other"), _context(day="2026-12-08", stale=6)):
        assert usable_later_quote(base, bad) is None


def test_split_between_decision_and_evaluation_is_not_a_loss():
    base, later = parse_quote(_context(close="50000")), parse_quote(_context(close="1100", day="2026-12-08"))
    split = {"ex_date": "2026-12-04", "ratio": "0.02"}
    assert score("BUY", rebase(base, later, [split]), later) == (D("0.1"), True)
    earlier = {"ex_date": "2026-12-01", "ratio": "0.5"}  # 판단일 종가에 이미 반영된 조정
    assert rebase(base, later, [earlier]) == base == rebase(base, later, None)


def test_market_return_needs_same_days_and_source():
    base, later = parse_quote(_context()), parse_quote(_context(day="2026-12-08"))
    start, end = _context(close="200"), _context(close="210", day="2026-12-08")
    assert market_return(base, later, start, end) == D("0.05")
    split = {**_context(close="105", day="2026-12-08"), "price_adjustments": [{"ex_date": "2026-12-03", "ratio": "0.5"}]}
    assert market_return(base, later, start, split) == D("0.05")
    for a, b in ((_context(day="2026-11-30"), end), (start, _context(day="2026-12-07")), (start, _context(day="2026-12-08", source="x")), ({}, end)):
        assert market_return(base, later, a, b) is None


def test_excess_return_flips_for_sell():
    def row(action, market):
        return Scored("cio", None, False, action, 7, D("-0.05"), action == "SELL", None, market)

    (cio,) = summarize([row("SELL", D("-0.08")), row("SELL", None)])["employees"]
    assert cio["market_compared"] == 1 and cio["avg_directional_excess_return"] == -0.03  # 시장이 더 떨어졌다
    assert summarize([row("BUY", None)])["employees"][0]["avg_directional_excess_return"] is None


def test_outcome_compares_with_market():
    def handler(request):
        if "005930" in request.url.path:
            return httpx.Response(200, json=_context(close="120", day="2026-12-08"))
        early = request.url.params["as_of"] < NOW.isoformat()
        return httpx.Response(200, json=_context(close="100", day="2026-12-01") if early else _context(close="105", day="2026-12-08"))

    client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))
    decision = SimpleNamespace(action="BUY", instrument_id="XKRX:005930", as_of=None, created_at=NOW - timedelta(days=7),
                               context_snapshot={"data": _context()})
    done = asyncio.run(_outcome(client, decision, NOW, False, NOW))
    assert (done["benchmark_id"], done["market_return"], done["price_return"]) == ("XKRX:069500", D("0.05"), D("0.2"))


def test_score_by_action():
    base, up = parse_quote(_context()), parse_quote(_context(close="110"))
    assert score("BUY", base, up) == (D("0.1"), True) and score("SELL", base, up) == (D("0.1"), False)
    assert score("WAIT", base, up) == (D("0.1"), None) and score("BUY", base, base)[1] is False


def test_summary():
    def row(action, ret, hit, rejected=False, confidence=None):
        return Scored("cio", "risk-manager", rejected, action, 7, D(ret), hit, confidence)

    out = summarize([row("BUY", "0.10", True, confidence=D("0.8")), row("SELL", "0.04", False),
                     row("BUY", "-0.20", False, rejected=True), row("WAIT", "0.5", None)])
    cio, reviewer = out["employees"][0], out["reviewers"][0]
    assert (cio["evaluated"], cio["directional"], cio["hit_rate"]) == (4, 3, 0.3333)
    assert cio["avg_directional_return"] == pytest.approx(-0.046667) and cio["brier_score"] == 0.04
    assert (reviewer["approved"], reviewer["approved_avg_directional_return"]) == (2, 0.03)
    assert (reviewer["rejected"], reviewer["rejected_avg_directional_return"]) == (1, -0.2)
    assert summarize([]) == {"employees": [], "reviewers": []}


def _evaluate(response, base=None, allow_synthetic=False, now=NOW):
    seen = []

    def handler(request):
        seen.append(dict(request.url.params))
        return response

    client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))
    decision = SimpleNamespace(action="BUY", as_of=None, created_at=NOW - timedelta(days=7), instrument_id="XKRX:005930",
                               context_snapshot={"status": "ok", "data": base or _context()})
    return asyncio.run(_outcome(client, decision, NOW, allow_synthetic, now)), seen


def test_outcome_states():
    later = httpx.Response(200, json=_context(close="120", day="2026-12-08"))
    done, seen = _evaluate(later)
    assert done["status"] == "evaluated" and done["price_return"] == D("0.2") and done["hit"] is True
    assert seen[0]["as_of"] == NOW.isoformat() and seen[0]["include_synthetic"] == "false"
    not_yet = httpx.Response(200, json=_context())
    assert _evaluate(not_yet)[0] is None
    assert _evaluate(not_yet, now=NOW + GIVE_UP_AFTER + timedelta(days=1))[0]["status"] == "no_data"
    assert _evaluate(httpx.Response(404))[0]["status"] == "no_data"
    blocked, seen = _evaluate(later, base=_context(synthetic=True))
    assert blocked["status"] == "no_data" and seen == []
    with pytest.raises(AnalyticsClientError):
        _evaluate(httpx.Response(503))
