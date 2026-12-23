"""SQLite 数据源实现（只读）。

表结构从 sqlite_master + PRAGMA table_info / foreign_key_list 反射；
列注释读 BIRD 风格的 database_description/*.csv；
每列取样示例值；列类型用结果值启发式推断（number/date/text）。
"""
from __future__ import annotations

import asyncio
import csv
import re
import sqlite3
from numbers import Number
from pathlib import Path

from app.datasources.base import (
    ColumnSchema,
    DataSource,
    ForeignKey,
    QueryResult,
    TableSchema,
)

_DATE_RE = re.compile(
    r"^\d{4}[-/]\d{1,2}([-/]\d{1,2})?([ T]\d{1,2}(:\d{2})?(:\d{2})?)?$"
)
_EXAMPLE_LIMIT = 50   # 取样最多扫前 50 行，去重后取 2 个示例值


class SQLiteDataSource(DataSource):
    def __init__(self, id: str, path):
        self.id = id
        self.path = str(path)
        self.engine = "sqlite"
        self.dialect = "sqlite"

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)

    # ── 表结构 ─────────────────────────────────────────────
    async def get_table_schemas(self) -> list[TableSchema]:
        return await asyncio.to_thread(self._get_table_schemas_sync)

    def _get_table_schemas_sync(self) -> list[TableSchema]:
        conn = self._connect()
        try:
            tables = [
                r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ).fetchall()
            ]
            descriptions = self._load_descriptions()
            schemas: list[TableSchema] = []
            for t in tables:
                cols = conn.execute(f'PRAGMA table_info("{t}")').fetchall()
                fks = conn.execute(f'PRAGMA foreign_key_list("{t}")').fetchall()
                table = TableSchema(name=t, columns=[], foreign_keys=[])

                col_comments = descriptions.get(t, {})
                for col in cols:
                    cname, ctype, notnull, pk = col[1], col[2], col[3], col[5]
                    table.columns.append(
                        ColumnSchema(
                            name=cname,
                            data_type=ctype or "TEXT",
                            nullable=not notnull,
                            primary_key=bool(pk),
                            comment=col_comments.get(cname),
                        )
                    )
                for fk in fks:  # id, seq, table, from, to, on_update, on_delete, match
                    table.foreign_keys.append(
                        ForeignKey(column=fk[3], ref_table=fk[2], ref_column=fk[4])
                    )

                self._fill_examples(conn, table)
                schemas.append(table)
            return schemas
        finally:
            conn.close()

    def _load_descriptions(self) -> dict[str, dict[str, str]]:
        """读 database_description/{table}.csv，返回 {表名: {列名: 注释}}。

        注释取 column_description，且跳过与列名相同的冗余描述。
        """
        desc_dir = Path(self.path).parent / "database_description"
        if not desc_dir.exists():
            return {}

        result: dict[str, dict[str, str]] = {}
        for csv_path in desc_dir.glob("*.csv"):
            col_comments: dict[str, str] = {}
            try:
                with open(csv_path, encoding="utf-8-sig", newline="") as f:
                    for row in csv.DictReader(f):
                        orig = (row.get("original_column_name") or "").strip()
                        comment = (row.get("column_description") or "").strip()
                        if orig and comment and comment != orig:
                            col_comments[orig] = comment
            except Exception:
                continue
            if col_comments:
                result[csv_path.stem] = col_comments
        return result

    def _fill_examples(self, conn: sqlite3.Connection, table: TableSchema) -> None:
        for col in table.columns:
            try:
                rows = conn.execute(
                    f'SELECT "{col.name}" FROM "{table.name}" '
                    f'WHERE "{col.name}" IS NOT NULL LIMIT {_EXAMPLE_LIMIT}'
                ).fetchall()
                seen: set[str] = set()
                examples: list[str] = []
                for (v,) in rows:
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

    # ── 执行 ───────────────────────────────────────────────
    async def execute(self, sql: str) -> QueryResult:
        return await asyncio.to_thread(self._execute_sync, sql)

    def _execute_sync(self, sql: str) -> QueryResult:
        conn = self._connect()
        try:
            cur = conn.execute(sql.strip().rstrip(";"))
            rows = cur.fetchall()
            columns = [d[0] for d in cur.description] if cur.description else []
            column_types = self._infer_types(columns, rows)
            return QueryResult(
                columns=columns,
                rows=[list(r) for r in rows],
                column_types=column_types,
            )
        finally:
            conn.close()

    def _infer_types(self, columns: list[str], rows: list[list]) -> dict[str, str]:
        result: dict[str, str] = {}
        if not rows:
            return result
        for i, name in enumerate(columns):
            samples = [row[i] for row in rows if row[i] is not None]
            if not samples:
                continue
            if all(isinstance(v, Number) and not isinstance(v, bool) for v in samples):
                result[name] = "number"
            elif all(isinstance(v, str) for v in samples) and any(_DATE_RE.match(v) for v in samples):
                result[name] = "date"
            else:
                result[name] = "text"
        return result

    async def close(self) -> None:
        pass  # sqlite 每次执行用完即关，无常驻连接
