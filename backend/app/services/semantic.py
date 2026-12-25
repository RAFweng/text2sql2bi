"""语义层 CRUD：PG 持久化 + Qdrant 增量同步。"""
import logging

from app.datasources import get_datasource
from app.repositories import semantic as repo
from app.schemas.schema import Semantic, SemanticUpsert
from app.services import vector_store

logger = logging.getLogger(__name__)


async def list_semantics(kind: str | None = None, q: str | None = None, limit: int = 200) -> list[Semantic]:
    rows = await repo.list_semantics(get_datasource().id, kind=kind, q=q, limit=limit)
    return [Semantic(**r) for r in rows]


async def create_semantic(body: SemanticUpsert) -> Semantic:
    record = await repo.create_semantic(get_datasource().id, body)
    await _sync_upsert(record)
    return Semantic(**record)


async def update_semantic(semantic_id: int, body: SemanticUpsert) -> Semantic | None:
    record = await repo.update_semantic(get_datasource().id, semantic_id, body)
    if record:
        await _sync_upsert(record)
        return Semantic(**record)
    return None


async def delete_semantic(semantic_id: int) -> bool:
    ds_id = get_datasource().id
    ok = await repo.delete_semantic(ds_id, semantic_id)
    if ok:
        await _sync_delete(ds_id, semantic_id)
    return ok


async def _sync_upsert(record: dict) -> None:
    try:
        await vector_store.upsert(vector_store.SEMANTIC, record)
    except Exception as e:
        logger.warning("语义层 Qdrant 同步失败：%s: %s", e.__class__.__name__, e)


async def _sync_delete(ds_id: str, record_id: int) -> None:
    try:
        await vector_store.delete(vector_store.SEMANTIC, ds_id, record_id)
    except Exception as e:
        logger.warning("语义层 Qdrant 删除失败：%s: %s", e.__class__.__name__, e)
