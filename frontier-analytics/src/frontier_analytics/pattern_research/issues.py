"""이슈별 대응표(playbook): 어떤 이슈가 난 종목을 다음 장에 사서 어떻게 파는 것이 과거에 가장 나았는지 찾는다.

이슈마다 파는 방법 여섯 가지를 모두 계산하고, 앞 기간(discovery)의 t값이 가장 큰 방법 하나를 고른 뒤
뒤 기간(holdout)에서 그 방법만 확인한다. 뒤 기간의 성적으로 방법을 고르지 않는다.
결과는 같은 기간 전 종목 평균보다 더 번 값에서 비용을 뺀 것이다.
상승장과 하락장(전 종목 평균 지수가 60일 이동평균 아래)에서 실제로 이익이 났는지도 앞 기간으로 정해, 통하던 장에서만 산다.

시점은 모의 계좌(paper_trading/issue_trade.py)와 같다. 가격 이슈는 그 일봉이 나온 다음 거래일의 다음 장(이틀 뒤) 시가에,
공시는 공개된 뒤 첫 장 시가에 산다. 추세가 꺾였는지도 그날 종가로 알게 되어 이틀 뒤 시가에 판다.

과거 계산은 출발점이고, 처음 대응표를 만든 날(live_start)에서 고정한다. 그 뒤에 난 이슈는 돈이 모자라 사지 못한 것까지
모두 여섯 가지 방법으로 가상 매매한 셈으로 기록하고(live), 그 결과로 살 양·파는 방법·살지 말지를 바꾼다(learn).
과거에 버린 이슈도 모의매매에서 뚜렷이 잘되면 쓰고, 멈춘 이슈도 회복하면 다시 쓴다.

이슈마다 함께 남기는 연구: 산 뒤의 평균 움직임(path), 방법별 이익과 손실(methods), 종목 유형(대형·소형 × 출렁임)과 장세별로 가장 나은
방법(contexts), 해마다의 횟수와 성적, 실제 사례(examples). 유형·장세에서 다른 방법이 뒤 기간에도 뚜렷이 나았으면 매매가 그 방법을 쓴다.

등급: confirmed(뒤 기간에서도 뚜렷함) | trial(두 기간 모두 이익이나 우연일 수 있음, 작게 시험)
| avoid(산 뒤 뚜렷이 나쁨) | rejected | insufficient
"""

import math
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

import numpy as np
from sqlalchemy import Boolean, DateTime, String, Uuid, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.errors import DomainError
from frontier_analytics.instruments.service import instrument_names
from frontier_analytics.pattern_research.engine import (
    MIN_BLOCKS, MIN_EVENTS, MIN_YEAR_EVENTS, SIGNAL_LAG, SIGNIFICANCE, WARMUP, Panel, _fill, lag, price_signals, rolling_mean, student_tail,
    universe,
)
from frontier_analytics.pattern_research.service import KST, disclosure_signals, financial_signals, load_panel, signal_label
from frontier_analytics.pattern_research.valuation import valuation_signals
from frontier_analytics.storage.base import Base

# 갑자기 생긴 일만 이슈로 본다. 며칠씩 이어지는 상태(변동성 상위, 1년 수익률 상위 등)는 전 종목 규칙이 다룬다
PRICE_ISSUES = ("jump_up", "jump_down", "volume_up", "volume_down", "year_high")
# 추세 매도(이동평균·모멘텀)의 기준 일수와, 아무리 길어도 파는 날
TREND_WINDOW, TREND_CAP = 20, 30
DAY, HOLD_5, HOLD_20, STOP, SMA, MOMENTUM = "day", "hold_5", "hold_20", "stop", "sma", "momentum"
# 산 값에서 이만큼 내리면 파는 방법(STOP). 종가로 판단하므로 실제 손실은 더 클 수 있다
STOP_LOSS = 0.08
EXITS = {DAY: "당일 매도", HOLD_5: "5거래일 보유 뒤 매도", HOLD_20: "20거래일 보유 뒤 매도",
         STOP: "20거래일 보유, 8% 내리면 손절",
         SMA: "20일 이동평균 아래로 내려가면 매도", MOMENTUM: "20일 전보다 싸지면 매도"}
# 보유가 겹치는 날을 한 묶음으로 셀 때의 길이(거래일). 보유 기간의 상한과 같다
LENGTH = {DAY: 1, HOLD_5: 5, HOLD_20: 20, STOP: 20, SMA: TREND_CAP, MOMENTUM: TREND_CAP}
# 종목 유형과 장세: 이슈가 같아도 맞는 방법이 다른지 따로 본다
CONTEXTS = {"big_calm": "대형, 출렁임 작음", "big_wild": "대형, 출렁임 큼", "small_calm": "소형, 출렁임 작음",
            "small_wild": "소형, 출렁임 큼", "up": "상승장", "down": "하락장"}
