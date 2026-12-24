"""이슈 매매 통합 테스트: 대응표대로 사고파는지, 당일형은 단타로 넘기는지, 하락장·피할 이슈·실적 나쁜 이슈를 거르는지,
다른 몫과 섞이지 않는지, 대응표 작업 (실제 PostgreSQL 필요)."""

import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from frontier_analytics.collectors.market import published_at
from frontier_analytics.db import session_factory
from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.paper_trading.allocation import INDEX_ID
from frontier_analytics.paper_trading.service import PAPER_COSTS
from frontier_analytics.paper_trading.strategy_runner import run_strategy
from frontier_analytics.pattern_research.issues import EXITS, IssuePlaybook, run_playbook
from frontier_analytics.providers.data_go_kr import SOURCE

KST = ZoneInfo("Asia/Seoul")
STOCKS, KNOWN = 24, 300
ACCOUNT = {"name": "내 계좌", "currency": "KRW", "initial_cash": "100000000", "strategy": "mix",
           "strategy_params": {"weights": {"issue": 50, "day_trade": 10, "market_pick": 20},
                               "market_pick": {"size": 5, "avoid": []}, "day_trade": {"watch": 6}}}


def _id(n):
    return f"XKRX:{(n + 1) * 10:06}"


def _add(engine, days, price=lambda day, n: 10_000):
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, "
                          "available_at, observed_at, revision) VALUES (:i, :d, :p, :h, :l, :p, :v, 'KRW', false, :s, :a, now(), 1)"),
                     [{"i": i, "d": d, "p": p, "h": p * 1.01, "l": p * 0.99, "v": v, "s": SOURCE, "a": published_at(d)}
                      for d in days for i, p, v in [*((_id(n), price(d, n), 5_000_000 - 100_000 * n) for n in range(STOCKS)),
                                                    (INDEX_ID, 40_000, 1_000_000)]])


@pytest.fixture
def days(migrated_db, client):
    """시세가 있는 KNOWN거래일과 그 뒤 45거래일."""
    found, day = [], date(2024, 1, 2)
    while len(found) < KNOWN + 45:
        if is_session("XKRX", day):
            found.append(day)
        day += timedelta(days=1)
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "VALUES (:i, 'XKRX', :c, :i, 'KRW', :t, true, '{}', :s)"),
                     [{"i": _id(n), "c": _id(n)[5:], "t": "stock", "s": SOURCE} for n in range(STOCKS)]
                     + [{"i": INDEX_ID, "c": INDEX_ID[5:], "t": "etf", "s": SOURCE}])
    _add(migrated_db, found[:KNOWN])
    return found


def _at(day, *clock):
    return datetime.combine(day, time(*clock), KST).astimezone(timezone.utc)


def _disclose(engine, n, category, when, title="공시"):
    item = str(uuid.uuid4())
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO news_items (id, kind, source, external_id, title, url, publisher, category, case_id, published_at, "
                          "date_only, available_at, observed_at, synthetic) VALUES (:id, 'disclosure', 'opendart', :x, :t, 'u', 'p', :c, :id, :a, "
                          "false, :a, now(), false)"), {"id": item, "x": item, "t": title, "c": category, "a": when})
        conn.execute(text("INSERT INTO news_item_instruments VALUES (:id, :i)"), {"id": item, "i": _id(n)})


def _entry(signal, how, grade="confirmed", t=4.0, down=True):
    return {"signal": f"disclosure:{signal}", "label": f"{signal} 이슈", "exit": how, "exit_label": EXITS[how], "grade": grade,
            "discovery": {"t": t}, "works_in": {"up": True, "down": down}, "grade_now": grade, "exit_now": how, "exit_now_label": EXITS[how],
            "expected": 0.01, "size": 0 if grade == "avoid" else 1.0, "change": None}


def _playbook(*entries):
    with session_factory()() as session:
        session.add(IssuePlaybook(id=uuid.uuid4(), data_source=SOURCE, synthetic=False, summary={}, entries=list(entries),
                                  created_at=datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=session.query(IssuePlaybook).count())))
        session.commit()


