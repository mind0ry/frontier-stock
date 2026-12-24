"""질문용 모의계좌 자료: 계좌를 묻는 말이 있으면 모의계좌의 평가액·수익률·보유 종목·최근 주문을 analytics에서 읽어 참고 자료 줄로 만든다.

과거 재생 계좌는 지금 상황으로 오해할 수 있어 뺀다. 실계좌 자료는 다루지 않는다.
"""

import logging
from typing import Any

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.context.market_context import money, percent

logger = logging.getLogger(__name__)
ACCOUNT_WORDS = ("계좌", "모의", "수익", "손실", "손익", "보유", "포트폴리오", "성과", "잔고")
STRATEGIES = {"momentum": "모멘텀", "sma_cross": "이동평균", "buy_and_hold": "단순 보유", "market_pick": "전 종목 규칙",
              "day_trade": "단타", "mix": "투자방식을 나눈 계좌"}
MAX_ACCOUNTS = 10
# 보유 종목과 주문까지 붙일 계좌 수와 계좌마다 붙일 줄 수
MAX_DETAILED = 3
MAX_ROWS = 10


def allocation_text(a: dict[str, Any]) -> str:
    """한 계좌를 나눈 투자방식별 목표·현재 비율과 손익."""
    parts = [f"{p['label']} 목표 {p['weight']}% 현재 {float(p['actual']):.0f}%"
             + (f" 손익 {money(p['profit'], a['currency'])}" if p.get("profit") is not None else "") for p in a.get("allocation") or []]
    return f", 투자방식: {' / '.join(parts)}" if parts else ""


def account_line(a: dict[str, Any]) -> str:
    # 출금 예정 금액은 매수에 쓰지 않는 현금이다
    kept = a.get("reserved_cash")
    reserve = f", 출금 예정 {money(kept, a['currency'])}(매수에 쓰지 않음)" if kept and float(kept) > 0 else ""
    return (
        f"[모의계좌] {a['name'][:60]} ({'국내' if a['currency'] == 'KRW' else '미국'}, "
        f"전략: {STRATEGIES.get(a.get('strategy') or '', a.get('strategy') or '없음')}) "
        f"시작 자본 {money(a['initial_cash'], a['currency'])}, 평가액 {money(a['equity'], a['currency'])}, "
        f"현금 {money(a['cash'], a['currency'])}, 수익률 {percent(a['return'])}"
        f"{allocation_text(a)}{reserve}{' (합성 데이터)' if a['allow_synthetic'] else ''}"
    )


def _stock(item: dict[str, Any]) -> str:
    """이름이 있으면 '이름(종목 ID)'."""
    return f"{item['name']}({item['instrument_id']})" if item.get("name") else item["instrument_id"]


def selection_line(a: dict[str, Any]) -> str | None:
    """전 종목 규칙 계좌가 마지막으로 고른 종목과 피한 종목·이유. 기록이 없으면 None."""
    state = a.get("strategy_state") or {}
    if not state.get("trade_date"):
        return None
    if state.get("resting"):
        return f"[종목 선정] {a['name'][:60]}: {state['trade_date']} 시세 기준으로 시장이 하락 추세라 새로 담지 않고 현금으로 쉬고 있다."
    labels = state.get("labels", {})
    skipped = [f"{_stock(e)}: {'·'.join(labels.get(r, r) for r in e['reasons'])}" for e in state.get("excluded", [])[:MAX_ROWS]]
    return (
        f"[종목 선정] {a['name'][:60]}: {state['trade_date']} 시세 기준으로 거래대금 상위 {state.get('candidates', 0)}종목에서 "
        f"{len(state.get('picked', []))}종목을 골랐다. 피한 종목 {len(state.get('excluded', []))}개"
        f"{' (' + ', '.join(skipped) + ')' if skipped else ''}. 고르는 순서는 거래대금이며 수익 근거가 확인된 것은 아니다."
    )


def issue_lines(a: dict[str, Any]) -> list[str]:
    """이슈로 산 종목과 그 이유, 파는 때."""
    state = (a.get("strategy_state") or {}).get("issue") or {}
    return [f"[이슈 매매] {a['name'][:60]}: {plan.get('name') or i}({i}) 이슈: {plan['label']}, 파는 때: {plan['exit_label']}, "
            f"근거 {'확인됨' if plan['grade'] == 'confirmed' else '시험 단계(우연일 수 있음)'}"
            for i, plan in list(state.get("positions", {}).items())[:MAX_ROWS]]


def position_line(a: dict[str, Any], p: dict[str, Any]) -> str:
    return (
        f"[보유] {a['name'][:60]}: {_stock(p)} {p['quantity']:,}주, 평균 단가 {money(p['avg_price'], a['currency'])}, "
        f"현재가 {money(p['last_price'], a['currency'])}, 평가 손익 {money(p['unrealized_pnl'], a['currency'])}"
    )


def order_line(a: dict[str, Any], o: dict[str, Any]) -> str:
    side = "매수" if o["side"].upper() == "BUY" else "매도"
    detail = f"거절({o['reject_reason']})" if o["status"] == "rejected" else (
        "체결 대기" if o["status"] == "pending" else f"{o['filled_quantity']:,}주를 {money(o['fill_price'], a['currency'])}에 체결")
    return f"[모의 주문] {a['name'][:60]}: {o['price_date'] or o['created_at'][:10]} {_stock(o)} {side}, {detail}"


def _named(account: dict[str, Any], text: str) -> bool:
    label = STRATEGIES.get(account.get("strategy") or "", "")
    return account["name"] in text or bool(label and label in text)


async def fetch_account_lines(
    client: AnalyticsClient, text: str, include_synthetic: bool, request_id: str | None = None, always: bool = False,
) -> tuple[list[str], dict[str, Any]]:
    """always=True면 계좌를 묻는 말이 없어도 계좌별 한 줄 요약은 붙인다(회의용)."""
    asked = any(word in text for word in ACCOUNT_WORDS)
    if not asked and not always:
        return [], {}
    lines: list[str] = []
    try:
        accounts = [a for a in await client.get("/api/v1/paper/accounts", request_id)
                    if a.get("replay_clock") is None and (include_synthetic or not a["allow_synthetic"])]
        named = [a for a in accounts if _named(a, text)]
        # 이름을 부른 계좌가 목록 끝에 있어도 빠지지 않게 앞에 둔다
        accounts = (named + [a for a in accounts if a not in named])[:MAX_ACCOUNTS]
        lines += [account_line(a) for a in accounts]
        detailed = (named or accounts)[:MAX_DETAILED] if asked else []
        for a in detailed:
            lines += [line for line in [selection_line(a)] if line] + issue_lines(a)
            lines += [position_line(a, p) for p in a["positions"][:MAX_ROWS]]
            orders = await client.get(f"/api/v1/paper/accounts/{a['id']}/orders", request_id, {"limit": 5})
            lines += [order_line(a, o) for o in orders]
    except (AnalyticsClientError, KeyError, TypeError, AttributeError) as exc:
        logger.warning("account context unavailable: %s", exc)
        return lines, {"account_status": "unavailable"}
    return lines, {"account_status": "ok", "account_ids": [a["id"] for a in accounts]}