TYPES = ("big_calm", "big_wild", "small_calm", "small_wild")
# 유형·장세의 방법을 매매에 쓰려면 뒤 기간에서 넘어야 하는 t값
CONTEXT_T = 2.0
# 산 뒤 움직임을 보여 줄 거래일 (0은 산 날 종가)
PATH_DAYS = (0, 2, 5, 10, 20)
BUY_GRADES = ("confirmed", "trial")
# 과거의 근거를 모의매매 표본(겹치지 않는 묶음) 몇 개의 무게로 칠지. 작을수록 모의매매 결과를 빨리 따라간다 (검증 전 가정)
PRIOR_BLOCKS = 20
# 파는 방법을 바꾸거나, 과거에 버린 이슈를 새로 쓰기에 필요한 모의매매 표본과 t값
SWITCH_BLOCKS, PROMOTE_BLOCKS, PROMOTE_T = 10, 20, 2.0
MAX_SIZE = 1.5
# 전 종목 규칙의 조건: 과거의 무게(20거래일 묶음 수), 고르는 t값, 새 조건을 더하는 데 필요한 모의매매 묶음 수
CONDITION_PRIOR, CONDITION_T, CONDITION_BLOCKS = 10, 2.0, 6
# 하락장으로 보는 기준 (거래일)
MARKET_WINDOW = 60
# 지난 장 전체를 돌려 볼 때 동시에 담는 종목 수 (issue_trade의 기본값과 같다)
SLOTS = 10


class IssuePlaybook(Base):
    __tablename__ = "issue_playbooks"

    # 작업 id와 같다
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    data_source: Mapped[str] = mapped_column(String(50))
    synthetic: Mapped[bool] = mapped_column(Boolean)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB)
    entries: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


@dataclass
class Trades:
    """그 행의 날 시가에 샀을 때. 팔 날이 자료 밖이면 NaN."""

    net: np.ndarray     # 비용을 뺀 수익률
    excess: np.ndarray  # 같은 기간 전 종목 평균보다 더 번 것 (비용 뺌)
    exit: np.ndarray    # 파는 날의 행
    raw: np.ndarray     # excess에서 비용을 빼기 전


def falling_market(panel: Panel, eligible: np.ndarray) -> np.ndarray:
    """그날 장 마감 기준으로 하락장인지: 대상 종목의 평균으로 만든 지수가 60일 이동평균 아래. 앞부분은 거짓."""
    close = _fill(panel.close)
    with np.errstate(invalid="ignore", divide="ignore"):
        daily = np.clip(close[1:] / close[:-1] - 1, -0.3, 0.3)
    kept = eligible[:-1] & ~np.isnan(daily)
    average = np.where(kept, daily, 0).sum(axis=1) / np.maximum(kept.sum(axis=1), 1)
    index = np.cumprod(np.concatenate([[1.0], 1 + average]))[:, None]
    with np.errstate(invalid="ignore"):
        return (index < rolling_mean(index, MARKET_WINDOW))[:, 0]


def trend_broken(close: np.ndarray, how: str) -> np.ndarray:
    """그날 종가로 본 추세 꺾임. close는 빈 날을 채운 것."""
    with np.errstate(invalid="ignore"):
        return close < (rolling_mean(close, TREND_WINDOW) if how == SMA else lag(close, TREND_WINDOW))


def _next_true(flags: np.ndarray) -> np.ndarray:
    """그 행이나 그 뒤에서 처음 참인 행. 없으면 아주 큰 값."""
    result = np.full(flags.shape, 10**9)
    following = np.full(flags.shape[1], 10**9)
    for row in range(len(flags) - 1, -1, -1):
        following = np.where(flags[row], row, following)
        result[row] = following
    return result


def _stopped(close: np.ndarray, opened: np.ndarray) -> np.ndarray:
    """그 행의 시가에 샀을 때 손절로 파는 행. 종가가 산 값보다 STOP_LOSS만큼 낮아진 날의 이틀 뒤다. 없으면 아주 큰 값."""
    result = np.full(close.shape, 10**9)
    with np.errstate(invalid="ignore"):
        floor = opened * (1 - STOP_LOSS)
        for step in range(LENGTH[STOP] - 1, -1, -1):
            rows = np.arange(len(close) - step)
            hit = close[step:] < floor[: len(close) - step]
            result[: len(close) - step] = np.where(hit, (rows + step + SIGNAL_LAG)[:, None], result[: len(close) - step])
    return result


