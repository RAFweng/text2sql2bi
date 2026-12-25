"""指标层数据访问（meta 库 bi_metric 表，按 datasource_id 隔离）。"""
from app.repositories.database import create_meta_pool

_SELECT = (
    "SELECT id, datasource_id, name, description, formula_nl, formula_sql, "
    "aggregation, dimensions, unit, aliases, enabled, created_at, updated_at FROM bi_metric"
)


def _to_dict(row) -> dict:
    return {
        "id": row[0],
        "datasource_id": row[1],
        "name": row[2],
        "description": row[3],
        "formula_nl": row[4],
        "formula_sql": row[5],
        "aggregation": row[6],
        "dimensions": list(row[7]) if row[7] else [],
        "unit": row[8],
        "aliases": list(row[9]) if row[9] else [],
        "enabled": row[10],
        "created_at": row[11].isoformat(),
        "updated_at": row[12].isoformat(),
    }


async def list_metrics(
        datasource_id: str,
        q: str | None = None,
        limit: int = 200,
) -> list[dict]:
    pool = await create_meta_pool()
    sql = f"{_SELECT} WHERE datasource_id = %s"
    params: list = [datasource_id]
    if q:
        sql += " AND (name ILIKE %s OR description ILIKE %s OR formula_nl ILIKE %s)"
        like = f"%{q}%"
        params += [like, like, like]
    sql += " ORDER BY id LIMIT %s"
    params.append(limit)

    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(sql, params)
            return [_to_dict(r) for r in await cur.fetchall()]


async def list_all_metrics(datasource_id: str) -> list[dict]:
    """取当前库全部指标（供 Qdrant 全量对齐）。"""
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                f"{_SELECT} WHERE datasource_id = %s ORDER BY id",
                (datasource_id,),
            )
            return [_to_dict(r) for r in await cur.fetchall()]


async def get_metric(datasource_id: str, metric_id: int) -> dict | None:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                f"{_SELECT} WHERE id = %s AND datasource_id = %s",
                (metric_id, datasource_id),
            )
            row = await cur.fetchone()
    return _to_dict(row) if row else None


async def create_metric(datasource_id: str, body) -> dict:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO bi_metric
                    (datasource_id, name, description, formula_nl, formula_sql,
                     aggregation, dimensions, unit, aliases, enabled)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, datasource_id, name, description, formula_nl, formula_sql,
                          aggregation, dimensions, unit, aliases, enabled, created_at, updated_at
                """,
                (
                    datasource_id, body.name, body.description, body.formula_nl,
                    body.formula_sql, body.aggregation, body.dimensions,
                    body.unit, body.aliases, body.enabled,
                ),
            )
            row = await cur.fetchone()
            await conn.commit()
    return _to_dict(row)


async def update_metric(datasource_id: str, metric_id: int, body) -> dict | None:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                UPDATE bi_metric
                   SET name = %s, description = %s, formula_nl = %s, formula_sql = %s,
                       aggregation = %s, dimensions = %s, unit = %s, aliases = %s,
                       enabled = %s, updated_at = now()
                 WHERE id = %s AND datasource_id = %s
                RETURNING id, datasource_id, name, description, formula_nl, formula_sql,
                          aggregation, dimensions, unit, aliases, enabled, created_at, updated_at
                """,
                (
                    body.name, body.description, body.formula_nl, body.formula_sql,
                    body.aggregation, body.dimensions, body.unit, body.aliases,
                    body.enabled, metric_id, datasource_id,
                ),
            )
            row = await cur.fetchone()
            await conn.commit()
    return _to_dict(row) if row else None


async def delete_metric(datasource_id: str, metric_id: int) -> bool:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM bi_metric WHERE id = %s AND datasource_id = %s",
                (metric_id, datasource_id),
            )
            deleted = cur.rowcount > 0
            await conn.commit()
    return deleted
