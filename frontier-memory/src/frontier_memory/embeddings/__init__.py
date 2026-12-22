"""임베더 인터페이스와 선택: 개발용 HashEmbedder, 실제 모델 OnnxE5Embedder(onnx.py, multilingual-e5-small 384차원).

e5 계열은 검색어와 문서에 서로 다른 접두어(query:/passage:)를 붙이므로 embed_query / embed_passages를 구분한다.
모델 로딩은 무거우므로 설정 조합별로 한 번만 만들고 재사용한다.
"""

import hashlib
import math
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from frontier_memory.config import EMBEDDING_DIM, Settings


class Embedder(Protocol):
    model_name: str

    def embed_query(self, text: str) -> list[float]: ...

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbedder:
    """개발용 결정론적 임베더. 문자 1·2-gram 해시 기반이며 의미 검색 품질은 없다."""

    model_name = "hash-dev-v1"

    def __init__(self, dim: int = EMBEDDING_DIM):
        self.dim = dim

    def _vector(self, text: str) -> list[float]:
        text = unicodedata.normalize("NFKC", text).lower()
        grams = list(text) + [text[i : i + 2] for i in range(len(text) - 1)]
        vec = [0.0] * self.dim
        for gram in grams:
            if gram.isspace():
                continue
            digest = hashlib.blake2b(gram.encode(), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            vec[idx] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec] if norm else vec

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]


@lru_cache
def _build(backend: str, model_dir: str, threads: int) -> Embedder | None:
    if backend == "auto":
        # 첫 사용 시 한 번 정한다. 모델을 받은 뒤에는 재시작으로 전환 시점을 제어한다.
        root = Path(model_dir)
        ready = all((root / name).is_file() for name in ("manifest.json", "model.onnx", "tokenizer.json"))
        backend = "onnx" if ready else "hash"
    if backend == "hash":
        return HashEmbedder()
    if backend == "onnx":
        from frontier_memory.embeddings.onnx import OnnxE5Embedder

        return OnnxE5Embedder(model_dir, threads=threads)
    return None


def get_embedder(settings: Settings) -> Embedder | None:
    return _build(settings.embedding_backend, settings.embedding_model_dir, settings.embedding_threads)