def stock_types(panel: Panel, eligible: np.ndarray, large: np.ndarray) -> np.ndarray:
    """그날 장 마감 기준 종목 유형 (TYPES의 번호). 출렁임은 최근 20거래일 변동이 그날 대상 종목의 가운데 값보다 큰지로 나눈다."""
    close = _fill(panel.close)
    with np.errstate(invalid="ignore", divide="ignore"):
        daily = np.nan_to_num(close / lag(close, 1) - 1)
    spread = rolling_mean(daily**2, 20) - rolling_mean(daily, 20) ** 2
    masked = np.where(eligible, spread, np.nan)
    middle = np.full(len(masked), np.inf)
    filled = np.flatnonzero((~np.isnan(masked)).any(axis=1))
    middle[filled] = np.nanmedian(masked[filled], axis=1)
    with np.errstate(invalid="ignore"):
        wild = spread > middle[:, None]
    return np.where(large, 0, 2) + wild


def simulate_exits(panel: Panel, eligible: np.ndarray, buyable: np.ndarray, fees: float) -> dict[str, Trades]:
    """날마다 모든 종목을 시가에 샀다고 보고 파는 방법별 결과를 낸다. fees는 왕복 수수료·세금."""
    count, columns = panel.open.shape
    close = _fill(panel.close)
    # 거래가 없는 날 팔아야 하면 직전 종가로 본다. 상장폐지 종목은 마지막 거래 가격이 남는다
    price = np.where(np.isnan(panel.open), lag(close, 1), panel.open)
    slip = np.zeros(panel.open.shape) if panel.slippage is None else np.nan_to_num(panel.slippage)
    with np.errstate(invalid="ignore", divide="ignore"):
        step = np.clip(price[1:] / price[:-1] - 1, -0.3, 0.3)
        day_gross = panel.close / panel.open - 1

    def average(values: np.ndarray, members: np.ndarray) -> np.ndarray:
        kept = members & ~np.isnan(values)
        return np.where(kept, values, 0).sum(axis=1) / np.maximum(kept.sum(axis=1), 1)

    market = np.cumprod(np.concatenate([[1.0], 1 + average(step, eligible[:-1])]))
    day_net = np.where(buyable, day_gross - fees - 2 * slip, np.nan)
    rows = np.arange(count)[:, None]
    day_raw = np.where(buyable, day_gross, np.nan) - average(day_gross, buyable)[:, None]
    result = {DAY: Trades(day_net, day_raw - fees - 2 * slip, np.broadcast_to(rows, panel.open.shape), day_raw)}
    for how in (HOLD_5, HOLD_20, STOP, SMA, MOMENTUM):
        leave = np.broadcast_to(rows + LENGTH[how], panel.open.shape)
        if how in (SMA, MOMENTUM):
            leave = np.minimum(_next_true(trend_broken(close, how)) + SIGNAL_LAG, leave)
        elif how == STOP:
            leave = np.minimum(_stopped(close, panel.open), leave)
        inside = leave < count
        at = np.where(inside, leave, 0)
        with np.errstate(invalid="ignore", divide="ignore"):
            gross = np.take_along_axis(price, at, axis=0) / panel.open - 1
        cost = fees + slip + np.take_along_axis(slip, at, axis=0)
        gross = np.where(inside & buyable, gross, np.nan)
        raw = gross - (market[at] / market[rows] - 1)
        result[how] = Trades(gross - cost, raw - cost, leave, raw)
    return result


@dataclass
class Events:
    """이슈 하나가 난 칸들: (행, 열)과 방법별 결과."""

    rows: np.ndarray
    columns: np.ndarray
    net: dict[str, np.ndarray]
    excess: dict[str, np.ndarray]
    raw: dict[str, np.ndarray]


def _events(trades: dict[str, Trades], fired: np.ndarray) -> Events:
    rows, columns = np.nonzero(fired)
    picked = ({how: getattr(t, name)[rows, columns] for how, t in trades.items()} for name in ("net", "excess", "raw"))
    return Events(rows, columns, *picked)


