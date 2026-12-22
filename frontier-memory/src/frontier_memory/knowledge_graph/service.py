"""지식 그래프 로직: 노드 upsert(namespace·유형·이름 기준), 관계 등록(같은 출처의 같은 관계는 갱신), 이웃 탐색(깊이 1~2, 방향 무관, as_of·상태·관계 필터).

탐색은 너비 우선으로 단계마다 한 번 질의한다(규모가 작을 때 충분, 커지면 재귀 CTE로 교체).
"""

import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime

from sqlalchemy import Text, and_, cast, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from frontier_memory.knowledge_graph.models import KgEdge, KgNode
from frontier_memory.knowledge_graph.schemas import EdgeCreate, NodeUpsert

MAX_DEPTH = 2
MAX_EDGES = 500
# 본문에서 찾을 이름의 최소 길이(한 글자 이름은 우연히 겹치기 쉽다)와 최대 개체 수
MIN_MENTION_LENGTH = 2
MAX_MENTIONED = 20


class GraphNotFound(Exception):
    pass


class GraphConflict(Exception):
    pass


def _commit(session: Session) -> None:
    """동시 등록으로 고유 제약에 걸리면 500 대신 충돌(409)로 알린다. 재시도하면 갱신으로 처리된다."""
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise GraphConflict("modified concurrently, retry") from exc


def upsert_node(session: Session, data: NodeUpsert) -> tuple[KgNode, bool]:
    node = session.scalar(
        select(KgNode).where(KgNode.namespace == data.namespace, KgNode.node_type == data.node_type,
                             KgNode.name == data.name)
    )
    created = node is None
    if created:
        node = KgNode(id=uuid.uuid4(), namespace=data.namespace, node_type=data.node_type, name=data.name)
        session.add(node)
    node.aliases = sorted(set((node.aliases or []) + data.aliases))
    node.attributes = {**(node.attributes or {}), **data.attributes}
    node.source = data.source
    _commit(session)
    session.refresh(node)
    return node, created


def get_node(session: Session, node_id: uuid.UUID) -> KgNode:
    node = session.get(KgNode, node_id)
    if node is None:
        raise GraphNotFound(node_id)
    return node


def search_nodes(session: Session, namespace: str | None, node_type: str | None, q: str | None, limit: int) -> list[KgNode]:
    query = select(KgNode).order_by(KgNode.name).limit(limit)
    if namespace:
        query = query.where(KgNode.namespace == namespace)
    if node_type:
        query = query.where(KgNode.node_type == node_type)
    if q:
        query = query.where(or_(
            KgNode.name.icontains(q, autoescape=True), cast(KgNode.aliases, Text).icontains(q, autoescape=True)
        ))
    return list(session.scalars(query))


def add_edge(session: Session, data: EdgeCreate) -> tuple[KgEdge, bool]:
    src, dst = get_node(session, data.src_id), get_node(session, data.dst_id)
    if src.namespace != dst.namespace:
        raise GraphConflict("edges must connect nodes in the same namespace")
    edge = session.scalar(
        select(KgEdge).where(KgEdge.src_id == data.src_id, KgEdge.dst_id == data.dst_id,
                             KgEdge.relation == data.relation, KgEdge.source == data.source)
    )
    created = edge is None
    if edge is not None and edge.status == "confirmed" and data.status == "inferred":
        raise GraphConflict("a confirmed edge cannot be downgraded to inferred")
    if created:
        edge = KgEdge(id=uuid.uuid4(), namespace=src.namespace, src_id=data.src_id, dst_id=data.dst_id,
                      relation=data.relation, source=data.source)
        session.add(edge)
    edge.status, edge.confidence, edge.source_ref = data.status, data.confidence, data.source_ref
    edge.valid_from, edge.valid_until, edge.evidence = data.valid_from, data.valid_until, data.evidence
    _commit(session)
    session.refresh(edge)
    return edge, created


