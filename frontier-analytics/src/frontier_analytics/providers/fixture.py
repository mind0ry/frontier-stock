"""합성 데이터 공급자(fixture): 네트워크 없이 종목별 시드로 결정론적인 가짜 일봉과 가짜 뉴스·공시·재무·경제지표를 만든다.
개발·테스트·파이프라인 검증 전용.

종목 식별 정보(코드·이름)는 실제 종목이지만 가격·거래량은 전부 가짜다. source="fixture-synthetic"으로 구분된다.
주말만 휴장으로 처리하며 실제 거래소 휴일은 반영하지 않는다. 약 1% 확률의 충격일(±10%, 거래량 4배)이 포함된다.
"""

import hashlib
import random
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from frontier_analytics.fundamentals.models import FinancialReport
from frontier_analytics.instruments.schemas import EXCHANGE_CURRENCY, InstrumentUpsert
from frontier_analytics.macro.models import MacroPoint
from frontier_analytics.normalization.bars import DailyBar, normalize_daily_bar
from frontier_analytics.normalization.news import NewsRecord
from frontier_analytics.providers.base import ProviderError, ProviderInfo
from frontier_analytics.storage.minute_bars import MinuteBar

SOURCE = "fixture-synthetic"

INFO = ProviderInfo(
    name="fixture",
    description="결정론적 합성 일봉 (가짜 가격). 파이프라인 개발·테스트 전용",
    markets=("KR", "US"),
    datasets=("instruments", "daily_bars", "news", "financials", "macro", "minute_bars"),
    synthetic=True,
    requires_api_key=False,
    delay="없음 (합성)",
    rate_limit="없음",
    storage_allowed="해당 없음 (자체 생성 데이터)",
    automated_trading_allowed="금지 (가짜 데이터)",
    verified=True,
    source=SOURCE,
)

_INSTRUMENTS = (
    ("XKRX", "005930", "삼성전자", Decimal("70000")),
    ("XKRX", "000660", "SK하이닉스", Decimal("180000")),
    ("XKOS", "247540", "에코프로비엠", Decimal("200000")),
    ("XNAS", "AAPL", "Apple Inc.", Decimal("190")),
    ("XNAS", "NVDA", "NVIDIA Corporation", Decimal("120")),
)
_CLOSE_TIME = {"KRW": (ZoneInfo("Asia/Seoul"), time(15, 30)), "USD": (ZoneInfo("America/New_York"), time(16, 0))}
# 합성 데이터의 공급 지연 (장 마감 후 이 시간이 지나야 알 수 있다고 가정)
_AVAILABLE_DELAY = timedelta(minutes=30)


