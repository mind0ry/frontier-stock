"""과거 재생 판단이 모델의 학습 종료일 이후인지 구분한다. 종료일 이전이면 모델이 결과를 이미 알고 있을 수 있어 성과로 보지 않는다."""

from collections.abc import Mapping
from datetime import date, datetime, timedelta

# 공개된 종료일이 정확하지 않을 수 있어 두는 여유
MARGIN = timedelta(days=60)


def classify(model: str | None, as_of: datetime | None, cutoffs: Mapping[str, date]) -> str | None:
    """실시간 판단은 None. 모델이나 종료일을 모르면 unknown이며 before_cutoff와 똑같이 참고용으로 다룬다."""
    if as_of is None:
        return None
    cutoff = cutoffs.get(model or "")
    if cutoff is None:
        return "unknown"
    return "after_cutoff" if as_of.date() > cutoff + MARGIN else "before_cutoff"
