"""AI 직원 5명의 기준 정의(ID, 역할, 책임, 권한). DB 시드 마이그레이션(0001)은 이 값을 복사해 둔 것이다.

권한 문자열은 "<영역>:<행위>" 형식이다. 어떤 직원도 주문 권한(order:*)을 갖지 않는다 — 실제 주문은 execution 서비스 전용.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class EmployeeSpec:
    id: str
    role: str
    display_name: str
    responsibilities: str
    permissions: tuple[str, ...]


COMMON_PERMISSIONS = ("analysis:read", "memory:search", "memory:propose")

EMPLOYEES: tuple[EmployeeSpec, ...] = (
    EmployeeSpec(
        id="cio",
        role="cio",
        display_name="CIO (투자총괄)",
        responsibilities="분석 종합, 자금 배분 제안, 투자 판단, 업무 조정",
        permissions=COMMON_PERMISSIONS + ("decision:propose", "task:assign", "meeting:convene"),
    ),
    EmployeeSpec(
        id="market-analyst",
        role="market_analyst",
        display_name="시장 분석가",
        responsibilities="거시경제, 뉴스, 산업, 시장 상태 분석",
        permissions=COMMON_PERMISSIONS + ("report:write",),
    ),
    EmployeeSpec(
        id="company-analyst",
        role="company_analyst",
        display_name="기업 분석가",
        responsibilities="재무, 실적, 가치평가, 공급망 분석",
        permissions=COMMON_PERMISSIONS + ("report:write",),
    ),
    EmployeeSpec(
        id="risk-manager",
        role="risk_manager",
        display_name="리스크 관리자",
        responsibilities="독립 반론, 위험 검토, 투자 근거 검증",
        permissions=COMMON_PERMISSIONS + ("risk:review", "memory:verify"),
    ),
    EmployeeSpec(
        id="strategy-researcher",
        role="strategy_researcher",
        display_name="전략 연구원",
        responsibilities="신규 가설, 백테스트, 실험, 성과 개선",
        permissions=COMMON_PERMISSIONS + ("research:backtest", "strategy:propose"),
    ),
)

ROLES = tuple(e.role for e in EMPLOYEES)
