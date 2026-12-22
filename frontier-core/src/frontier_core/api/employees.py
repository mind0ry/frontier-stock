"""직원 API: 목록(`GET /api/v1/employees`), 단건(`GET /api/v1/employees/{id}`)."""

from fastapi import APIRouter

from frontier_core.api.deps import SessionDep
from frontier_core.employees import service
from frontier_core.employees.schemas import EmployeeOut
from frontier_core.errors import DomainError, to_http

router = APIRouter(prefix="/api/v1/employees", tags=["employees"])


@router.get("", response_model=list[EmployeeOut])
async def list_employees(session: SessionDep, include_inactive: bool = False):
    return await service.list_employees(session, include_inactive)


@router.get("/{employee_id}", response_model=EmployeeOut)
async def get_employee(employee_id: str, session: SessionDep):
    try:
        return await service.get_employee(session, employee_id)
    except DomainError as exc:
        raise to_http(exc)
