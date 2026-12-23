"""看板的数据访问（meta 库 bi_dashboard 表，按 datasource_id 隔离）。"""
import json
import uuid

from app.repositories.database import create_meta_pool
from app.schemas.schema import DashboardCreate


async def list_dashboards(datasource_id: str) -> list[dict]:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT CAST(id AS TEXT) AS id, name, description, definition, created_at, updated_at
                FROM bi_dashboard
                WHERE datasource_id = %s
                ORDER BY updated_at DESC
                """,
                (datasource_id,),
            )
            result = [{
                "id": row[0],
                "name": row[1],
                "description": row[2],
                "definition": row[3],
                "created_at": row[4].isoformat(),
                "updated_at": row[5].isoformat(),
            } for row in await cur.fetchall()]

        return result


async def create_dashboard(datasource_id: str, body: DashboardCreate) -> dict:
    dashboard_id = str(uuid.uuid4())
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO bi_dashboard (id, datasource_id, name, description, definition)
                VALUES (%s, %s, %s, %s, %s::jsonb)
                RETURNING id::text, name, description, definition, created_at, updated_at
                """,
                (
                    dashboard_id,
                    datasource_id,
                    body.name,
                    body.description,
                    json.dumps(body.definition, ensure_ascii=False),
                ),
            )
            row = await cur.fetchone()

    return {
        "id": row[0],
        "name": row[1],
        "description": row[2],
        "definition": row[3],
        "created_at": row[4].isoformat(),
        "updated_at": row[5].isoformat(),
    }


async def delete_dashboard(datasource_id: str, dashboard_id: str) -> bool:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM bi_dashboard WHERE id = %s::uuid AND datasource_id = %s",
                (dashboard_id, datasource_id),
            )
            deleted = cur.rowcount > 0
            await conn.commit()
    return deleted