class FixtureProvider:
    info = INFO

    def __init__(self, observed_at: datetime | None = None):
        self._observed_at = observed_at

    def list_instruments(self) -> Sequence[InstrumentUpsert]:
        return [
            InstrumentUpsert(exchange=ex, symbol=sym, name=name, source=SOURCE, external_ids={"fixture": sym})
            for ex, sym, name, _ in _INSTRUMENTS
        ]

    def fetch_news(self, start: date, end: date, watch: Sequence[str] = ()) -> Sequence[NewsRecord]:
        """평일마다 삼성전자 가짜 공시 1건과, 같은 사건을 다룬 가짜 기사 2건을 만든다."""
        now = self._observed_at or datetime.now(timezone.utc)
        records = []
        for offset in range((end - start).days + 1):
            day = start + timedelta(days=offset)
            published = datetime.combine(day, time(9), ZoneInfo("Asia/Seoul"))
            if day.weekday() >= 5 or published > now:
                continue
            for kind, key, title in (
                ("disclosure", "d", f"삼성전자 단일판매ㆍ공급계약체결 {day}"),
                ("news", "n1", f"[합성] 삼성전자, 대규모 공급계약 체결 {day}"),
                ("news", "n2", f"삼성전자 대규모 공급계약 체결했다 {day}"),
            ):
                records.append(NewsRecord(
                    kind=kind, source=SOURCE, external_id=f"{key}-{day}", title=title,
                    url=f"https://example.invalid/{key}/{day}", publisher="합성", published_at=published,
                    available_at=published, observed_at=now, listing=("XKRX", "005930") if kind == "disclosure" else None,
                ))
        return records

    def fetch_financials(self, instrument_ids: Sequence[str], since: date) -> Sequence[FinancialReport]:
        """12월 결산을 가정한 가짜 보고서. 분기가 끝나고 45일 뒤 공개되며 전년보다 매출이 10% 늘어난다."""
        now = self._observed_at or datetime.now(timezone.utc)
        reports = []
        for instrument_id in instrument_ids:
            exchange = instrument_id.partition(":")[0]
            if not any(f"{i[0]}:{i[1]}" == instrument_id for i in _INSTRUMENTS):
                raise ProviderError(f"fixture has no instrument {instrument_id}")
            for year in range(since.year, now.year + 1):
                for months, day in ((3, 31), (6, 30), (9, 30), (12, 31)):
                    end = date(year, months, day)
                    available_at = datetime.combine(end + timedelta(days=45), time(0), timezone.utc)
                    if end < since or available_at > now:
                        continue
                    revenue = Decimal(1_000_000 * months * (100 + 10 * (year - 2020)))
                    income = {"revenue": revenue, "operating_income": revenue / 10, "net_income": revenue / 20}
                    reports.append(FinancialReport(
                        instrument_id=instrument_id, source=SOURCE, report_id=f"F{year}-{months}", period_end=end, months=months,
                        basis="consolidated", currency=EXCHANGE_CURRENCY[exchange],
                        values={**income, "assets": Decimal(3_000_000_000), "liabilities": Decimal(1_000_000_000),
                                "equity": Decimal(2_000_000_000)},
                        prior={k: v * (90 + 10 * (year - 2020)) / (100 + 10 * (year - 2020)) for k, v in income.items()},
                        available_at=available_at, observed_at=now,
                        shares_outstanding=100_000_000, shares_cover_company=True))
        return reports

    def fetch_macro(self, start: date, end: date) -> Sequence[MacroPoint]:
        """가짜 기준금리(3%, 2026년 7월부터 2.5%)와 매달 0.2씩 오르는 가짜 물가지수."""
        now = self._observed_at or datetime.now(timezone.utc)
        points = []
        for offset in range((end - start).days + 1):
            day = start + timedelta(days=offset)
            rows = [("KR_BASE_RATE", Decimal("3") if day < date(2026, 7, 1) else Decimal("2.5"), 1)]
            if day.day == 1:
                rows.append(("KR_CPI", 100 + Decimal("0.2") * ((day.year - 2020) * 12 + day.month), 40))
            for series_id, value, delay in rows:
                available_at = datetime.combine(day + timedelta(days=delay), time(0), timezone.utc)
                if available_at <= now:
                    points.append(MacroPoint(series_id, day, value, SOURCE, available_at))
        return points

    def fetch_minute_bars(self, instrument_id: str, day: date, since: datetime | None = None) -> Sequence[MinuteBar]:
        """가짜 1분봉(09:00~15:19). 같은 종목·날짜에는 같은 값이 나온다. 끝난 분만 준다."""
        spec = next((i for i in _INSTRUMENTS if f"{i[0]}:{i[1]}" == instrument_id), None)
        if spec is None or EXCHANGE_CURRENCY[spec[0]] != "KRW":
            raise ProviderError(f"fixture has no minute bars for {instrument_id}")
        if day.weekday() >= 5:
            return []
        tz = _CLOSE_TIME["KRW"][0]
        now = self._observed_at or datetime.now(timezone.utc)
        rng = random.Random(int.from_bytes(hashlib.sha256(f"{instrument_id}:{day}".encode()).digest()[:8], "big"))
        price = float(spec[3]) * rng.uniform(0.8, 1.2)
        # 날마다 흐름이 다르다: 오르는 날, 내리는 날, 오락가락하는 날
        drift = rng.choice((0.00012, -0.00012, 0.0, 0.0))
        tick = Decimal(1)
        bars = []
        for n in range(380):
            at = datetime.combine(day, time(9, 0), tz) + timedelta(minutes=n)
            burst = rng.random() < 0.03
            # 갑자기 튀는 분은 위아래 어느 쪽으로도 난다 (한쪽으로만 튀면 돌파 매매가 늘 이기는 가짜 자료가 된다)
            change = rng.gauss(drift, 0.0012) + (rng.choice((0.004, -0.004)) if burst else 0)
            open_ = price
            price = max(1.0, price * (1 + change))
            high, low = max(open_, price) * (1 + abs(rng.gauss(0, 0.0005))), min(open_, price) * (1 - abs(rng.gauss(0, 0.0005)))
            # 장 시작과 끝에 거래가 몰린다
            volume = int(rng.uniform(2_000, 12_000) * (2.5 if n < 30 or n > 350 else 1) * (4 if burst else 1))
            if at + timedelta(minutes=1) > now or (since is not None and at <= since):
                continue
            o, c = Decimal(open_).quantize(tick, ROUND_HALF_UP), Decimal(price).quantize(tick, ROUND_HALF_UP)
            bars.append(MinuteBar(instrument_id, at, o, max(o, c, Decimal(high).quantize(tick, ROUND_HALF_UP)),
                                  min(o, c, Decimal(low).quantize(tick, ROUND_HALF_UP)), c, volume, SOURCE))
        return bars

    def fetch_daily_bars(self, instrument_id: str, start: date, end: date) -> Sequence[DailyBar]:
        spec = next((i for i in _INSTRUMENTS if f"{i[0]}:{i[1]}" == instrument_id), None)
        if spec is None:
            raise ProviderError(f"fixture has no instrument {instrument_id}")
        if end < start:
            raise ProviderError("end must not be before start")
        exchange, _, _, base_price = spec
        currency = EXCHANGE_CURRENCY[exchange]
        tz, close_time = _CLOSE_TIME[currency]
        tick = Decimal("1") if currency == "KRW" else Decimal("0.01")
        now = datetime.now(timezone.utc)

        # 시작일과 무관하게 같은 날짜에는 같은 가격이 나오도록 고정 기준일부터 순서대로 생성한다.
        rng = random.Random(int.from_bytes(hashlib.sha256(instrument_id.encode()).digest()[:8], "big"))
        day = date(2020, 1, 1)
        price = base_price
        bars: list[DailyBar] = []
        while day <= end:
            if day.weekday() < 5:
                change = Decimal(str(round(rng.gauss(0, 0.02), 6)))
                # 약 1% 확률로 충격일(±10% 가격, 거래량 4배)을 넣어 이벤트 감지 경로를 검증할 수 있게 한다.
                shock = rng.random() < 0.01
                if shock:
                    change = Decimal("0.1") if rng.random() < 0.5 else Decimal("-0.1")
                open_ = price
                close = max(tick, (price * (1 + change)).quantize(tick, ROUND_HALF_UP))
                spread = Decimal(str(round(abs(rng.gauss(0, 0.01)), 6)))
                high = (max(open_, close) * (1 + spread)).quantize(tick, ROUND_HALF_UP)
                low = max(tick, (min(open_, close) * (1 - spread)).quantize(tick, ROUND_HALF_UP))
                volume = int(rng.uniform(100_000, 5_000_000)) * (4 if shock else 1)
                price = close
                if day >= start:
                    available_at = datetime.combine(day, close_time, tz) + _AVAILABLE_DELAY
                    if available_at <= now:
                        bars.append(
                            normalize_daily_bar(
                                instrument_id=instrument_id,
                                trade_date=day,
                                open=open_,
                                high=high,
                                low=low,
                                close=close,
                                volume=volume,
                                currency=currency,
                                adjusted=False,
                                source=SOURCE,
                                available_at=available_at,
                                observed_at=self._observed_at or now,
                            )
                        )
            day += timedelta(days=1)
        return bars
