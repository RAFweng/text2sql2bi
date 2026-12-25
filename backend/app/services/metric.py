"""指标层 CRUD：PG 持久化 + Qdrant 增量同步。"""
import logging

from app.datasources import get_datasource
from app.repositories import metric as repo
from app.schemas.schema import Metric, MetricUpsert
from app.services import vector_store

logger = logging.getLogger(__name__)


async def list_metrics(q: str | None = None, limit: int = 200) -> list[Metric]:
    rows = await repo.list_metrics(get_datasource().id, q=q, limit=limit)
    return [Metric(**r) for r in rows]


async def create_metric(body: MetricUpsert) -> Metric:
    record = await repo.create_metric(get_datasource().id, body)
    await _sync_upsert(record)
    return Metric(**record)


async def update_metric(metric_id: int, body: MetricUpsert) -> Metric | None:
    record = await repo.update_metric(get_datasource().id, metric_id, body)
    if record:
        await _sync_upsert(record)
        return Metric(**record)
    return None


async def delete_metric(metric_id: int) -> bool:
    ds_id = get_datasource().id
    ok = await repo.delete_metric(ds_id, metric_id)
    if ok:
        await _sync_delete(ds_id, metric_id)
    return ok


async def _sync_upsert(record: dict) -> None:
    try:
        await vector_store.upsert(vector_store.METRIC, record)
    except Exception as e:
        logger.warning("指标层 Qdrant 同步失败：%s: %s", e.__class__.__name__, e)


async def _sync_delete(ds_id: str, record_id: int) -> None:
    try:
        await vector_store.delete(vector_store.METRIC, ds_id, record_id)
    except Exception as e:
        logger.warning("指标层 Qdrant 删除失败：%s: %s", e.__class__.__name__, e)
