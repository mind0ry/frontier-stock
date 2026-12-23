"""출처를 확인한 과거 일봉 CSV를 별도 출처로 적재한다. 모의 재생용이며 시장 이벤트를 발행하지 않는다."""

import argparse
import csv
import hashlib
import io
import re
import sys
import uuid
from collections import defaultdict
from dataclasses import asdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.data_quality.bars import check_series
from frontier_analytics.db import _session_factory
from frontier_analytics.errors import DomainError
from frontier_analytics.instruments.calendar import CALENDAR_TIMEZONE, calendar_for, session_close
from frontier_analytics.instruments.service import get_instrument
from frontier_analytics.normalization.bars import DailyBar, normalize_daily_bar, to_decimal
from frontier_analytics.storage.adjustments import derive
from frontier_analytics.storage.adjustments import store as store_adjustments
from frontier_analytics.storage.market_data import CSV_SOURCE_PREFIX, upsert_bars

MAX_FILE_BYTES = 16 * 1024 * 1024
REQUIRED_COLUMNS = {"instrument_id", "trade_date", "open", "high", "low", "close", "volume", "split_adjusted_close"}


def _read_bars(session: Session, raw: bytes, source: str, observed: datetime):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    columns = reader.fieldnames or []
    if not REQUIRED_COLUMNS.issubset(columns) or len(columns) != len(set(columns)):
        raise ValueError(f"CSV에 중복 없는 필수 열이 필요합니다: {', '.join(sorted(REQUIRED_COLUMNS))}")
    bars: dict[str, list[DailyBar]] = defaultdict(list)
    adjusted: dict[str, dict[date, Decimal]] = defaultdict(dict)
    instruments = {}
    for row in reader:
        try:
            if None in row or any(row[key] is None for key in REQUIRED_COLUMNS):
                raise ValueError("열 개수가 헤더와 다릅니다.")
            instrument_id = row["instrument_id"].strip()
            if instrument_id not in instruments:
                instruments[instrument_id] = get_instrument(session, instrument_id)
            instrument = instruments[instrument_id]
            day = date.fromisoformat(row["trade_date"].strip())
            if day in adjusted[instrument_id]:
                raise ValueError(f"중복 종목·거래일 {instrument_id} {day}")
            close_at = session_close(instrument.exchange, day)
            available = row.get("available_at")
            if available and available.strip():
                available_at = datetime.fromisoformat(available.strip())
            else:
                exchange_tz = ZoneInfo(CALENDAR_TIMEZONE[calendar_for(instrument.exchange)])
                available_at = datetime.combine(day + timedelta(days=1), time.min, exchange_tz)
            if close_at is None or available_at.utcoffset() is None or not close_at <= available_at <= observed:
                raise ValueError("이미 마감한 거래일과 마감 이후의 시간대 포함 available_at이 필요합니다.")
            split_close = to_decimal(row["split_adjusted_close"], "split_adjusted_close")
            if split_close <= 0:
                raise ValueError("split_adjusted_close는 양수여야 합니다.")
            bar = normalize_daily_bar(instrument_id=instrument_id, trade_date=day, open=row["open"], high=row["high"],
                                      low=row["low"], close=row["close"], volume=row["volume"], currency=instrument.currency,
                                      adjusted=False, source=source, available_at=available_at, observed_at=observed)
        except (DomainError, ValueError) as exc:
            raise ValueError(f"CSV {reader.line_num}행: {exc}") from exc
        bars[instrument_id].append(bar)
        adjusted[instrument_id][day] = split_close
    if not bars:
        raise ValueError("가격 행이 비어 있습니다.")
    return bars, adjusted


def import_prices(session: Session, raw: bytes, label: str, source_ref: str) -> tuple[IngestionRun, str, bool]:
    """파일과 출처가 같으면 기존 실행을 반환한다. 새 입력은 기존 시세와 섞이지 않는 출처로 저장한다."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,26}", label) or not source_ref.strip():
        raise ValueError("소문자·숫자·하이픈으로 된 1~27자 데이터 이름과 원본 출처가 필요합니다.")
    if len(raw) > MAX_FILE_BYTES or len(source_ref) > 2000:
        raise ValueError("CSV는 최대 16 MiB, 원본 출처는 최대 2000자입니다.")
    checksum = hashlib.sha256(raw).hexdigest()
    identifier = uuid.uuid5(uuid.NAMESPACE_URL, f"frontier-stock:csv:{label}:{source_ref}:{checksum}")
    source = f"{CSV_SOURCE_PREFIX}{label}-{identifier.hex[:16]}"
    if existing := session.get(IngestionRun, identifier):
        return existing, source, False

    observed = datetime.now(timezone.utc)
    bars, adjusted = _read_bars(session, raw, source, observed)
    issues = []
    for instrument_bars in bars.values():
        instrument_bars.sort(key=lambda bar: bar.trade_date)
        issues.extend(check_series(instrument_bars))
    if first_error := next((issue for issue in issues if issue.severity == "error"), None):
        raise ValueError(f"{first_error.instrument_id} {first_error.trade_date}: {first_error.message}")

    count = sum(len(points) for points in bars.values())
    created_id = session.scalar(insert(IngestionRun).values(
        id=identifier, provider="csv", dataset="daily_bars", status="succeeded", rows_received=count,
        rows_stored=count, rows_rejected=0, events_detected=0, finished_at=observed,
        issues=[asdict(issue) for issue in issues[:200]], params={"data_source": source, "source_ref": source_ref,
                                                               "sha256": checksum, "instrument_ids": sorted(bars)},
    ).on_conflict_do_nothing(index_elements=[IngestionRun.id]).returning(IngestionRun.id))
    if created_id is not None:
        for instrument_id, series in bars.items():
            upsert_bars(session, series, ingestion_run_id=str(identifier))
            actions = derive([(bar.trade_date, bar.close) for bar in series], adjusted[instrument_id], series[0].currency)
            store_adjustments(session, instrument_id, source, actions)
    session.commit()
    return session.get(IngestionRun, identifier), source, created_id is not None


def main() -> int:
    parser = argparse.ArgumentParser(description="출처가 확인된 과거 일봉 CSV 적재")
    parser.add_argument("file", help="CSV 파일 경로 또는 표준 입력을 뜻하는 -")
    parser.add_argument("--label", required=True, help="파일 모음 이름")
    parser.add_argument("--source-ref", required=True, help="원본 공급자와 자료의 출처")
    args = parser.parse_args()
    try:
        if args.file == "-":
            raw = sys.stdin.buffer.read(MAX_FILE_BYTES + 1)
        else:
            with Path(args.file).open("rb") as file:
                raw = file.read(MAX_FILE_BYTES + 1)
        with _session_factory()() as session:
            run, source, created = import_prices(session, raw, args.label, args.source_ref)
    except (OSError, ValueError, csv.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"{'저장' if created else '기존'} {run.rows_stored}건 / data_source={source} / run={run.id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
