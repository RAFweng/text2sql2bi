"""语义层 / 指标层的 Qdrant 向量存储与检索。

每个数据源两个独立 collection（延续 schema 的隔离约定）：
  - 语义层：{QDRANT_COLLECTION}_semantic_{ds_id}
  - 指标层：{QDRANT_COLLECTION}_metric_{ds_id}

语义 / 指标在向量层的处理完全同构，统一用 kind（"semantic" | "metric"）参数化；
point id 由 PG 主键派生，支持单条精确定位 upsert / 删除；
payload 里 `_doc` 存向量化文本，`id` 保留 PG 主键，其余字段原样透传。

本模块只负责「条目 ↔ 向量」的映射，不做容错与业务编排（由 service 层决定）。
"""
import uuid

from qdrant_client import models

from app.core.clients import get_qdrant, embed_texts
from app.core.config import settings
from app.datasources import get_datasource

SEMANTIC = "semantic"
METRIC = "metric"

# 检索默认参数：语义/指标各取 top-k，低于 min_score 的不召回（宁缺毋滥）。
# 阈值依据 mini-dev 实测 score 分布：语义中位 0.54、指标中位 0.45。
SEMANTIC_TOP_K = 3
METRIC_TOP_K = 3
SEMANTIC_MIN_SCORE = 0.5
METRIC_MIN_SCORE = 0.4


def _collection_name(kind: str, datasource_id: str) -> str:
    return f"{settings.QDRANT_COLLECTION}_{kind}_{datasource_id}"


def _point_id(kind: str, datasource_id: str, record_id: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"text2sql2bi:{kind}:{datasource_id}:{record_id}"))


async def _ensure_collection(kind: str, datasource_id: str) -> None:
    qdrant = get_qdrant()
    name = _collection_name(kind, datasource_id)
    if not await qdrant.collection_exists(collection_name=name):
        await qdrant.create_collection(
            collection_name=name,
            vectors_config=models.VectorParams(
                size=settings.EMBEDDING_DIM,
                distance=models.Distance.COSINE,
            ),
        )


# ── 向量化文本 ────────────────────────────────────────────
def _semantic_doc_text(r: dict) -> str:
    kind = r["kind"]
    parts = []

    if kind == "rule":
        parts.append("[rule]")   # rule 无定位字段，正文即 content，name 仅作前端标题
    else:
        scope = r.get("table_name") or ""
        if r.get("column_name"):
            scope = f"{scope}.{r['column_name']}"
        name = r.get("name") or ""
        # 定位字段已出现在 scope 里，name 仅在它是友好别名（≠ 定位字段）时才有增量价值
        extra = name if name and name != r.get("table_name") and name != r.get("column_name") else ""
        head = f"[{kind}] {scope}" + (f"（{extra}）" if extra else "")
        parts.append(head)

    if r.get("content"):
        parts.append(r["content"])
    if r.get("aliases"):
        parts.append("别名: " + ", ".join(r["aliases"]))
    return "\n".join(parts)


def _metric_doc_text(r: dict) -> str:
    parts = [f"指标 {r['name']}: {r['description']}", f"口径: {r['formula_nl']}"]
    if r.get("formula_sql"):
        parts.append(f"SQL: {r['formula_sql']}")
    if r.get("dimensions"):
        parts.append("维度: " + ", ".join(r["dimensions"]))
    if r.get("unit"):
        parts.append("单位: " + r["unit"])
    return "\n".join(parts)


_DOC_TEXT = {SEMANTIC: _semantic_doc_text, METRIC: _metric_doc_text}


def _payload(kind: str, r: dict) -> dict:
    return {**r, "_doc": _DOC_TEXT[kind](r)}


# ── 单条增量 ──────────────────────────────────────────────
async def upsert(kind: str, record: dict) -> None:
    ds_id = record["datasource_id"]
    await _ensure_collection(kind, ds_id)
    doc = _DOC_TEXT[kind](record)
    vectors = await embed_texts([doc])
    await get_qdrant().upsert(
        collection_name=_collection_name(kind, ds_id),
        points=[
            models.PointStruct(
                id=_point_id(kind, ds_id, record["id"]),
                vector=vectors[0],
                payload=_payload(kind, record),
            )
        ],
        wait=True,
    )


async def delete(kind: str, datasource_id: str, record_id: int) -> None:
    qdrant = get_qdrant()
    name = _collection_name(kind, datasource_id)
    if not await qdrant.collection_exists(collection_name=name):
        return
    await qdrant.delete(
        collection_name=name,
        points_selector=models.PointIdsList(points=[_point_id(kind, datasource_id, record_id)]),
        wait=True,
    )


