from app.core.database import create_meta_pool


async def save_query_history(
        question: str,
        sql: str,
        duration_ms: int,
        chart_type: str,
):
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "INSERT INTO bi_query_history (question, sql, duration_ms, chart_type) VALUES  (%s, %s, %s, %s)",
                (question, sql, duration_ms, chart_type)
            )
            await conn.commit()


async def list_query_history(limit: int = 100):
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT id, question, sql, duration_ms, created_at, chart_type FROM bi_query_history ORDER BY id DESC LIMIT %s",
                (limit,)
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


async def delete_query_history(history_id: int):
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM bi_query_history WHERE id = %s",
                (history_id,)
            )
            deleted = cur.rowcount > 0
            await conn.commit()
    return deleted

