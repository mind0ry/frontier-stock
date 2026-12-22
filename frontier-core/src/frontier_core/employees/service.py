"""직원 조회 로직: 목록, 단건, 활성 직원 확인, 권한 검사."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.employees.models import Employee
from frontier_core.errors import Conflict, NotFound


async def list_employees(session: AsyncSession, include_inactive: bool = False) -> list[Employee]:
    query = select(Employee).order_by(Employee.id)
    if not include_inactive:
        query = query.where(Employee.is_active.is_(True))
    return list(await session.scalars(query))


async def get_employee(session: AsyncSession, employee_id: str) -> Employee:
    employee = await session.get(Employee, employee_id)
    if employee is None:
        raise NotFound(f"employee {employee_id} not found")
    return employee


async def get_active_employee(session: AsyncSession, employee_id: str) -> Employee:
    employee = await get_employee(session, employee_id)
    if not employee.is_active:
        raise Conflict(f"employee {employee_id} is inactive")
    return employee


def has_permission(employee: Employee, permission: str) -> bool:
    return permission in employee.permissions
