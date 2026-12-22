"""정책 API: 목록(`GET /api/v1/policies`), 초안 생성(`POST`), CEO 활성화(`POST /{key}/versions/{version}/activate`), 활성 정책 조회."""

from fastapi import APIRouter, status

from frontier_core.api.deps import SessionDep
from frontier_core.errors import DomainError, NotFound, to_http
from frontier_core.policies import service
from frontier_core.policies.schemas import PolicyActivate, PolicyCreate, PolicyOut

router = APIRouter(prefix="/api/v1/policies", tags=["policies"])


@router.get("", response_model=list[PolicyOut])
async def list_policies(session: SessionDep, key: str | None = None):
    return await service.list_policies(session, key)


@router.post("", response_model=PolicyOut, status_code=status.HTTP_201_CREATED)
async def create_policy(body: PolicyCreate, session: SessionDep):
    try:
        return await service.create_draft(session, body.key, body.value, body.description, body.created_by)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/{key}/versions/{version}/activate", response_model=PolicyOut)
async def activate_policy(key: str, version: int, body: PolicyActivate, session: SessionDep):
    try:
        return await service.activate(session, key, version, body.actor, body.note)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/{key}/active", response_model=PolicyOut)
async def active_policy(key: str, session: SessionDep):
    policy = await service.get_active(session, key)
    if policy is None:
        raise to_http(NotFound(f"no active policy for {key}"))
    return policy
