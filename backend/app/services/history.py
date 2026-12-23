"""查询历史服务：按数据源隔离的列表/删除。"""
from app.datasources import get_datasource
from app.repositories.query_history import delete_query_history, list_query_history

from app.schemas.schema import QueryHistoryRecord


async def get_query_history(limit: int):
    datasource_id = get_datasource().id
    history_records = await list_query_history(datasource_id, limit)

    records = []
    for history_record in history_records:
        records.append(QueryHistoryRecord(**history_record))

    return records


async def remove_query_history(history_id: int) -> bool:
    datasource_id = get_datasource().id
    return await delete_query_history(datasource_id, history_id)
