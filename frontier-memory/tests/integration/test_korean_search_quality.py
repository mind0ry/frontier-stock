"""한국어 문서 검색 평가: 동일한 문서를 hash와 ONNX로 검색하고 실제 재임베딩·시점 제한을 검증한다."""

import logging
import os
import sys
from statistics import median
from time import perf_counter

import pytest

from frontier_memory import reembed
from frontier_memory.api.memories import embedder_dep
from frontier_memory.config import Settings
from frontier_memory.documents.models import DocumentChunk
from frontier_memory.embeddings import get_embedder
from frontier_memory.memories.models import Memory

MODEL_DIR = os.environ.get("MEMORY_TEST_MODEL_DIR")
NAMESPACE = "quality:ko"
META = {"namespace": NAMESPACE, "source": "korean-search-eval", "mode": "dev", "observed_at": "2026-06-01T00:00:00Z"}

# 각 문서의 정답은 하나다. 표제어 질의와 표현을 바꾼 질의를 따로 평가한다.
CASES = [
    ("반도체 장비 납기", "노광 장비 생산이 차질을 빚으면서 공급업체가 고객사에 인도를 연기했다.",
     "반도체 장비 납기", "칩 제조사가 주문한 설비를 약속보다 늦게 받는 이유"),
    ("메모리 재고", "데이터센터 고객의 주문이 약해져 제조사가 창고에 쌓인 DRAM 물량을 줄이고 있다.",
     "메모리 재고", "서버용 램이 팔리지 않아 쌓인 제품을 처리하는 상황"),
    ("정유 정제마진", "원유를 구입해 휘발유와 경유로 가공한 뒤 판매할 때 드는 원가와 판매가격의 차이다.",
     "정유 정제마진", "기름을 들여와 연료로 만들어 팔아 남기는 단위 이익"),
    ("원화 환율 상승", "달러 한 장을 사는 데 필요한 원화가 늘어 수입 원재료의 원화 가격이 올라갔다.",
     "원화 환율 상승", "국내 돈 가치가 약해져 해외에서 물건을 사는 비용이 늘었다"),
    ("기준금리 인하", "중앙은행이 정책 이자율을 내리면 은행이 제공하는 신규 대출 이율도 낮아질 수 있다.",
     "기준금리 인하", "통화 당국의 완화 결정으로 차입 부담이 줄어드는 경로"),
    ("소비자물가 상승", "식료품과 공공요금이 함께 오르면서 가계가 같은 소비 바구니를 사는 비용이 증가했다.",
     "소비자물가 상승", "생활에 필요한 물건과 서비스를 전보다 비싸게 사게 됐다"),
    ("실업률 증가", "구직 활동 중이지만 일을 갖지 못한 사람이 경제활동인구에서 차지하는 비중이 늘었다.",
     "실업률 증가", "일자리를 찾는데 취직하지 못한 사람의 비율이 커졌다"),
    ("영업이익률 하락", "회사가 거둔 매출에 비해 인건비와 판매비가 더 빠르게 늘어 본업 이익 비중이 줄었다.",
     "영업이익률 하락", "장사는 많이 했는데 장사 자체로 남기는 몫이 줄어든 경우"),
    ("부채비율 개선", "차입금을 상환하고 새 자본을 조달해 자기자본 대비 빚의 규모가 작아졌다.",
     "부채비율 개선", "회사 재무구조에서 자체 자금에 견준 빌린 돈의 비중이 줄었다"),
    ("잉여현금흐름", "기업이 영업으로 벌어들인 현금에서 설비 취득에 쓴 돈을 빼고도 남는 금액이다.",
     "잉여현금흐름", "일상 사업과 기계 투자에 돈을 쓰고 자유로이 쓸 수 있는 현금"),
    ("액면분할", "주식 한 장을 여러 장으로 나누므로 보유 수량은 늘지만 나누기 직전과 직후의 총 지분 가치는 같다.",
     "액면분할", "한 주가 여러 주로 바뀌어도 주주 몫은 그대로인 기업행동"),
    ("현금배당 지급", "배당락 전부터 주식을 보유해 권리를 얻은 투자자의 계좌에 지정된 지급일에 현금이 들어온다.",
     "현금배당 지급", "이윤을 주주에게 돈으로 나누고 약속한 날 계좌에 넣어주는 절차"),
    ("자사주 매입", "상장사가 시장에서 이미 발행한 자기 회사 주식을 매수하겠다고 발표했다.",
     "자사주 매입", "회사가 거래소에서 본인 회사의 주식을 다시 사는 활동"),
    ("분할 공시 정정", "같은 공시에 오기가 발견되어 회사가 다시 제출했고 이후 분석부터 새로운 접수번호를 참조한다.",
     "분할 공시 정정", "잘못 적힌 공시를 고쳐 재제출한 것을 기록에서 구별한다"),
    ("리밸런싱", "목표 비중보다 커진 자산을 팔고 작아진 자산을 사서 포트폴리오를 원래 배분으로 맞춘다.",
     "리밸런싱", "투자 바구니에서 계획보다 비중이 커진 종목을 줄이는 조치"),
    ("백테스트 미래 정보 누출", "재무 실적은 결산일이 지났더라도 시장에 공개되기 전 시점의 매매 신호에 쓸 수 없다.",
     "백테스트 미래 정보 누출", "나중에 알게 된 실적을 과거 투자 판단에 반영하지 않는 규칙"),
    ("워크포워드 검증", "앞선 기간에서 전략의 설정을 고른 뒤 나중의 별도 기간에서 성과를 측정하고 창을 이동한다.",
     "워크포워드 검증", "먼저 학습한 뒤 아직 쓰지 않은 다음 구간으로 이동해 시험하는 방법"),
    ("최대 낙폭", "계좌 평가액이 이전 최고 수준에 도달한 뒤 이후의 가장 낮은 지점까지 얼마나 내려갔는지 본다.",
     "최대 낙폭", "투자 고점 이후 최악으로 줄어든 평가금액 비율"),
    ("거래 슬리피지", "매수나 매도 주문을 낼 때 화면에서 본 예상 가격과 실제 체결 가격이 서로 다를 수 있다.",
     "거래 슬리피지", "기대했던 호가와 주문이 확정된 가격 사이에서 생긴 차이"),
    ("투자 판단 사후 평가", "이전에 작성해 둔 종목 분석의 근거와 시간이 지난 뒤 관측한 주가 성과를 비교한다.",
     "투자 판단 사후 평가", "종목을 추천한 뒤 당시 판단이 잘 맞았는지 돌아보는 작업"),
    ("활성 정책 승인", "관리자가 초안을 승인하면 새 버전이 효력을 얻고 같은 종류의 이전 버전은 물러난다.",
     "활성 정책 승인", "동일한 규칙이 두 개 적용되지 않도록 새 규정을 발효한다"),
    ("복원 체크섬 확인", "내려받은 백업 파일이 변경되었는지 확인하려고 파일을 검증한 뒤 데이터베이스 복원을 시작한다.",
     "복원 체크섬 확인", "저장해 둔 덤프가 깨졌는지 복구 전에 판별하는 절차"),
    ("작업 큐 임대 만료", "업무를 처리하던 워커가 중단되어 임대 시간이 지나면 다른 워커가 해당 업무를 다시 잡는다.",
     "작업 큐 임대 만료", "일하던 프로세스가 죽었을 때 새 담당자가 멈춘 일을 이어받는다"),
    ("기억 후보 독립 검토", "직원이 작성한 후보는 리스크 담당자의 근거 확인과 승인 후에만 검증 상태가 된다.",
     "기억 후보 독립 검토", "에이전트가 만든 배움을 다른 담당자가 증거를 보고 장기 지식으로 채택한다"),
]