# ── 全量对齐 ──────────────────────────────────────────────
async def _load_all(kind: str, datasource_id: str) -> list[dict]:
    if kind == SEMANTIC:
        from app.repositories.semantic import list_all_semantics
        return await list_all_semantics(datasource_id)
    if kind == METRIC:
        from app.repositories.metric import list_all_metrics
        return await list_all_metrics(datasource_id)
    raise ValueError(f"未知 kind: {kind}")


async def sync(kind: str, datasource_id: str) -> int:
    """把 PG 里的现状对齐到 Qdrant：删已不存在的、增改新增/变动的。"""
    records = await _load_all(kind, datasource_id)
    await _ensure_collection(kind, datasource_id)
    qdrant = get_qdrant()
    name = _collection_name(kind, datasource_id)

    db = {r["id"]: r for r in records}

    existing: dict[int, dict] = {}
    offset = None
    while True:
        pts, offset = await qdrant.scroll(
            collection_name=name, limit=100, offset=offset,
            with_payload=True, with_vectors=False,
        )
        for p in pts:
            payload = p.payload or {}
            pid = payload.get("id")
            if pid is not None:
                existing[pid] = {"point_id": p.id, "doc": payload.get("_doc")}
        if offset is None:
            break

    stale = [v["point_id"] for k, v in existing.items() if k not in db]
    if stale:
        await qdrant.delete(
            collection_name=name,
            points_selector=models.PointIdsList(points=stale),
            wait=True,
        )

    doc_text = _DOC_TEXT[kind]
    to_upsert = [
        r for r in records
        if r["id"] not in existing or existing[r["id"]]["doc"] != doc_text(r)
    ]
    if to_upsert:
        vectors = await embed_texts([doc_text(r) for r in to_upsert])
        points = [
            models.PointStruct(
                id=_point_id(kind, datasource_id, r["id"]),
                vector=v,
                payload=_payload(kind, r),
            )
            for r, v in zip(to_upsert, vectors, strict=True)
        ]
        await qdrant.upsert(collection_name=name, points=points, wait=True)

    return len(records)


# ── 检索 ──────────────────────────────────────────────────
async def search(
        kind: str,
        datasource_id: str,
        query_text: str,
        top_k: int,
        min_score: float | None = None,
        exclude_kinds: tuple[str, ...] | None = None,
) -> list[dict]:
    qdrant = get_qdrant()
    name = _collection_name(kind, datasource_id)
    if not await qdrant.collection_exists(collection_name=name):
        return []
    query_vector = (await embed_texts([query_text]))[0]

    query_filter = None
    if exclude_kinds:
        query_filter = models.Filter(
            must_not=[
                models.FieldCondition(key="kind", match=models.MatchValue(value=k))
                for k in exclude_kinds
            ]
        )

    result = await qdrant.query_points(
        collection_name=name,
        query=query_vector,
        query_filter=query_filter,
        limit=top_k,
        with_payload=True,
        with_vectors=False,
    )
    results = []
    for item in result.points:
        if min_score is not None and (item.score or 0) < min_score:
            continue
        d = dict(item.payload)
        d["score"] = item.score
        results.append(d)
    return results


# ── 便捷包装（语义化命名，便于调用点可读）────────────────
async def search_semantic_for(
        datasource_id: str,
        query_text: str,
        top_k: int = SEMANTIC_TOP_K,
        min_score: float | None = SEMANTIC_MIN_SCORE,
) -> list[dict]:
    # 语义检索默认排除 rule：rule（evidence）仅在评测时按题拼接，不进常规召回
    return await search(SEMANTIC, datasource_id, query_text, top_k,
                        min_score=min_score, exclude_kinds=("rule",))


async def search_metric_for(
        datasource_id: str,
        query_text: str,
        top_k: int = METRIC_TOP_K,
        min_score: float | None = METRIC_MIN_SCORE,
) -> list[dict]:
    return await search(METRIC, datasource_id, query_text, top_k, min_score=min_score)


async def search_semantic(query_text: str, top_k: int = SEMANTIC_TOP_K) -> list[dict]:
    return await search_semantic_for(get_datasource().id, query_text, top_k)


async def search_metric(query_text: str, top_k: int = METRIC_TOP_K) -> list[dict]:
    return await search_metric_for(get_datasource().id, query_text, top_k)


async def sync_semantic() -> int:
    return await sync(SEMANTIC, get_datasource().id)


async def sync_metric() -> int:
    return await sync(METRIC, get_datasource().id)


async def sync_semantic_for(datasource_id: str) -> int:
    return await sync(SEMANTIC, datasource_id)


async def sync_metric_for(datasource_id: str) -> int:
    return await sync(METRIC, datasource_id)
