"""PostgreSQL 数据源实现。

表结构从 pg_catalog 反射（类型 / nullable / 主键 / 外键 / COMMENT 注释），
并对每列取样示例值；执行保留只读事务 + 语句超时。
"""
from __future__ import annotations

from fastapi.encoders import jsonable_encoder
from psycopg_pool import AsyncConnectionPool

from app.core.config import settings
from app.core.pg_types import pg_oid_to_kind
from app.datasources.base import (
    ColumnSchema,
    DataSource,
    ForeignKey,
    QueryResult,
    TableSchema,
)

_EXAMPLE_LIMIT = 50   # 取样最多扫前 50 行，去重后取 2 个示例值


class PostgresDataSource(DataSource):
    def __init__(self, id: str, dsn: str):
        self.id = id
        self.dsn = dsn
        self.engine = "postgres"
        self.dialect = "postgres"
        self._pool: AsyncConnectionPool | None = None

    async def _get_pool(self) -> AsyncConnectionPool:
        if self._pool is None:
            self._pool = AsyncConnectionPool(
                conninfo=self.dsn,
                min_size=1,
                max_size=10,
                open=False,
                timeout=10,
            )
            await self._pool.open(wait=True)
        return self._pool

    async def get_table_schemas(self) -> list[TableSchema]:
        pool = await self._get_pool()
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                # 1) 列：表名 / 列名 / 类型 / 非空 / 注释
                await cur.execute(
                    """
                    SELECT t.relname, a.attname,
                           format_type(a.atttypid, a.atttypmod),
                           a.attnotnull,
                           col_description(t.oid, a.attnum)
                    FROM pg_class t
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    JOIN pg_attribute a
                         ON a.attrelid = t.oid AND a.attnum > 0 AND NOT a.attisdropped
                    WHERE n.nspname = 'public'
                      AND t.relkind = 'r'
                      AND t.relname NOT LIKE 'bi_%'
                    ORDER BY t.relname, a.attnum
                    """
                )
                col_rows = await cur.fetchall()

                # 2) 主键
                await cur.execute(
                    """
                    SELECT t.relname, a.attname
                    FROM pg_constraint c
                    JOIN pg_class t ON t.oid = c.conrelid
                    JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = ANY(c.conkey)
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    WHERE c.contype = 'p'
                      AND n.nspname = 'public'
                      AND t.relname NOT LIKE 'bi_%'
                    """
                )
                pk_rows = {(r[0], r[1]) for r in await cur.fetchall()}

                # 3) 外键（unnest + ordinality，正确处理复合外键）
                await cur.execute(
                    """
                    SELECT t.relname, a.attname, rt.relname, ra.attname
                    FROM pg_constraint c
                    JOIN pg_class t ON t.oid = c.conrelid
                    JOIN pg_class rt ON rt.oid = c.confrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    CROSS JOIN LATERAL unnest(c.conkey) WITH ORDINALITY AS con(attnum, ord)
                    CROSS JOIN LATERAL unnest(c.confkey) WITH ORDINALITY AS conf(attnum, ord)
                    JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = con.attnum
                    JOIN pg_attribute ra ON ra.attrelid = rt.oid AND ra.attnum = conf.attnum
                    WHERE c.contype = 'f'
                      AND n.nspname = 'public'
                      AND t.relname NOT LIKE 'bi_%'
                      AND con.ord = conf.ord
                    """
                )
                fk_rows = await cur.fetchall()

                # 4) 按表分组
                tables: dict[str, TableSchema] = {}
                order: list[str] = []
                for relname, attname, data_type, not_null, comment in col_rows:
                    if relname not in tables:
                        tables[relname] = TableSchema(name=relname, columns=[], foreign_keys=[])
                        order.append(relname)
                    tables[relname].columns.append(
                        ColumnSchema(
                            name=attname,
                            data_type=data_type,
                            nullable=not not_null,
                            primary_key=(relname, attname) in pk_rows,
                            comment=comment,
                        )
                    )
                for relname, attname, ref_table, ref_column in fk_rows:
                    tables[relname].foreign_keys.append(
                        ForeignKey(column=attname, ref_table=ref_table, ref_column=ref_column)
                    )

                # 5) 取样示例值（同一连接内完成）
                for relname in order:
                    await self._fill_examples(cur, tables[relname])

        return [tables[n] for n in order]

    async def _fill_examples(self, cur, table: TableSchema) -> None:
        for col in table.columns:
            try:
                await cur.execute(
                    f'SELECT "{col.name}" FROM "{table.name}" '
                    f'WHERE "{col.name}" IS NOT NULL LIMIT {_EXAMPLE_LIMIT}'
                )
                values = [r[0] for r in await cur.fetchall()]
                seen: set[str] = set()
                examples: list[str] = []
                for v in values:
                    key = repr(v)
                    if key in seen:
                        continue
                    seen.add(key)
                    examples.append(str(v))
                    if len(examples) >= 2:
                        break
                if examples:
                    col.example = examples
            except Exception:
                pass  # 取样失败不阻塞 schema 构建

    async def execute(self, sql: str) -> QueryResult:
        pool = await self._get_pool()
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SET TRANSACTION READ ONLY")
                await cur.execute(
                    f"SET LOCAL statement_timeout = {settings.SQL_TIMEOUT_SECONDS * 1000}"
                )
                await cur.execute(sql.strip().rstrip(";"))
                rows = await cur.fetchall()

                columns = [desc.name for desc in cur.description] if cur.description else []
                column_types: dict[str, str] = {}
                if cur.description:
                    column_types = {
                        desc.name: pg_oid_to_kind(desc.type_code)
                        for desc in cur.description
                    }
                    column_types = {k: v for k, v in column_types.items() if v is not None}

                return QueryResult(
                    columns=columns,
                    rows=jsonable_encoder([list(r) for r in rows]),
                    column_types=column_types,
                )

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
