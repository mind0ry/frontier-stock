"""재임베딩 스크립트 (`python -m frontier_memory.reembed [--batch N] [--limit N]`): 현재 임베더와 다른 모델로 만든(또는 임베딩 없는) 기억과 문서 청크를 현재 모델로 다시 임베딩한다.

임베딩 모델을 바꾼 뒤 실행한다. 벡터 검색은 현재 모델의 embedding_model 행만 대상으로 하므로, 재임베딩 전에는 키워드 검색만 동작한다.
원문(content)은 바꾸지 않는다.
"""

import argparse
import logging

from sqlalchemy import or_, select

from frontier_memory.config import get_settings
from frontier_memory.db import _session_factory
from frontier_memory.embeddings import get_embedder
from frontier_memory.documents.models import DocumentChunk
from frontier_memory.memories.models import Memory
from frontier_memory.observability import configure_logging

logger = logging.getLogger("memory.reembed")


def reembed(batch_size: int = 64, limit: int | None = None, model=Memory) -> int:
    """model: Memory 또는 DocumentChunk (둘 다 content·embedding·embedding_model 컬럼을 가진다)."""
    embedder = get_embedder(get_settings())
    if embedder is None:
        raise SystemExit("EMBEDDING_BACKEND=none: nothing to do")
    done = 0
    with _session_factory()() as session:
        while limit is None or done < limit:
            size = batch_size if limit is None else min(batch_size, limit - done)
            rows = session.scalars(
                select(model)
                .where(or_(model.embedding_model.is_(None), model.embedding_model != embedder.model_name))
                .order_by(model.id)
                .limit(size)
                .with_for_update(skip_locked=True)
            ).all()
            if not rows:
                break
            vectors = embedder.embed_passages([m.content for m in rows])
            for memory, vector in zip(rows, vectors):
                memory.embedding = vector
                memory.embedding_model = embedder.model_name
            session.commit()
            done += len(rows)
            logger.info("re-embedded %d %s rows (model=%s)", done, model.__tablename__, embedder.model_name)
    return done


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="현재 임베딩 모델로 기억 재임베딩")
    parser.add_argument("--batch", type=int, default=64)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    print(f"memories re-embedded: {reembed(args.batch, args.limit, Memory)}")
    print(f"document chunks re-embedded: {reembed(args.batch, args.limit, DocumentChunk)}")


if __name__ == "__main__":
    main()
