"""Schema 同步接口：采集表结构写入向量库。"""
from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.schemas.schema import SchemaSyncResponse
from app.services.schema_catalog import sync_schema

router = APIRouter(
    prefix="/schema",
    tags=["schema"],
)


@router.post("/sync", response_model=SchemaSyncResponse, summary="同步Schema")
async def schema_sync():
    try:
        nums = await sync_schema()
        return SchemaSyncResponse(
            tables=nums,
            collection=settings.QDRANT_COLLECTION
        )
    except Exception as e:
        raise HTTPException(status_code=503,
                            detail=f"Schema同步失败：{e}")
