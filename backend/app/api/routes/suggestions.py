"""推荐问题接口：按当前数据源返回示例问题。"""
from fastapi import APIRouter

from app.datasources.suggestions import get_suggestions
from app.schemas.schema import SuggestionsResponse

router = APIRouter(prefix="/suggestions", tags=["suggestions"])


@router.get("", response_model=SuggestionsResponse, summary="获取当前数据源的推荐问题")
async def suggestions() -> SuggestionsResponse:
    return SuggestionsResponse(suggestions=get_suggestions())