def _run(account_id, now, part="issue"):
    with session_factory()() as session:
        return run_strategy(session, uuid.UUID(account_id), PAPER_COSTS, (), now, part=part)


def _account(client):
    created = client.post("/api/v1/paper/accounts", json=ACCOUNT)
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _get(client, account_id):
    return client.get(f"/api/v1/paper/accounts/{account_id}").json()


def _issue(client, account_id):
    return _get(client, account_id)["strategy_state"]["issue"]


def test_buys_the_next_open_and_sells_when_the_plan_says(client, migrated_db, days):
    _playbook(_entry("contract", "hold_5"), _entry("dividend", "hold_20", "trial"))
    account_id = _account(client)
    today = days[KNOWN]
    # 장중에 나온 공시 둘과, 이미 지난 장에 살 수 있었던 어제 공시 하나
    _disclose(migrated_db, 10, "contract", _at(today, 10, 0))
    _disclose(migrated_db, 11, "dividend", _at(today, 11, 0))
    _disclose(migrated_db, 12, "contract", _at(days[KNOWN - 1], 16, 0))
    orders = {o["instrument_id"]: o for o in _run(account_id, _at(today, 14, 0))["orders"]}
    assert set(orders) == {_id(10), _id(11)}
    # 몫 5천만 원 ÷ 10자리 = 500만 원, 시험 등급은 절반
    assert 480 <= orders[_id(10)]["quantity"] <= 500 and 240 <= orders[_id(11)]["quantity"] <= 250
    assert _run(account_id, _at(today, 14, 5))["orders"] == []

    # 산 날(KNOWN+1)부터 5거래일 뒤 시가에 판다 → 그 전날 주문한다
    bought = KNOWN + 1
    _add(migrated_db, days[KNOWN:bought + 8])
    for n in range(bought + 1, bought + 4):
        assert _run(account_id, _at(days[n], 14, 0))["orders"] == []
    state = _issue(client, account_id)
    assert state["positions"][_id(10)]["bought_on"] == days[bought].isoformat()
    sold = _run(account_id, _at(days[bought + 4], 14, 0))["orders"]
    assert [(o["instrument_id"], o["side"]) for o in sold] == [(_id(10), "sell")]
    _run(account_id, _at(days[bought + 6], 14, 0))
    state = _issue(client, account_id)
    assert set(state["positions"]) == {_id(11)}
    assert state["closed"][0]["sold_on"] == days[bought + 5].isoformat() and state["closed"][0]["reason"] == EXITS["hold_5"]
    assert state["record"]["disclosure:contract"]["trades"] == 1 and state["record"]["disclosure:contract"]["total"] < 0  # 비용만큼 손해
    parts = {p["key"]: p for p in _get(client, account_id)["allocation"]}
    assert Decimal(parts["issue"]["value"]) > 0 > Decimal(parts["issue"]["profit"])


def test_trend_exit_waits_for_the_break(client, migrated_db, days):
    _playbook(_entry("contract", "sma"))
    account_id = _account(client)
    _disclose(migrated_db, 10, "contract", _at(days[KNOWN], 10, 0))
    _run(account_id, _at(days[KNOWN], 14, 0))
    broken = KNOWN + 10
    _add(migrated_db, days[KNOWN:broken + 4], lambda d, n: 10_000 if n != 10 else 9_000 if d >= days[broken] else 10_500)
    for n in range(KNOWN + 2, broken + 1):
        assert _run(account_id, _at(days[n], 14, 0))["orders"] == [], n
    # 꺾인 날의 종가는 다음 거래일 13시에 나오고, 그다음 장 시가에 판다
    assert [o["side"] for o in _run(account_id, _at(days[broken + 1], 14, 0))["orders"]] == ["sell"]
    assert _issue(client, account_id)["positions"][_id(10)]["selling"] == EXITS["sma"]