def bfs(edges_by_node, start: uuid.UUID, depth: int) -> tuple[set[uuid.UUID], dict]:
    """순수 너비 우선 탐색 (테스트용 겸 로직 기준). edges_by_node(node_ids) → 그 노드들에 닿는 관계 목록."""
    visited = {start}
    frontier = {start}
    found: dict = {}
    for _ in range(depth):
        if not frontier:
            break
        next_frontier = set()
        for edge in edges_by_node(frontier):
            found[edge.id] = edge
            for node_id in (edge.src_id, edge.dst_id):
                if node_id not in visited:
                    visited.add(node_id)
                    next_frontier.add(node_id)
        frontier = next_frontier
    return visited, found


def neighbors(
    session: Session,
    node_id: uuid.UUID,
    depth: int = 1,
    as_of: datetime | None = None,
    statuses: Iterable[str] | None = None,
    relations: Iterable[str] | None = None,
) -> tuple[list[KgNode], list[KgEdge]]:
    get_node(session, node_id)
    depth = max(1, min(depth, MAX_DEPTH))
    filters = []
    if as_of:
        filters += [or_(KgEdge.valid_from.is_(None), KgEdge.valid_from <= as_of),
                    or_(KgEdge.valid_until.is_(None), KgEdge.valid_until > as_of)]
    if statuses:
        filters.append(KgEdge.status.in_(list(statuses)))
    if relations:
        filters.append(KgEdge.relation.in_(list(relations)))

    def edges_by_node(ids):
        return session.scalars(
            select(KgEdge).where(or_(KgEdge.src_id.in_(ids), KgEdge.dst_id.in_(ids)), *filters)
            .order_by(KgEdge.created_at.desc(), KgEdge.id).limit(MAX_EDGES)
        ).all()

    node_ids, edges = bfs(edges_by_node, node_id, depth)
    nodes = list(session.scalars(select(KgNode).where(KgNode.id.in_(node_ids)).order_by(KgNode.name)))
    return nodes, list(edges.values())


def mentions_query(text: str, namespaces: Sequence[str]):
    """본문에 이름·별칭·종목 ID가 (대소문자 무관) 나오는 개체. 긴 이름을 우선한다."""

    def in_text(column):
        return and_(func.length(column) >= MIN_MENTION_LENGTH, func.strpos(text.lower(), func.lower(column)) > 0)

    alias = func.jsonb_array_elements_text(KgNode.aliases).table_valued("value")
    return (
        select(KgNode)
        .where(
            KgNode.namespace.in_(namespaces),
            or_(
                in_text(KgNode.name),
                in_text(KgNode.attributes["instrument_id"].astext),
                exists(select(1).select_from(alias).where(in_text(alias.c.value)).correlate(KgNode)),
            ),
        )
        .order_by(func.length(KgNode.name).desc(), KgNode.id)
        .limit(MAX_MENTIONED)
    )


def mentions(
    session: Session, text: str, namespaces: Sequence[str], as_of: datetime | None, limit: int
) -> tuple[list[uuid.UUID], list[KgNode], list[KgEdge]]:
    """반환: (언급된 개체 id, 언급된 개체와 관계 상대 개체, 관계 최대 limit개 — confirmed 우선)."""
    mentioned = session.scalars(mentions_query(text, namespaces)).all()
    ids = [n.id for n in mentioned]
    if not ids:
        return [], [], []
    query = select(KgEdge).where(or_(KgEdge.src_id.in_(ids), KgEdge.dst_id.in_(ids)))
    if as_of:
        query = query.where(KgEdge.valid_from <= as_of, or_(KgEdge.valid_until.is_(None), KgEdge.valid_until > as_of))
    else:
        query = query.where(or_(KgEdge.valid_until.is_(None), KgEdge.valid_until > func.now()))
    edges = session.scalars(query.order_by(KgEdge.status, KgEdge.created_at.desc(), KgEdge.id).limit(limit)).all()
    node_ids = set(ids) | {i for e in edges for i in (e.src_id, e.dst_id)}
    nodes = session.scalars(select(KgNode).where(KgNode.id.in_(node_ids)).order_by(KgNode.name)).all()
    return ids, list(nodes), list(edges)
