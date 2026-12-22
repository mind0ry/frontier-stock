"""지식 그래프 API: 노드 upsert·검색·단건, 관계 등록, 본문에 언급된 개체 조회(`POST /mentions`), 이웃 탐색(`GET /api/v1/graph/nodes/{id}/neighbors?depth=&as_of=&status=&relation=`)."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from frontier_memory.db import get_session
from frontier_memory.knowledge_graph import service
from frontier_memory.knowledge_graph.schemas import (
    EdgeCreate,
    EdgeOut,
    EdgeStatus,
    MentionsOut,
    MentionsRequest,
    NeighborsOut,
    NodeOut,
    NodeType,
    NodeUpsert,
    Relation,
)

router = APIRouter(prefix="/api/v1/graph", tags=["graph"])
SessionDep = Annotated[Session, Depends(get_session)]


def _error(code: int, error: str, message: str) -> HTTPException:
    return HTTPException(code, {"code": error, "message": message})


@router.post("/nodes", response_model=NodeOut, status_code=status.HTTP_201_CREATED)
def upsert_node(body: NodeUpsert, response: Response, session: SessionDep):
    try:
        node, created = service.upsert_node(session, body)
    except service.GraphConflict as exc:
        raise _error(409, "conflict", str(exc))
    if not created:
        response.status_code = status.HTTP_200_OK
    return node


@router.get("/nodes", response_model=list[NodeOut])
def search_nodes(
    session: SessionDep,
    namespace: str | None = None,
    node_type: NodeType | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    return service.search_nodes(session, namespace, node_type, q, limit)


@router.get("/nodes/{node_id}", response_model=NodeOut)
def get_node(node_id: uuid.UUID, session: SessionDep):
    try:
        return service.get_node(session, node_id)
    except service.GraphNotFound:
        raise _error(404, "not_found", "node not found")


@router.post("/edges", response_model=EdgeOut, status_code=status.HTTP_201_CREATED)
def add_edge(body: EdgeCreate, response: Response, session: SessionDep):
    try:
        edge, created = service.add_edge(session, body)
    except service.GraphNotFound:
        raise _error(404, "not_found", "node not found")
    except service.GraphConflict as exc:
        raise _error(409, "conflict", str(exc))
    if not created:
        response.status_code = status.HTTP_200_OK
    return edge


@router.get("/nodes/{node_id}/neighbors", response_model=NeighborsOut)
def neighbors(
    node_id: uuid.UUID,
    session: SessionDep,
    depth: Annotated[int, Query(ge=1, le=service.MAX_DEPTH)] = 1,
    as_of: datetime | None = None,
    status_filter: Annotated[list[EdgeStatus] | None, Query(alias="status")] = None,
    relation: Annotated[list[Relation] | None, Query()] = None,
):
    if as_of is not None and as_of.tzinfo is None:
        raise _error(400, "bad_request", "as_of must include timezone")
    try:
        nodes, edges = service.neighbors(session, node_id, depth, as_of, status_filter, relation)
    except service.GraphNotFound:
        raise _error(404, "not_found", "node not found")
    return NeighborsOut(
        center=node_id, depth=depth, as_of=as_of,
        nodes=[NodeOut.model_validate(n) for n in nodes], edges=[EdgeOut.model_validate(e) for e in edges],
    )


@router.post("/mentions", response_model=MentionsOut)
def mentions(body: MentionsRequest, session: SessionDep):
    """본문에 언급된 개체와 관계 조회 (업무 컨텍스트 조합용)."""
    ids, nodes, edges = service.mentions(session, body.text, body.namespaces, body.as_of, body.limit)
    return MentionsOut(
        mentioned=ids, nodes=[NodeOut.model_validate(n) for n in nodes], edges=[EdgeOut.model_validate(e) for e in edges]
    )
