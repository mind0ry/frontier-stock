"""multilingual-e5-small ONNX 임베더 (CPU, onnxruntime + HF tokenizers): 접두어 → 토큰화 → 추론 → 평균 풀링 → L2 정규화.

모델 디렉터리에는 model.onnx와 tokenizer.json이 있어야 한다(`python -m frontier_memory.embeddings.download`로 준비).
model_name에 모델 파일 해시 앞 12자리를 넣어, 모델 파일이 바뀌면 다른 인덱스로 취급되게 한다(재임베딩 필요).
"""

import hashlib
from pathlib import Path

import numpy as np

from frontier_memory.config import EMBEDDING_DIM

QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "
MAX_TOKENS = 512
BATCH_SIZE = 16


def mean_pool_normalize(hidden: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """(배치, 토큰, 차원) 출력을 attention mask 기준 평균 후 L2 정규화한다."""
    weights = mask[..., None].astype(hidden.dtype)
    summed = (hidden * weights).sum(axis=1)
    counts = np.clip(weights.sum(axis=1), 1e-9, None)
    pooled = summed / counts
    norms = np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12, None)
    return pooled / norms


def file_digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            sha.update(chunk)
    return sha.hexdigest()


def load_tokenizer(path: Path):
    """512토큰에서 자르고 배치 안 가장 긴 문장에 맞춰 채우는 토크나이저 (tokenizers 1.x: 설정 후 compile해야 encode 가능)."""
    from tokenizers import Padding, Tokenizer, Truncation

    tokenizer = Tokenizer.from_file(str(path))
    tokenizer.truncation = Truncation(max_length=MAX_TOKENS)
    pad_id = tokenizer.compile().token_to_id("<pad>")
    tokenizer.padding = Padding(pad_id=pad_id if pad_id is not None else 1, pad_token="<pad>")
    return tokenizer.compile()


class OnnxE5Embedder:
    def __init__(self, model_dir: str | Path, threads: int = 2):
        import onnxruntime as ort

        model_dir = Path(model_dir)
        model_file, tokenizer_file = model_dir / "model.onnx", model_dir / "tokenizer.json"
        missing = [p.name for p in (model_file, tokenizer_file) if not p.exists()]
        if missing:
            raise FileNotFoundError(f"embedding model files missing in {model_dir}: {missing}")

        self.tokenizer = load_tokenizer(tokenizer_file)

        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(model_file), options, providers=["CPUExecutionProvider"])
        self.input_names = {i.name for i in self.session.get_inputs()}
        self.model_name = f"multilingual-e5-small:{file_digest(model_file)[:12]}"

    def _encode(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = self.tokenizer.encode_batch(texts[start : start + BATCH_SIZE])
            ids = np.array([e.ids for e in batch], dtype=np.int64)
            mask = np.array([e.attention_mask for e in batch], dtype=np.int64)
            feeds = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.input_names:
                feeds["token_type_ids"] = np.zeros_like(ids)
            hidden = self.session.run(None, feeds)[0]
            pooled = mean_pool_normalize(hidden, mask)
            if pooled.shape[1] != EMBEDDING_DIM:
                raise ValueError(f"model dimension {pooled.shape[1]} != {EMBEDDING_DIM}")
            vectors.extend(pooled.astype(float).tolist())
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self._encode([QUERY_PREFIX + text])[0]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._encode([PASSAGE_PREFIX + t for t in texts])
