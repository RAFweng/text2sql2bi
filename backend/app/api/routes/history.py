"""查询历史接口。"""
from fastapi import APIRouter, HTTPException, Query

from app.schemas.schema import QueryHistoryRecord
from app.services.history import get_query_history, remove_query_history

router = APIRouter(prefix="/history", tags=["history"])


@router.get("", response_model=list[QueryHistoryRecord])
async def history_list(limit: int = Query(default=100, ge=1, le=200), ):
    return await get_query_history(limit)

@router.delete("/{history_id}", status_code=204)
async def history_delete(history_id: int):
    if not await remove_query_history(history_id):
        raise HTTPException(status_code=404, detail="History not found")
