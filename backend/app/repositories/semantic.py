"""语义层数据访问（meta 库 bi_semantic 表，按 datasource_id 隔离）。"""
from app.repositories.database import create_meta_pool

_SELECT = (
    "SELECT id, datasource_id, kind, table_name, column_name, "
    "name, content, aliases, enabled, created_at, updated_at FROM bi_semantic"
)


def _to_dict(row) -> dict:
    return {
        "id": row[0],
        "datasource_id": row[1],
        "kind": row[2],
        "table_name": row[3],
        "column_name": row[4],
        "name": row[5],
        "content": row[6],
        "aliases": list(row[7]) if row[7] else [],
        "enabled": row[8],
        "created_at": row[9].isoformat(),
        "updated_at": row[10].isoformat(),
    }


async def list_semantics(
        datasource_id: str,
        kind: str | None = None,
        q: str | None = None,
        limit: int = 200,
) -> list[dict]:
    pool = await create_meta_pool()
    sql = f"{_SELECT} WHERE datasource_id = %s"
    params: list = [datasource_id]
    if kind:
        sql += " AND kind = %s"
        params.append(kind)
    if q:
        sql += " AND (name ILIKE %s OR content ILIKE %s)"
        like = f"%{q}%"
        params += [like, like]
    sql += " ORDER BY kind, table_name NULLS LAST, column_name NULLS LAST, id LIMIT %s"
    params.append(limit)

    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(sql, params)
            return [_to_dict(r) for r in await cur.fetchall()]


async def list_all_semantics(datasource_id: str) -> list[dict]:
    """取当前库全部语义（供 Qdrant 全量对齐）。"""
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                f"{_SELECT} WHERE datasource_id = %s ORDER BY id",
                (datasource_id,),
            )
            return [_to_dict(r) for r in await cur.fetchall()]


async def get_semantic(datasource_id: str, semantic_id: int) -> dict | None:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                f"{_SELECT} WHERE id = %s AND datasource_id = %s",
                (semantic_id, datasource_id),
            )
            row = await cur.fetchone()
    return _to_dict(row) if row else None


async def create_semantic(datasource_id: str, body) -> dict:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO bi_semantic
                    (datasource_id, kind, table_name, column_name, name, content, aliases, enabled)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, datasource_id, kind, table_name, column_name,
                          name, content, aliases, enabled, created_at, updated_at
                """,
                (
                    datasource_id, body.kind, body.table_name, body.column_name,
                    body.name, body.content, body.aliases, body.enabled,
                ),
            )
            row = await cur.fetchone()
            await conn.commit()
    return _to_dict(row)


async def update_semantic(datasource_id: str, semantic_id: int, body) -> dict | None:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                UPDATE bi_semantic
                   SET kind = %s, table_name = %s, column_name = %s,
                       name = %s, content = %s, aliases = %s, enabled = %s,
                       updated_at = now()
                 WHERE id = %s AND datasource_id = %s
                RETURNING id, datasource_id, kind, table_name, column_name,
                          name, content, aliases, enabled, created_at, updated_at
                """,
                (
                    body.kind, body.table_name, body.column_name,
                    body.name, body.content, body.aliases, body.enabled,
                    semantic_id, datasource_id,
                ),
            )
            row = await cur.fetchone()
            await conn.commit()
    return _to_dict(row) if row else None


async def delete_semantic(datasource_id: str, semantic_id: int) -> bool:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM bi_semantic WHERE id = %s AND datasource_id = %s",
                (semantic_id, datasource_id),
            )
            deleted = cur.rowcount > 0
            await conn.commit()
    return deleted
