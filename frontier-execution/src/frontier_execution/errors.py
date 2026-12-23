"""도메인 예외와 HTTP 오류 응답 형식({"detail": {"code", "message"}}) 변환 도우미. 모든 서비스가 같은 형식을 쓴다."""

from fastapi import HTTPException


class DomainError(Exception):
    """API 계층에서 HTTP 상태로 변환되는 도메인 예외의 공통 부모."""

    status_code = 400
    code = "bad_request"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFound(DomainError):
    status_code = 404
    code = "not_found"


class Conflict(DomainError):
    status_code = 409
    code = "conflict"


class UpstreamError(DomainError):
    """외부 데이터 공급자나 다른 서비스 호출 실패."""

    status_code = 502
    code = "upstream_error"


def to_http(exc: DomainError) -> HTTPException:
    return HTTPException(exc.status_code, {"code": exc.code, "message": exc.message})