def sample(values: np.ndarray, rows: np.ndarray, start: int, end: int, length: int, strict: bool = True) -> dict[str, Any] | None:
    """[start, end)에 산 거래의 평균과 t값. 같은 날 산 것을 평균 내고, 날을 length씩 끊은 묶음 하나를 표본 하나로 센다.

    strict면 표본이 모자랄 때 None (연구용). 아니면 적어도 준다 (모의매매 기록용).
    """
    kept = (rows >= start) & (rows < end) & ~np.isnan(values)
    count = int(kept.sum())
    if count == 0 or (strict and count < MIN_EVENTS):
        return None
    days, position = np.unique(rows[kept], return_inverse=True)
    daily = np.bincount(position, values[kept]) / np.bincount(position)
    blocks, position = np.unique((days - start) // length, return_inverse=True)
    means = np.bincount(position, daily) / np.bincount(position)
    spread = float(means.std(ddof=1)) if len(means) > 1 else 0.0
    if strict and (len(means) < MIN_BLOCKS or not spread):
        return None
    return {"events": count, "blocks": len(means), "mean": float(means.mean()),
            "t": float(means.mean() / (spread / math.sqrt(len(means)))) if spread else 0.0, "win_rate": float((values[kept] > 0).mean())}


def _until(how: str, end: int) -> int:
    """파는 날이 다음 기간으로 넘어가지 않는 마지막 매수 행."""
    return max(end - LENGTH[how], 0)


def _profile(ev: Events, split: int, live: int) -> dict[str, dict[str, Any]]:
    """방법별 이익과 손실: 뒤 기간의 비용을 뺀 실제 수익률(전 종목 평균을 빼지 않은 것)."""
    result = {}
    for how, net in ev.net.items():
        values = net[(ev.rows >= split) & (ev.rows < _until(how, live)) & ~np.isnan(net)]
        if len(values) < MIN_EVENTS:
            continue
        gains, losses = values[values > 0], values[values <= 0]
        before = sample(ev.excess[how], ev.rows, 0, _until(how, split), LENGTH[how])
        after = sample(ev.excess[how], ev.rows, split, _until(how, live), LENGTH[how])
        result[how] = {
            "discovery": before and before["mean"], "holdout": after and after["mean"], "net": float(values.mean()),
            "win_rate": float(len(gains) / len(values)), "average_gain": float(gains.mean()) if len(gains) else 0.0,
            "average_loss": float(losses.mean()) if len(losses) else 0.0, "worst": float(np.quantile(values, 0.05))}
    return result


def _contexts(ev: Events, members: dict[str, np.ndarray], split: int, live: int) -> dict[str, dict[str, Any]]:
    """유형·장세마다 앞 기간에서 가장 나은 방법과 뒤 기간의 확인."""
    result = {}
    for name, inside in members.items():
        rows = ev.rows[inside]
        found = {how: value for how in ev.excess
                 if (value := sample(ev.excess[how][inside], rows, 0, _until(how, split), LENGTH[how])) is not None}
        if not found:
            continue
        best = max(found, key=lambda how: found[how]["t"])
        after = sample(ev.excess[best][inside], rows, split, _until(best, live), LENGTH[best])
        result[name] = {"exit": best, "discovery": found[best]["mean"], "holdout": after and after["mean"],
                        # 앞 기간에서 어떤 방법으로도 이익이 나지 않은 유형은 사지 않는다
                        "fits": found[best]["mean"] > 0, "use": bool(after and found[best]["t"] >= CONTEXT_T and after["t"] >= CONTEXT_T)}
    return result


def judge(ev: Events, split: int, live: int, years: np.ndarray, falling: np.ndarray, kinds: np.ndarray) -> dict[str, Any]:
    """이슈 하나의 파는 방법을 앞 기간에서 고르고 뒤 기간의 값을 붙인다. 등급은 grade가 매긴다. live부터의 자료는 보지 않는다."""
    down, kind = falling[ev.rows], kinds[ev.rows, ev.columns]
    members = {**{name: kind == n for n, name in enumerate(TYPES)}, "up": ~down, "down": down}
    past = ev.rows < live
    counted = {str(y): int(n) for y, n in zip(*np.unique(years[ev.rows[past]], return_counts=True), strict=True)}
    study = {"events": int(past.sum()), "events_by_year": counted, "methods": _profile(ev, split, live),
             "contexts": _contexts(ev, members, split, live)}
    tested = {how: value for how in ev.excess
              if (value := sample(ev.excess[how], ev.rows, 0, _until(how, split), LENGTH[how])) is not None}
    if not tested:
        return study | {"exit": None, "grade": "insufficient"}
    # t값은 평균을 흔들림으로 나눈 것이라, 많이 벌면서 덜 흔들리는(크게 잃지 않는) 방법이 뽑힌다
    best = max(tested, key=lambda how: tested[how]["t"])
    before = tested[best]
    after = sample(ev.excess[best], ev.rows, split, _until(best, live), LENGTH[best])
    plain = sample(ev.net[best], ev.rows, split, _until(best, live), LENGTH[best])
    # 장세별로 실제로 이익이 났는지(비용을 뺀 수익률). 앞 기간으로 정한다. 하락장 사례가 모자라면 하락장에서는 사지 않는다
    works = {}
    for name in ("up", "down"):
        seen = sample(ev.net[best][members[name]], ev.rows[members[name]], 0, _until(best, split), LENGTH[best])
        works[name] = seen["mean"] > 0 if seen else name == "up"
    # 산 뒤 뚜렷이 나쁜 이슈: 흔한 보유 기간(5거래일) 하나로, 비용을 빼기 전 값으로 본다 (비용을 빼면 아무 효과가 없어도 나쁘게 나온다)
    bad = sample(ev.raw[HOLD_5], ev.rows, 0, _until(HOLD_5, split), LENGTH[HOLD_5])
    bad_after = sample(ev.raw[HOLD_5], ev.rows, split, _until(HOLD_5, live), LENGTH[HOLD_5])
    harmful = bool(bad and bad_after and bad["t"] < 0 and bad_after["t"] < 0
                   and student_tail(-bad["t"], bad["blocks"] - 1) <= SIGNIFICANCE
                   and student_tail(-bad_after["t"], bad_after["blocks"] - 1) <= SIGNIFICANCE)
    by_year = {}
    for year in counted:
        there = past & (years[ev.rows] == int(year)) & ~np.isnan(ev.excess[best])
        if there.sum() >= MIN_YEAR_EVENTS:
            by_year[year] = float(ev.excess[best][there].mean())
    return study | {
        "exit": best, "discovery": before, "holdout": after, "net": None if plain is None else plain["mean"],
        # 여러 방법 가운데 가장 좋은 것을 골랐으므로 그만큼 기준을 높인다
        "found": before["t"] > 0 and student_tail(before["t"], before["blocks"] - 1) <= SIGNIFICANCE / len(tested),
        "probability": None if after is None else student_tail(after["t"], after["blocks"] - 1), "harmful": harmful,
        "works_in": works, "by_exit": {how: value["mean"] for how, value in tested.items()}, "by_year": by_year,
    }


def average_path(panel: Panel, eligible: np.ndarray, fired: dict[str, np.ndarray], live: int) -> dict[str, dict[str, float]]:
    """이슈별로 산 뒤 며칠째에 전 종목 평균보다 얼마나 더 올랐는지 (비용을 빼기 전)."""
    close = _fill(panel.close)
    with np.errstate(invalid="ignore", divide="ignore"):
        growth = np.clip(close[1:] / close[:-1] - 1, -0.3, 0.3)
        first = close / panel.open - 1
    kept = eligible[:-1] & ~np.isnan(growth)
    market = np.cumprod(np.concatenate([[1.0], 1 + np.where(kept, growth, 0).sum(axis=1) / np.maximum(kept.sum(axis=1), 1)]))
    base = np.array([np.nanmean(first[row][eligible[row]]) if eligible[row].any() else 0.0 for row in range(len(first))])
    result = {}
    for key, mask in fired.items():
        rows, columns = np.nonzero(mask[:live])
        result[key] = {}
        for days in PATH_DAYS:
            inside = rows + days < live
            r, c = rows[inside], columns[inside]
            if len(r) >= MIN_EVENTS:
                own = close[r + days, c] / panel.open[r, c] - 1
                result[key][str(days)] = float(np.nanmean(own - ((1 + base[r]) * market[r + days] / market[r] - 1)))
    return result


def grade(entries: list[dict[str, Any]]) -> None:
    """뒤 기간에서 확인한 이슈 수만큼 기준을 높여 등급을 매긴다."""
    checked = sum(bool(e.get("found")) and e["holdout"] is not None for e in entries)
    for e in entries:
        if e.get("grade"):
            continue
        after = e["holdout"]
        earns = after is not None and after["mean"] > 0 and (e["net"] or 0) > 0
        e["grade"] = ("avoid" if e["harmful"] else "insufficient" if after is None else
                      "confirmed" if e["found"] and earns and e["probability"] <= SIGNIFICANCE / checked else
                      "trial" if earns and e["discovery"]["t"] >= 1 and after["t"] >= 1 else "rejected")


def learn(entry: dict[str, Any], ev: Events, live: int, end: int) -> dict[str, Any]:
    """모의매매 기간의 결과로 이슈의 대응을 고친다. 반환: size(살 양의 배수, 0이면 사지 않음), 지금의 파는 방법, 바뀐 이유.

    방법마다 과거 평균을 PRIOR_BLOCKS개 표본으로 치고 모의매매 표본을 더해 기대값을 낸다. 표본이 쌓일수록 모의매매 쪽으로 간다.
    보유 기간이 길수록 결과가 크게 흔들리므로, 방법끼리는 기대값을 보유 기간의 제곱근으로 나눠 견준다.
    """
    record = {how: s for how, v in ev.excess.items() if (s := sample(v, ev.rows, live, end, LENGTH[how], strict=False))}
    base = {"live": record, "expected": None, "size": 0.0, "change": None}
    if entry["exit"] is None:
        # 과거 사례가 모자란 이슈: 과거 근거 없이 모의매매만으로 판단한다
        past = dict.fromkeys(ev.excess, 0.0)
    else:
        before = ev.rows < live
        past = {how: float(np.nanmean(ev.excess[how][before])) for how in entry["by_exit"]}

    def expect(how: str) -> float:
        seen = record.get(how)
        count = seen["blocks"] if seen else 0
        return (PRIOR_BLOCKS * past[how] + (count * seen["mean"] if seen else 0.0)) / (PRIOR_BLOCKS + count)

    how, change = entry["exit"], None
    # 모의매매에서 실제로 이익이 난 방법으로만 옮긴다. 보유가 긴 방법은 표본이 천천히 쌓여, 그러지 않으면 덜 배운 방법으로 도망간다
    enough = [h for h in past if h in record and record[h]["blocks"] >= SWITCH_BLOCKS and record[h]["mean"] > 0]
    if enough:
        better = max({*enough, *([how] if how else [])}, key=lambda h: expect(h) / math.sqrt(LENGTH[h]))
        if better != how:
            how, change = better, "exit"
    if how is None:
        return base
    expected, seen = expect(how), record.get(how)
    original = past[entry["exit"]] if entry["exit"] else 0.0
    if entry["grade"] in BUY_GRADES:
        size = 0.0 if expected <= 0 else min(expected / original, MAX_SIZE) if original > 0 and change is None else 1.0
        change = "paused" if size == 0 else change or ("grown" if size > 1.1 else "shrunk" if size < 0.9 else None)
        grade_now = entry["grade"]
    else:
        # 과거에 버렸거나 사례가 모자랐던 이슈: 모의매매에서 뚜렷이 잘된 것만 시험으로 올린다
        good = bool(seen) and seen["blocks"] >= PROMOTE_BLOCKS and seen["t"] >= PROMOTE_T and expected > 0
        size, change, grade_now = (1.0, "promoted", "trial") if good else (0.0, None, entry["grade"])
    return base | {"expected": expected, "size": round(size, 3), "change": change, "grade_now": grade_now, "exit_now": how}


def rehearse(trades: dict[str, Trades], signals: dict[str, np.ndarray], entries: list[dict[str, Any]], start: int, end: int,
             falling: np.ndarray, slots: int = SLOTS) -> dict[str, Any]:
    """앞 기간에 배운 것만으로 뒤 기간을 매매했다면. 뒤 기간의 등급은 쓰지 않는다. 자리마다 같은 돈으로 시작한다.

    같은 날 이슈가 자리보다 많으면 앞 기간의 t값이 큰 이슈부터, 같은 이슈 안에서는 종목 순서로 담는다.
    """
    learned = sorted((e for e in entries if e.get("discovery") and e["discovery"]["t"] >= 1), key=lambda e: -e["discovery"]["t"])
    capital, free_from, holding = np.ones(slots), np.zeros(slots, int), [-1] * slots
    curve, count, wins = [], 0, 0
    for row in range(start, end):
        for slot in range(slots):
            if free_from[slot] <= row:
                holding[slot] = -1
        for e in learned:
            open_slots = [s for s in range(slots) if holding[s] < 0]
            if not open_slots:
                break
            if not e["works_in"]["down" if falling[row] else "up"]:
                continue
            trade = trades[e["exit"]]
            for stock in np.flatnonzero(signals[e["signal"]][row] & ~np.isnan(trade.net[row])):
                if not open_slots:
                    break
                if stock in holding:
                    continue
                slot = open_slots.pop(0)
                gain = trade.net[row, stock]
                capital[slot] *= 1 + gain
                # 판 돈은 판 날 다음 장부터 다시 쓴다
                holding[slot], free_from[slot] = int(stock), int(trade.exit[row, stock]) + 1
                count, wins = count + 1, wins + int(gain > 0)
        curve.append(capital.mean())
    values = np.array(curve)
    return {"issues": len(learned), "trades": count, "win_rate": wins / count if count else None,
            "return": float(values[-1] - 1) if len(values) else 0.0,
            "max_drawdown": float((values / np.maximum.accumulate(values) - 1).min()) if len(values) else 0.0}


def build(panel: Panel, signals: dict[str, np.ndarray], eligible: np.ndarray, split: int, fees: float, years: np.ndarray,
          falling: np.ndarray, live: int | None = None, kinds: np.ndarray | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """signals·eligible·falling·kinds는 '살 수 있는 날' 행에 맞춘 것. live는 모의매매를 시작한 행(없으면 아직 시작 전).

    반환: (이슈별 대응, 뒤 기간을 돌려 본 결과).
    """
    buyable = eligible & ~np.isnan(panel.open) & (panel.high > panel.low)
    trades = simulate_exits(panel, eligible, buyable, fees)
    fired = {key: value & buyable for key, value in sorted(signals.items())}
    end = len(panel.open)
    live = end if live is None else live
    kinds = np.zeros(panel.open.shape, int) if kinds is None else kinds
    events = {key: _events(trades, value) for key, value in fired.items()}
    entries = [{"signal": key, **judge(ev, split, live, years, falling, kinds)} for key, ev in events.items()]
    grade(entries)
    paths = average_path(panel, eligible, fired, live)
    for e in entries:
        ev = events[e["signal"]]
        # 하락장에서 통하는지 모르는 새 이슈는 상승장에서만 시험한다
        e.setdefault("works_in", {"up": True, "down": False})
        e.update({"grade_now": e["grade"], "exit_now": e["exit"], "path": paths[e["signal"]], **learn(e, ev, live, end)})
        e["examples"] = _examples(ev, trades, e["exit_now"], live)
    return entries, rehearse(trades, fired, entries, split, live, falling)


def _examples(ev: Events, trades: dict[str, Trades], how: str | None, live: int, count: int = 3) -> list[dict[str, int | float]]:
    """가장 많이 번 사례와 가장 많이 잃은 사례 (과거 기간). 행과 열 번호로 준다."""
    if how is None:
        return []
    net = np.where(ev.rows < _until(how, live), ev.net[how], np.nan)
    order = [n for n in np.argsort(net) if not np.isnan(net[n])]
    picked = dict.fromkeys([*order[::-1][:count], *order[:count]])
    return [{"row": int(ev.rows[n]), "column": int(ev.columns[n]), "sold": int(trades[how].exit[ev.rows[n], ev.columns[n]]),
             "return": float(net[n])} for n in picked]


def context_exit(entry: dict[str, Any], kind: str, market: str) -> tuple[str, str] | None:
    """이 유형의 종목을 이 장세에 살 때의 (파는 방법, 그 근거). 맞지 않는 유형이면 None."""
    found = {name: entry.get("contexts", {}).get(name) for name in (kind, market)}
    if found[kind] is not None and not found[kind]["fits"]:
        return None
    # 모의매매에서 배워 바꾼 방법이 가장 먼저고, 그다음이 뒤 기간에도 뚜렷했던 유형, 장세 순이다
    if entry["change"] not in ("exit", "promoted"):
        for name in (kind, market):
            if found[name] is not None and found[name]["use"]:
                return found[name]["exit"], CONTEXTS[name]
    return entry["exit_now"], "전체"


def learn_conditions(panel: Panel, signals: dict[str, np.ndarray], members: np.ndarray, split: int, live: int) -> list[dict[str, Any]]:
    """전 종목 규칙이 피하거나 먼저 담을 조건. members(거래대금 상위)에 든 종목을 20거래일 들고 있었을 때로 본다.

    과거의 앞뒤 기간에서 모두 나빴으면 피하고(avoid), 비용을 빼고도 모두 좋았으면 먼저 담는다(prefer).
    그 뒤로는 모의매매 기간의 결과를 더해 기대값의 부호가 바뀌면 그만두고, 새로 뚜렷해진 조건은 더한다.
    한 번에 보유하는 기간이 길어 표본이 천천히 쌓이므로 이슈보다 늦게 바뀐다.
    """
    buyable = members & ~np.isnan(panel.open) & (panel.high > panel.low)
    hold = simulate_exits(panel, members, buyable, 0.0)[HOLD_20]
    end, length, result = len(panel.open), LENGTH[HOLD_20], []
    typical = float(np.nanmedian(np.where(members, hold.raw - hold.excess, np.nan))) if members.any() else 0.0
    for key, signal in sorted(signals.items()):
        rows, columns = np.nonzero(signal & buyable)
        values = hold.raw[rows, columns]
        before = sample(values, rows, 0, _until(HOLD_20, split), length)
        after = sample(values, rows, split, _until(HOLD_20, live), length)
        seen = sample(values, rows, live, end, length, strict=False)
        past = (before["mean"] * before["blocks"] + after["mean"] * after["blocks"]) / (before["blocks"] + after["blocks"]) if (
            before and after) else 0.0
        count = seen["blocks"] if seen else 0
        expected = (CONDITION_PRIOR * past + (count * seen["mean"] if seen else 0.0)) / (CONDITION_PRIOR + count)
        origin = None
        if before and after:
            origin = ("avoid" if before["t"] <= -CONDITION_T and after["mean"] < 0 else
                      "prefer" if before["t"] >= CONDITION_T and after["mean"] > typical else None)
        fresh = seen is not None and count >= CONDITION_BLOCKS and abs(seen["t"]) >= CONTEXT_T
        role = origin
        if origin == "avoid" and expected >= 0 or origin == "prefer" and expected <= typical:
            role = None
        elif origin is None and fresh:
            role = "avoid" if expected < 0 else "prefer" if expected > typical else None
        result.append({"signal": key, "role": role, "origin": origin, "past": past if before and after else None,
                       "live": seen and {k: seen[k] for k in ("mean", "events", "blocks")}, "expected": expected})
    return result


def run_playbook(session: Session, playbook_id: uuid.UUID, source: str, split_date: date | None, costs: CostModel, synthetic: bool,
                 synthetic_sources: tuple[str, ...] = ()) -> IssuePlaybook:
    if existing := session.get(IssuePlaybook, playbook_id):
        return existing
    days, ids, panel = load_panel(session, source)
    calendar = np.array(days, "datetime64[D]")
    began = live_start(session, source)
    live = int(np.searchsorted(calendar, np.datetime64(began), side="right")) if began else len(days)
    split = int(np.searchsorted(calendar, np.datetime64(split_date))) if split_date else int(live * 0.6)
    if not WARMUP <= split <= live - 60:
        raise DomainError("split_date must leave at least 250 trading days before and 60 after")
    eligible, large = universe(panel)
    found = {key: lag(value, SIGNAL_LAG) for key, value in price_signals(panel, eligible).items()}
    filings = disclosure_signals(session, days, ids, synthetic) | financial_signals(session, days, ids, synthetic_sources, synthetic)
    signals = {key: value for key, value in found.items() if key in PRICE_ISSUES} | filings
    valued = {key: lag(value, SIGNAL_LAG) for key, value in valuation_signals(
        session, source, days, ids, panel, eligible, synthetic_sources, synthetic).items()}
    conditions = learn_conditions(panel, found | filings | valued, lag(large if large.any() else eligible, SIGNAL_LAG), split, live)
    for c in conditions:
        c["label"] = signal_label(c["signal"])
    fees = float(costs.rate(2 * costs.commission_bps + costs.sell_tax_bps))
    entries, rehearsal = build(panel, signals, lag(eligible, SIGNAL_LAG), split, fees, np.array([d.year for d in days]),
                               lag(falling_market(panel, eligible), SIGNAL_LAG), live,
                               np.maximum(lag(stock_types(panel, eligible, large).astype(float), SIGNAL_LAG), 0).astype(int))
    names = instrument_names(session, {ids[x["column"]] for e in entries for x in e["examples"]})
    for e in entries:
        e["label"], e["exit_label"] = signal_label(e["signal"]), EXITS.get(e["exit"])
        e["exit_now_label"] = EXITS.get(e["exit_now"])
        e["examples"] = [{"instrument_id": ids[x["column"]], "name": names.get(ids[x["column"]]), "bought_on": days[x["row"]].isoformat(),
                          "sold_on": days[x["sold"]].isoformat(), "return": x["return"]} for x in e["examples"]]
    record = IssuePlaybook(
        id=playbook_id, data_source=source, synthetic=synthetic, entries=entries, created_at=datetime.now(timezone.utc),
        summary={"start": days[0].isoformat(), "end": days[-1].isoformat(), "split_date": days[split].isoformat(), "days": len(days),
                 "instruments": len(ids), "rehearsal": rehearsal, "conditions": conditions,
                 # 모의매매로 배우는 기간
                 "live_start": began.isoformat() if began else None, "live_days": len(days) - live,
                 "exits": EXITS, "contexts": CONTEXTS, "changed": sum(e["change"] is not None for e in entries),
                 "counts": {g: sum(e["grade"] == g for e in entries) for g in ("confirmed", "trial", "avoid", "rejected", "insufficient")}})
    session.add(record)
    session.commit()
    return record


def live_start(session: Session, source: str) -> date | None:
    """모의매매로 배우기 시작한 날: 이 출처로 처음 대응표를 만든 날. 이 날까지가 과거이고 그 뒤는 고르는 데 쓰지 않은 새 자료다."""
    first = session.scalar(select(func.min(IssuePlaybook.created_at)).where(IssuePlaybook.data_source == source))
    return first.astimezone(KST).date() if first else None


def learned_conditions(playbook: IssuePlaybook | None) -> dict[str, list[str]] | None:
    """전 종목 규칙에 쓸 (피할 조건, 먼저 담을 조건). 아직 배우지 않았으면 None."""
    conditions = playbook.summary.get("conditions") if playbook else None
    return None if conditions is None else {role: [c["signal"] for c in conditions if c["role"] == role] for role in ("avoid", "prefer")}


def latest_playbook(session: Session, source: str, as_of: datetime | None = None) -> IssuePlaybook | None:
    query = select(IssuePlaybook).where(IssuePlaybook.data_source == source).order_by(IssuePlaybook.created_at.desc()).limit(1)
    return session.scalar(query if as_of is None else query.where(IssuePlaybook.created_at <= as_of))
