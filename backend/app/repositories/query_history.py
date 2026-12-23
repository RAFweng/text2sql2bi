"""查询历史的数据访问（meta 库 bi_query_history 表，按 datasource_id 隔离）。"""
from app.repositories.database import create_meta_pool


async def save_query_history(
        datasource_id: str,
        question: str,
        sql: str,
        duration_ms: int,
        chart_type: str,
):
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "INSERT INTO bi_query_history (datasource_id, question, sql, duration_ms, chart_type) "
                "VALUES (%s, %s, %s, %s, %s)",
                (datasource_id, question, sql, duration_ms, chart_type),
            )
            await conn.commit()


async def list_query_history(datasource_id: str, limit: int = 100):
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT id, question, sql, duration_ms, created_at, chart_type "
                "FROM bi_query_history WHERE datasource_id = %s ORDER BY id DESC LIMIT %s",
                (datasource_id, limit),
            )
            rows = await cur.fetchall()

            return [
                {
                    "id": row[0],
                    "question": row[1],
                    "sql": row[2],
                    "duration_ms": row[3],
                    "created_at": row[4].isoformat(),
                    "chart_type": row[5],
                } for row in rows
            ]


async def delete_query_history(datasource_id: str, history_id: int):
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM bi_query_history WHERE id = %s AND datasource_id = %s",
                (history_id, datasource_id),
            )
            deleted = cur.rowcount > 0
            await conn.commit()
    return deleted
