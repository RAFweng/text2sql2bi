"""查询接口：自然语言 → SQL → 数据 → 图表。"""
from fastapi import APIRouter

from app.schemas.schema import QueryResponse, QueryRequest
from app.services.query import run_query

router = APIRouter(prefix="/query", tags=["query"])

@router.post("", response_model=QueryResponse)
async def query(body: QueryRequest) -> QueryResponse:
    return await run_query(body)



