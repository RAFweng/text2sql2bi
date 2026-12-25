"""指标层接口：CRUD + 全量对齐向量。"""
from fastapi import APIRouter, HTTPException, Query

from app.schemas.schema import Metric, MetricUpsert
from app.services import metric as service
from app.services import vector_store

router = APIRouter(prefix="/metric", tags=["metric"])


@router.get("", response_model=list[Metric], summary="指标层列表")
async def list_metric(
        q: str | None = Query(default=None),
        limit: int = Query(default=200, ge=1, le=500),
):
    return await service.list_metrics(q=q, limit=limit)


@router.post("", response_model=Metric, summary="新增指标")
async def create_metric(body: MetricUpsert):
    return await service.create_metric(body)


@router.put("/{metric_id}", response_model=Metric, summary="修改指标")
async def update_metric(metric_id: int, body: MetricUpsert):
    result = await service.update_metric(metric_id, body)
    if result is None:
        raise HTTPException(status_code=404, detail="指标不存在")
    return result


@router.delete("/{metric_id}", status_code=204, summary="删除指标")
async def delete_metric(metric_id: int):
    if not await service.delete_metric(metric_id):
        raise HTTPException(status_code=404, detail="指标不存在")


@router.post("/sync", summary="全量对齐指标层向量")
async def sync_metric():
    try:
        n = await vector_store.sync_metric()
        return {"metric": n}
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"指标层同步失败：{e}")