def _evaluate(client, query_index, expected_model):
    ranks, latency = [], []
    for case in CASES:
        start = perf_counter()
        response = client.post("/api/v1/documents/search", json={"query": case[query_index], "namespaces": [NAMESPACE], "limit": 5})
        latency.append((perf_counter() - start) * 1000)
        assert response.status_code == 200
        result = response.json()
        assert result["embedding_model"] == expected_model
        ranks.append(next((i for i, h in enumerate(result["hits"], 1) if h["title"] == case[0]), None))
    mrr = sum(1 / rank for rank in ranks if rank) / len(ranks)
    hit1 = sum(rank == 1 for rank in ranks)
    hit3 = sum(rank is not None and rank <= 3 for rank in ranks)
    print(f"{expected_model} {('표제어' if query_index == 2 else '바꿔 쓴 문장')}: "
          f"top1={hit1}/{len(ranks)} top3={hit3}/{len(ranks)} MRR@5={mrr:.3f} p50={median(latency):.1f}ms")


@pytest.mark.skipif(not MODEL_DIR, reason="MEMORY_TEST_MODEL_DIR에 내려받은 ONNX 모델 필요")
def test_korean_search_quality_after_reembed(client, monkeypatch):
    for name in ("memory.access", "httpx"):
        monkeypatch.setattr(logging.getLogger(name), "disabled", True)
    for title, text, _, _ in CASES:
        assert client.post("/api/v1/documents", json={**META, "title": title, "text": text}).status_code == 201
    memory = client.post("/api/v1/memories/candidates", json={**META, "kind": "semantic", "content": CASES[0][1]})
    assert memory.status_code == 201 and memory.json()["embedding_model"] == "hash-dev-v1"
    _evaluate(client, 2, "hash-dev-v1")
    _evaluate(client, 3, "hash-dev-v1")

    settings = Settings(embedding_backend="auto", embedding_model_dir=MODEL_DIR)
    start = perf_counter()
    embedder = get_embedder(settings)
    assert embedder is not None and embedder.model_name.startswith("multilingual-e5-small:")
    assert len(embedder.embed_query(CASES[0][2])) == 384
    print(f"{embedder.model_name}: 모델 로딩·첫 질의 {perf_counter() - start:.2f}s")
    if sys.platform != "win32":
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 ** (2 if sys.platform == "darwin" else 1))
        print(f"프로세스 최고 RSS {peak:.0f}MiB")
    monkeypatch.setattr(reembed, "get_settings", lambda: settings)
    assert reembed.reembed(model=DocumentChunk) == len(CASES)
    assert reembed.reembed(model=Memory) == 1
    assert reembed.reembed(model=DocumentChunk) == 0
    monkeypatch.setitem(client.app.dependency_overrides, embedder_dep, lambda: embedder)
    _evaluate(client, 2, embedder.model_name)
    _evaluate(client, 3, embedder.model_name)

    assert client.get(f"/api/v1/memories/{memory.json()['id']}").json()["embedding_model"] == embedder.model_name
    earlier = client.post("/api/v1/documents/search", json={
        "query": CASES[0][2], "namespaces": [NAMESPACE], "as_of": "2026-05-31T00:00:00Z",
    })
    assert earlier.status_code == 200 and not earlier.json()["hits"]