def test_stop_loss_and_stock_type_decide_how_to_sell(client, migrated_db, days):
    """대형주에는 유형 연구에서 확인된 손절 방법을 쓰고, 맞지 않는 유형은 사지 않는다."""
    contexts = {"big_calm": {"exit": "stop", "fits": True, "use": True}}
    _playbook(_entry("contract", "hold_20") | {"contexts": contexts},
              _entry("dividend", "hold_20") | {"contexts": {"big_calm": {"exit": "day", "fits": False, "use": False}}})
    account_id = _account(client)
    for n, kind in ((10, "contract"), (11, "dividend")):
        _disclose(migrated_db, n, kind, _at(days[KNOWN], 10, 0))
    # 시험 시장은 종목이 200개보다 적어 모두 소형으로 본다
    small = {"small_calm": contexts["big_calm"]}, {"small_calm": {"exit": "day", "fits": False, "use": False}}
    _playbook(_entry("contract", "hold_20") | {"contexts": small[0]}, _entry("dividend", "hold_20") | {"contexts": small[1]})
    assert [o["instrument_id"] for o in _run(account_id, _at(days[KNOWN], 14, 0))["orders"]] == [_id(10)]
    plan = _issue(client, account_id)["positions"][_id(10)]
    assert (plan["exit"], plan["basis"]) == ("stop", "소형, 출렁임 작음")
    fell = KNOWN + 4
    _add(migrated_db, days[KNOWN:fell + 3], lambda d, n: 9_000 if n == 10 and d >= days[fell] else 10_000)
    assert _run(account_id, _at(days[fell], 14, 0))["orders"] == []
    assert [o["side"] for o in _run(account_id, _at(days[fell + 1], 14, 0))["orders"]] == ["sell"]
    assert _issue(client, account_id)["positions"][_id(10)]["selling"] == "8% 손절"


def test_day_issues_go_to_the_day_trade_watchlist_first(client, migrated_db, days):
    _playbook(_entry("contract", "day"))
    account_id = _account(client)
    _disclose(migrated_db, 20, "contract", _at(days[KNOWN], 16, 0))
    assert _run(account_id, _at(days[KNOWN], 16, 5))["orders"] == []
    _run(account_id, _at(days[KNOWN + 1], 9, 5), "day_trade")
    watch = _get(client, account_id)["strategy_state"]["day_trade"]["watch"]
    assert watch[0] == _id(20) and len(watch) == 6 and watch[1] == _id(0)


def test_skips_bad_issues_falling_markets_and_issues_that_lost_in_practice(client, migrated_db, days):
    _playbook(_entry("contract", "hold_5"), _entry("legal", "hold_5", "avoid"), _entry("dividend", "hold_5", down=False),
              _entry("earnings", "hold_5") | {"size": 0.0, "change": "paused"})
    account_id = _account(client)
    now = _at(days[KNOWN + 4], 14, 0)
    # 시장 전체가 마지막 며칠 동안 빠졌다
    _add(migrated_db, days[KNOWN:KNOWN + 4], lambda d, n: 9_500)
    at = _at(days[KNOWN + 4], 10, 0)
    for n, kind in ((10, "contract"), (11, "contract"), (11, "legal"), (12, "dividend"), (13, "earnings"), (14, "inquiry")):
        _disclose(migrated_db, n, kind, at)
    assert [o["instrument_id"] for o in _run(account_id, now)["orders"]] == [_id(10)]
    state = _issue(client, account_id)
    assert state["market"] == "down" and [p["signal"] for p in state["paused"]] == ["disclosure:earnings"]


