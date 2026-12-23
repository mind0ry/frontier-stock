"""임베딩을 미룬 문서 청크를 뒤에서 채운다. API 프로세스의 보조 스레드로 돌려 모델을 한 번만 메모리에 올린다.

임베딩이 없는 청크만 다룬다. 모델을 바꾼 뒤의 재임베딩은 `frontier_memory.reembed`로 한다.
"""

import logging
import threading
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_memory.documents.models import DocumentChunk
from frontier_memory.embeddings import Embedder

logger = logging.getLogger("memory.backfill")
# 한 번에 커밋할 청크 수. 작게 두어 중단돼도 끝낸 만큼 남는다.
BATCH = 8
ERROR_WAIT_SECONDS = 30


def embed_pending(session: Session, embedder: Embedder, batch: int = BATCH) -> int:
    """임베딩이 없는 청크를 batch개까지 채운다. 반환: 처리한 수."""
    chunks = session.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.embedding_model.is_(None))
        .order_by(DocumentChunk.document_id, DocumentChunk.seq)
        .limit(batch)
        .with_for_update(skip_locked=True)
    ).all()
    for chunk, vector in zip(chunks, embedder.embed_passages([c.content for c in chunks]) if chunks else []):
        chunk.embedding, chunk.embedding_model = vector, embedder.model_name
    session.commit()
    return len(chunks)


def run(sessions: Callable[[], Session], load: Callable[[], Embedder | None], stop: threading.Event, poll: float) -> None:
    """stop이 켜질 때까지 반복한다. 오류가 나면 기록하고 잠시 뒤 다시 시도한다."""
    while not stop.is_set():
        try:
            embedder = load()
            if embedder is None:
                return
            with sessions() as session:
                done = embed_pending(session, embedder)
            wait = 0 if done else poll
        except Exception:
            logger.exception("embedding backfill failed")
            wait = ERROR_WAIT_SECONDS
        if wait:
            stop.wait(wait)
