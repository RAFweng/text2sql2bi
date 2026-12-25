"""语义层接口：CRUD + 全量对齐向量。"""
from fastapi import APIRouter, HTTPException, Query

from app.schemas.schema import Semantic, SemanticUpsert
from app.services import semantic as service
from app.services import vector_store

router = APIRouter(prefix="/semantic", tags=["semantic"])


@router.get("", response_model=list[Semantic], summary="语义层列表")
async def list_semantic(
        kind: str | None = Query(default=None),
        q: str | None = Query(default=None),
        limit: int = Query(default=200, ge=1, le=500),
):
    return await service.list_semantics(kind=kind, q=q, limit=limit)


@router.post("", response_model=Semantic, summary="新增语义条目")
async def create_semantic(body: SemanticUpsert):
    return await service.create_semantic(body)


@router.put("/{semantic_id}", response_model=Semantic, summary="修改语义条目")
async def update_semantic(semantic_id: int, body: SemanticUpsert):
    result = await service.update_semantic(semantic_id, body)
    if result is None:
        raise HTTPException(status_code=404, detail="语义条目不存在")
    return result


@router.delete("/{semantic_id}", status_code=204, summary="删除语义条目")
async def delete_semantic(semantic_id: int):
    if not await service.delete_semantic(semantic_id):
        raise HTTPException(status_code=404, detail="语义条目不存在")


@router.post("/sync", summary="全量对齐语义层向量")
async def sync_semantic():
    try:
        n = await vector_store.sync_semantic()
        return {"semantic": n}
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"语义层同步失败：{e}")
