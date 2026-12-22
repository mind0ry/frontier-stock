"""토큰화·임베더 단위 테스트: 한글 bigram 분해, 검색 쿼리 생성, HashEmbedder 차원·정규화·결정성, ONNX 평균 풀링·모델 파일 확인."""

import math

from frontier_memory.config import EMBEDDING_DIM, Settings
from frontier_memory.embeddings import HashEmbedder, get_embedder
from frontier_memory.indexing.tokenizer import to_websearch_query, tokenize


def test_hangul_bigrams_and_latin_words():
    assert tokenize("삼성전자 HBM3E") == ["삼성", "성전", "전자", "hbm3e"]


def test_single_hangul_char_kept():
    assert tokenize("금 가격") == ["금", "가격"]


def test_websearch_query_dedupes_and_ors():
    assert to_websearch_query("공급 공급") == "공급"
    assert to_websearch_query("반도체 or") == "반도 or 도체"
    assert to_websearch_query("!!!") == ""


def test_hash_embedder_shape_norm_determinism():
    emb = HashEmbedder()
    a, b = emb.embed_passages(["반도체 공급망", "반도체 공급망"])
    assert emb.embed_query("반도체 공급망") == a
    assert len(a) == EMBEDDING_DIM
    assert math.isclose(math.sqrt(sum(v * v for v in a)), 1.0, rel_tol=1e-9)
    assert a == b


def test_mean_pool_normalize():
    import numpy as np

    from frontier_memory.embeddings.onnx import mean_pool_normalize

    hidden = np.array([[[1.0, 0.0], [3.0, 0.0], [100.0, 100.0]]])
    mask = np.array([[1, 1, 0]])
    pooled = mean_pool_normalize(hidden, mask)
    assert np.allclose(pooled, [[1.0, 0.0]])


def test_onnx_embedder_reports_missing_files(tmp_path):
    import pytest

    from frontier_memory.embeddings.onnx import OnnxE5Embedder

    with pytest.raises(FileNotFoundError):
        OnnxE5Embedder(tmp_path)


def test_auto_backend_uses_hash_until_model_is_prepared(tmp_path, monkeypatch):
    from frontier_memory.embeddings import onnx

    model = object()
    monkeypatch.setattr(onnx, "OnnxE5Embedder", lambda path, threads: model)
    unprepared = Settings(embedding_backend="auto", embedding_model_dir=str(tmp_path))
    for name in ("model.onnx", "tokenizer.json"):
        (tmp_path / name).touch()
    assert isinstance(get_embedder(unprepared), HashEmbedder)
    (tmp_path / "manifest.json").touch()
    assert isinstance(get_embedder(unprepared), HashEmbedder)
    # 별도 임베더 초기화는 지연된 모델 준비를 인식한다.
    assert get_embedder(Settings(embedding_backend="auto", embedding_model_dir=str(tmp_path), embedding_threads=3)) is model


def test_tokenizer_truncates_and_pads(tmp_path):
    import json

    from frontier_memory.embeddings.onnx import MAX_TOKENS, load_tokenizer

    vocab = {"<unk>": 0, "a": 1, "<pad>": 2}
    path = tmp_path / "tokenizer.json"
    path.write_text(json.dumps({
        "version": "1.0", "truncation": None, "padding": None, "added_tokens": [], "normalizer": None,
        "pre_tokenizer": {"type": "Whitespace"}, "post_processor": None, "decoder": None,
        "model": {"type": "WordLevel", "vocab": vocab, "unk_token": "<unk>"}}), encoding="utf-8")
    long, short = load_tokenizer(path).encode_batch(["a " * (MAX_TOKENS + 10), "a"])
    assert len(long.ids) == len(short.ids) == MAX_TOKENS
    assert list(short.ids[:2]) == [1, 2] and sum(short.attention_mask) == 1
