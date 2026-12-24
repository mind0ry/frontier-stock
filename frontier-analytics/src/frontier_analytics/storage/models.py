"""모든 DB 모델 모듈을 한곳에서 import해 Base.metadata에 등록한다 (Alembic env.py와 테스트에서 사용)."""

from frontier_analytics.backtest.models import BacktestRun
from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.events.models import MarketEvent, OutboxMessage
from frontier_analytics.fundamentals.dividends import CashDividend
from frontier_analytics.fundamentals.models import FinancialReportRecord
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.jobs.models import AnalyticsJob
from frontier_analytics.jobs.schedules import JobSchedule
from frontier_analytics.macro.models import MacroObservation
from frontier_analytics.news_intelligence.models import NewsItem, NewsItemInstrument
from frontier_analytics.paper_trading.corporate_actions import PaperCorporateAction
from frontier_analytics.paper_trading.dividends import PaperDividendPayment
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder, PaperPosition, PaperCashFlow
from frontier_analytics.paper_trading.selections import PaperSelection
from frontier_analytics.paper_trading.snapshots import PaperEquitySnapshot
from frontier_analytics.pattern_research.issues import IssuePlaybook
from frontier_analytics.pattern_research.models import PatternStudy
from frontier_analytics.replay.models import ReplayRun
from frontier_analytics.storage.adjustments import PriceAdjustment
from frontier_analytics.storage.base import Base
from frontier_analytics.storage.listed_shares import ListedShares
from frontier_analytics.storage.market_data import DailyBarRecord
from frontier_analytics.storage.minute_bars import MinuteBarRecord

__all__ = [
    "AnalyticsJob",
    "BacktestRun",
    "Base",
    "CashDividend",
    "DailyBarRecord",
    "FinancialReportRecord",
    "IngestionRun",
    "Instrument",
    "IssuePlaybook",
    "JobSchedule",
    "ListedShares",
    "MacroObservation",
    "MarketEvent",
    "MinuteBarRecord",
    "NewsItem",
    "NewsItemInstrument",
    "OutboxMessage",
    "PaperAccount",
    "PaperCorporateAction",
    "PaperDividendPayment",
    "PaperEquitySnapshot",
    "PaperOrder",
    "PaperPosition",
    "PaperSelection",
    "PaperCashFlow",
    "PatternStudy",
    "PriceAdjustment",
    "ReplayRun",
]
