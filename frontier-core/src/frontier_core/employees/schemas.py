"""직원 API 응답 스키마."""

from pydantic import BaseModel, ConfigDict


class EmployeeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: str
    display_name: str
    responsibilities: str
    permissions: list[str]
    is_active: bool
