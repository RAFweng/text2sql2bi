from app.repositories.query_history import delete_query_history, list_query_history

from app.schemas.schema import QueryHistoryRecord


async def get_query_history(limit: int):
    history_records = await list_query_history(limit)

    records = []
    for history_record in history_records:
        records.append(QueryHistoryRecord(**history_record))

    return records


async def remove_query_history(history_id: int) -> bool:
    return await delete_query_history(history_id)
