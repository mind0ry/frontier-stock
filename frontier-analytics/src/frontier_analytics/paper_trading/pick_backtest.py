"""전 종목 규칙 계좌(market_pick)의 빠른 과거 검증: 규칙 조합 여러 개를 같은 자료로 한 번에 돌려 비교한다. 주문·계좌를 만들지 않는 계산이다.

모의 계좌와 같은 순서를 따른다: 그 달 첫 거래일의 자료로 고르고(그 일봉은 다음 거래일 13시에 나온다) 이틀 뒤 시가에 산다.
다음 달 같은 때 바꾼다.
모의 계좌와 다른 점 (빠른 계산을 위한 단순화이며 결과는 어림이다):
- 금액과 정수 주식 수를 다루지 않고 종목마다 같은 비중으로 본다. 거래량 한도, 사지 못하는 비싼 종목, 출금은 반영하지 않는다.
- 사는 날 거래가 없는 종목의 자리는 그 달 현금으로 둔다. 팔 날 거래가 없으면 직전 종가로 판 것으로 본다.
- 비용은 새로 사거나 파는 종목에만 매긴다(수수료, 매도세, 호가 한 칸 이상의 체결 손실). 계속 들고 가는 종목의 비중 맞추기 비용은 0으로 본다.

여러 조합 가운데 과거 성적이 가장 좋은 것을 고르면 우연히 좋았던 조합이 뽑힌다. 그래서 기간을 둘로 나눠 앞 기간(discovery)의 순위와
뒤 기간(holdout)의 성적을 따로 준다. 앞 기간에서 고르고 뒤 기간에서 확인하는 용도다. 피할 조건의 기본값은 2024-02-29까지의 자료로 정했다.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.errors import DomainError
from frontier_analytics.market_regime.rules import classify
from frontier_analytics.paper_trading.market_pick import MarketPick
from frontier_analytics.paper_trading.snapshots import MARKET_BENCHMARKS
from frontier_analytics.pattern_research.engine import LARGE_COUNT, SIGNAL_LAG, WARMUP, Panel, _fill, price_signals, rolling_mean, universe
from frontier_analytics.pattern_research.service import disclosure_signals, financial_signals, load_panel
from frontier_analytics.pattern_research.valuation import valuation_signals
from frontier_analytics.storage.adjustments import adjusted_bars
from frontier_analytics.storage.market_data import DailyBarRecord

MAX_VARIANTS = 40
# 고르는 데 쓰는 250거래일과 여섯 달 남짓의 결과
MIN_DAYS = WARMUP + 150
# 기본 비교: 기준(아무것도 피하지 않음)과, 한 가지씩만 바꾼 조합
DEFAULT_VARIANTS: list[dict[str, Any]] = [
    {"name": "기준 (피하지 않음)", "avoid": []},
    {"name": "피할 조건"},
    {"name": "피할 조건 + 하락장 쉬기", "cash_in_downtrend": True},
    {"name": "기준 + 하락장 쉬기", "avoid": [], "cash_in_downtrend": True},
    {"name": "피할 조건, 10종목", "size": 10},
    {"name": "피할 조건, 30종목", "size": 30},
    {"name": "피할 조건, 5일 동안 피함", "avoid_days": 5},
    *({"name": f"피할 조건 + 먼저 담기: {label}", "prefer": [key]} for key, label in (
        ("valuation:book_cheap", "순자산 대비 쌈"), ("valuation:earnings_cheap", "이익 대비 쌈"), ("valuation:small_cap", "시가총액 하위"),
        ("quarter_winners", "60일 수익률 상위"), ("half_year_winners", "120일 수익률 상위"), ("year_winners", "1년 수익률 상위"),
        ("calm", "변동성 하위"), ("year_high", "1년 최고가"), ("financial:profit_up", "영업이익 급증 발표"))),
    # 두 조건에 모두 걸린 종목이 가장 먼저 담긴다
    {"name": "피할 조건 + 먼저 담기: 순자산 대비 싸고 120일 상위", "prefer": ["valuation:book_cheap", "half_year_winners"]},
    {"name": "피할 조건 + 먼저 담기: 이익 대비 싸고 120일 상위", "prefer": ["valuation:earnings_cheap", "half_year_winners"]},
    {"name": "피할 조건 + 먼저 담기: 변동성 낮고 120일 상위", "prefer": ["calm", "half_year_winners"]},
]


@dataclass
class Market:
    """한 번 읽어 여러 조합이 함께 쓰는 자료."""

    days: list[date]
    panel: Panel
    eligible: np.ndarray
    turnover: np.ndarray
    # 그날 장 마감까지의 자료로 정한 신호 (가격·가치평가)
    daily: dict[str, np.ndarray]
    # 공개된 뒤 처음 열리는 장에 놓인 신호 (공시·재무 발표)
    filings: dict[str, np.ndarray]
    # 날마다 시장 ETF의 추세(bull | bear | sideways)와 종가. ETF 일봉이 없으면 None
    trend: list[str | None]
    etf: np.ndarray | None


def _market_etf(session: Session, source: str, days: list[date]) -> tuple[list[str | None], np.ndarray | None]:
    rows = list(session.scalars(select(DailyBarRecord).where(
        DailyBarRecord.instrument_id == MARKET_BENCHMARKS["KRW"], DailyBarRecord.source == source, DailyBarRecord.adjusted.is_(False),
        DailyBarRecord.trade_date <= days[-1]).order_by(DailyBarRecord.trade_date)))
    if not rows:
        return [None] * len(days), None
    bars = adjusted_bars(session, rows)
    regimes = dict(zip((b.trade_date for b in bars), classify([b.close for b in bars])))
    closes = dict((b.trade_date, float(b.close)) for b in bars)
    series = _fill(np.array([[closes.get(d, np.nan)] for d in days]))[:, 0]
    return [regime.trend if (regime := regimes.get(d)) else None for d in days], series


def prepare(session: Session, source: str, synthetic: bool, synthetic_sources: tuple[str, ...]) -> Market:
    days, ids, panel = load_panel(session, source, min_days=MIN_DAYS)
    eligible, _ = universe(panel)
    daily = price_signals(panel, eligible) | valuation_signals(session, source, days, ids, panel, eligible, synthetic_sources, synthetic)
    filings = disclosure_signals(session, days, ids, synthetic) | financial_signals(session, days, ids, synthetic_sources, synthetic)
    trend, etf = _market_etf(session, source, days)
    return Market(days, panel, eligible, rolling_mean(np.nan_to_num(panel.close) * panel.volume, 20), daily, filings, trend, etf)


def _hits(market: Market, keys: list[str], row: int, days: int) -> np.ndarray:
    """row일에 고를 때 종목마다 keys 가운데 몇 개에 걸렸는지. 발표는 사기 전날 장이 열리기 전까지 나온 것을 본다(모의 계좌와 같다)."""
    found = np.zeros(market.eligible.shape[1], int)
    for key in keys:
        if key in market.daily:
            found += market.daily[key][row - days + 1:row + 1].any(axis=0)
        elif key in market.filings:
            found += market.filings[key][row - days + 1:row + 2].any(axis=0)
    return found


def select_stocks(market: Market, rules: MarketPick, row: int) -> np.ndarray:
    """row일의 자료로 고른 종목의 열 번호 (담는 순서대로)."""
    order = np.argsort(-np.where(market.eligible[row], market.turnover[row], -1.0), kind="stable")
    candidates = order[:min(int(market.eligible[row].sum()), LARGE_COUNT)]
    avoided = _hits(market, rules.avoid, row, rules.avoid_days)
    preferred = _hits(market, rules.prefer, row, rules.avoid_days)
    kept = candidates[avoided[candidates] == 0]
    # 먼저 담을 조건에 많이 걸린 종목부터, 같으면 거래대금 순
    return kept[np.argsort(-preferred[kept], kind="stable")][:rules.size]


def rebalance_rows(days: list[date], first: int) -> list[int]:
    """달마다 첫 거래일의 행 (first부터, 살 날이 자료 안에 있는 것만)."""
    return [row for row in range(max(first, 1), len(days) - SIGNAL_LAG - 1) if days[row].month != days[row - 1].month]


def simulate(market: Market, rules: MarketPick, costs: CostModel, first: int) -> dict[str, Any]:
    """날마다의 평가액 곡선(처음 1)과 요약. 반환의 curve는 first행부터의 값이다."""
    panel, total = market.panel, len(market.days)
    closes = _fill(panel.close)
    fee, tax = float(CostModel.rate(costs.commission_bps)), float(CostModel.rate(costs.sell_tax_bps))
    slip = panel.slippage if panel.slippage is not None else np.full(panel.open.shape, float(CostModel.rate(costs.slippage_bps)))
    curve = np.ones(total)
    value, held, resting, replaced, periods = 1.0, np.array([], int), 0, [], 0
    rows = rebalance_rows(market.days, first)
    for index, row in enumerate(rows):
        entry = row + SIGNAL_LAG
        leave = rows[index + 1] + SIGNAL_LAG if index + 1 < len(rows) else total - 1
        if rules.cash_in_downtrend and market.trend[row] == "bear":
            picks = np.array([], int)
            resting += 1
        else:
            picks = select_stocks(market, rules, row)
        # 사는 날 거래가 없으면 그 자리는 현금
        picks = picks[~np.isnan(panel.open[entry, picks])]
        bought = ~np.isin(picks, held)
        # 다음에 팔 종목은 다음 선정을 알아야 하므로 파는 비용은 다음 차례에 held에서 빠진 것에 매긴다
        sold = held[~np.isin(held, picks)]
        if len(sold):
            # 판 종목의 자리만큼 수수료·매도세·체결 손실을 뺀다 (자리의 크기는 처음 비중으로 어림한다)
            value *= 1 - (fee + tax + float(np.mean(slip[entry, sold]))) * len(sold) / rules.size
        replaced.append(float(bought.mean()) if len(picks) else 0.0)
        periods += 1
        weight = 1 / rules.size
        # 새로 사는 종목만 수수료와 체결 손실만큼 비싸게 산 것으로 본다
        base = panel.open[entry, picks] * (1 + (fee + slip[entry, picks]) * bought)
        cash = 1 - weight * len(picks)
        # 살 날부터 다음에 바꾸는 날 전까지는 종가로, 바꾸는 날은 시가(없으면 직전 종가)로 평가한다
        prices = closes[entry:leave + 1, picks].copy()
        if index + 1 < len(rows):
            prices[-1] = np.where(np.isnan(panel.open[leave, picks]), closes[leave - 1, picks], panel.open[leave, picks])
        inside = cash + weight * np.nansum(prices / base, axis=1) if len(picks) else np.ones(leave - entry + 1)
        curve[entry:leave + 1] = value * inside
        value, held = float(curve[leave]), picks
    start = rows[0] + SIGNAL_LAG if rows else first
    curve[:start] = 1.0
    return {"curve": curve, "start": start, "periods": periods, "resting": resting,
            "turnover": round(float(np.mean(replaced[1:])), 4) if len(replaced) > 1 else None}


def _span(curve: np.ndarray, days: list[date], start: int, end: int) -> dict[str, Any] | None:
    """curve의 [start, end] 구간 성적."""
    if end - start < 20:
        return None
    part = curve[start:end + 1] / curve[start]
    years = (days[end] - days[start]).days / 365.25
    peak = np.maximum.accumulate(part)
    return {"start": days[start].isoformat(), "end": days[end].isoformat(), "return": round(float(part[-1] - 1), 6),
            "yearly_rate": round(float(part[-1] ** (1 / years) - 1), 6) if years > 0 and part[-1] > 0 else None,
            "max_drawdown": round(float((part / peak - 1).min()), 6)}


def _by_year(curve: np.ndarray, days: list[date], start: int) -> dict[str, float]:
    result, row = {}, start
    for end in range(start + 1, len(days) + 1):
        if end == len(days) or days[end].year != days[row].year:
            result[str(days[row].year)] = round(float(curve[end - 1] / curve[max(row - 1, start)] - 1), 6)
            row = end
    return result


def run_backtest(session: Session, source: str, variants: list[dict[str, Any]] | None, start: date | None, split_date: date | None,
                 costs: CostModel, synthetic: bool, synthetic_sources: tuple[str, ...]) -> dict[str, Any]:
    variants = variants or DEFAULT_VARIANTS
    market = prepare(session, source, synthetic, synthetic_sources)
    days, calendar = market.days, np.array(market.days, "datetime64[D]")
    first = max(WARMUP, int(np.searchsorted(calendar, np.datetime64(start))) if start else 0)
    if len(rebalance_rows(days, first)) < 6:
        raise DomainError("needs at least six monthly changes after the first 250 trading days")
    known = {*market.daily, *market.filings}
    results, begin = [], None
    for item in variants:
        name = str(item.get("name") or f"조합 {len(results) + 1}")[:100]
        try:
            rules = MarketPick(**{k: v for k, v in item.items() if k != "name"})
        except (ValueError, TypeError) as exc:
            raise DomainError(f"invalid variant {name}: {exc}") from exc
        missing = sorted({*rules.avoid, *rules.prefer} - known)
        if missing and set(missing) & set(rules.prefer):
            # 먼저 담을 조건의 자료가 없으면 그 조합은 다른 조합과 같아져 비교가 무의미하다
            results.append({"name": name, "params": rules.params, "missing": missing, "all": None, "discovery": None, "holdout": None})
            continue
        outcome = simulate(market, rules, costs, first)
        curve, begin = outcome["curve"], outcome["start"]
        split = int(np.searchsorted(calendar, np.datetime64(split_date))) if split_date else begin + int((len(days) - begin) * 0.6)
        split = min(max(split, begin), len(days) - 1)
        results.append({
            "name": name, "params": rules.params, "missing": missing, "periods": outcome["periods"], "resting": outcome["resting"],
            "turnover": outcome["turnover"], "all": _span(curve, days, begin, len(days) - 1),
            "discovery": _span(curve, days, begin, split), "holdout": _span(curve, days, split, len(days) - 1),
            "by_year": _by_year(curve, days, begin),
        })
    done = [r for r in results if r["all"]]
    if begin is None or not done:
        raise DomainError("no variant could be tested: the conditions it prefers have no data")
    market_etf = None
    if market.etf is not None and not np.isnan(market.etf[begin]):
        split = int(np.searchsorted(calendar, np.datetime64(done[0]["holdout"]["start"]))) if done[0]["holdout"] else len(days) - 1
        market_etf = {"instrument_id": MARKET_BENCHMARKS["KRW"], "all": _span(market.etf, days, begin, len(days) - 1),
                      "discovery": _span(market.etf, days, begin, split), "holdout": _span(market.etf, days, split, len(days) - 1),
                      "by_year": _by_year(market.etf, days, begin)}
    return {"data_source": source, "synthetic": synthetic, "start": days[begin].isoformat(), "end": days[-1].isoformat(),
            "instruments": int(market.eligible.shape[1]), "variants": results, "market": market_etf,
            "note": "discovery 기간의 성적으로 고르고 holdout 기간으로 확인한다. 비용은 새로 사고파는 종목에만 매긴 어림값이다."}