def test_monthly_rebalance_leaves_issue_holdings_alone(client, migrated_db, days):
    _playbook(_entry("contract", "hold_20"))
    account_id = _account(client)
    # 거래대금 1위 종목을 이슈 매매가 먼저 산다
    _disclose(migrated_db, 0, "contract", _at(days[KNOWN], 10, 0))
    _run(account_id, _at(days[KNOWN], 14, 0))
    outcome = _run(account_id, _at(days[KNOWN], 14, 1), "market_pick")
    assert _id(0) not in {o["instrument_id"] for o in outcome["orders"]} and len(outcome["orders"]) == 5
    _add(migrated_db, days[KNOWN:KNOWN + 2])
    _run(account_id, _at(days[KNOWN + 2], 14, 0), "market_pick")
    held = {p["instrument_id"] for p in _get(client, account_id)["positions"]}
    assert held == {_id(n) for n in range(6)}
    client.put(f"/api/v1/paper/accounts/{account_id}/allocation", json={"weights": {"issue": 60}})
    _add(migrated_db, days[KNOWN + 2:KNOWN + 3])
    sold = _run(account_id, _at(days[KNOWN + 3], 14, 0), "market_pick")["orders"]
    assert {o["instrument_id"] for o in sold} == {_id(n) for n in range(1, 6)} and {o["side"] for o in sold} == {"sell"}
    # 선정을 다시 해도 이슈 매매의 상태는 남는다
    assert set(_issue(client, account_id)["positions"]) == {_id(0)}


def test_follows_what_paper_trading_taught(client, migrated_db, days):
    """모의매매에서 배운 양과 파는 방법을 따른다."""
    changed = _entry("contract", "hold_20") | {"size": 0.4, "exit_now": "hold_5", "exit_now_label": EXITS["hold_5"], "change": "exit"}
    promoted = _entry("dividend", "hold_20", "rejected") | {"grade_now": "trial", "change": "promoted"}
    _playbook(changed, promoted)
    account_id = _account(client)
    for n, kind in ((10, "contract"), (11, "dividend")):
        _disclose(migrated_db, n, kind, _at(days[KNOWN], 10, 0))
    orders = {o["instrument_id"]: o["quantity"] for o in _run(account_id, _at(days[KNOWN], 14, 0))["orders"]}
    assert 190 <= orders[_id(10)] <= 200 and 240 <= orders[_id(11)] <= 250
    assert _issue(client, account_id)["positions"][_id(10)]["exit"] == "hold_5"


def test_without_a_playbook_nothing_is_bought(client, migrated_db, days):
    account_id = _account(client)
    _disclose(migrated_db, 10, "contract", _at(days[KNOWN], 10, 0))
    outcome = _run(account_id, _at(days[KNOWN], 14, 0))
    assert outcome["orders"] == [] and outcome["skipped"] == "no issue playbook yet"


def test_playbook_job_reads_real_tables(client, migrated_db, days):
    # 연구에는 500거래일이 필요하다: 앞쪽으로 더 채운다
    earlier, day = [], days[0] - timedelta(days=1)
    while len(earlier) < 200:
        if is_session("XKRX", day):
            earlier.append(day)
        day -= timedelta(days=1)
    _add(migrated_db, [*earlier, *days[KNOWN:]])
    _disclose(migrated_db, 1, "contract", _at(days[100], 10, 0))
    with session_factory()() as session:
        record = run_playbook(session, uuid.uuid4(), SOURCE, days[KNOWN - 20], PAPER_COSTS, False)
    body = client.get("/api/v1/issue-playbooks").json()
    assert body[0]["id"] == str(record.id)
    contract = next(e for e in body[0]["entries"] if e["signal"] == "disclosure:contract")
    assert contract["grade"] == "insufficient" and contract["label"] and contract["events"] == 1


def test_relearns_daily_only_when_an_account_uses_it(client, migrated_db, days):
    from frontier_analytics.jobs.handlers import _relearn

    with session_factory()() as session:
        assert _relearn(session, SOURCE) is None
    _account(client)
    _playbook(_entry("contract", "hold_5"))  # 2024년에 배운 묵은 표
    with session_factory()() as session:
        assert _relearn(session, SOURCE) == _relearn(session, SOURCE) is not None
    jobs = [j for j in client.get("/api/v1/jobs").json() if j["kind"] == "issue_playbook"]
    assert len(jobs) == 1
    with session_factory()() as session:
        session.add(IssuePlaybook(id=uuid.uuid4(), data_source=SOURCE, synthetic=False, summary={}, entries=[], created_at=datetime.now(timezone.utc)))
        session.commit()
        assert _relearn(session, SOURCE) is None
