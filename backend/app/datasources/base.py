"""数据源统一抽象：表结构数据结构 + DDL 格式化 + 查询结果。

各引擎实现只需提供：
- get_table_schemas：取所有表的结构（列、类型、主外键、注释、示例值）
- execute：执行只读 SQL
- close：关闭长连接（连接池型引擎）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ColumnSchema:
    name: str
    data_type: str                       # 数据库原生类型（bigint / TEXT ...）
    nullable: bool = True
    primary_key: bool = False
    comment: str | None = None           # 列注释（可选）
    example: list[str] | None = None     # 示例值（可选）


@dataclass
class ForeignKey:
    column: str
    ref_table: str
    ref_column: str


@dataclass
class TableSchema:
    name: str
    columns: list[ColumnSchema]
    foreign_keys: list[ForeignKey] = field(default_factory=list)


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]                # 已 JSON 可序列化
    column_types: dict[str, str]         # 列名 -> number/date/text


def _comment_text(col: ColumnSchema, include_examples: bool = True) -> str | None:
    parts = []
    if col.comment:
        parts.append(col.comment)
    if include_examples and col.example:
        parts.append("example: " + str(col.example))
    return "; ".join(parts) if parts else None


def format_table_ddl(table: TableSchema, include_examples: bool = True) -> str:
    """把表结构渲染成 CREATE TABLE DDL 文本（用于向量化 / 喂给模型）。

    格式参考 BIRD：原生类型 + 内联主键/NOT NULL + 独立外键声明 + 可选列注释。
    """
    elems: list[tuple[str, str | None]] = []

    for col in table.columns:
        tokens = [f'"{col.name}" {col.data_type}']
        if col.primary_key:
            tokens.append("PRIMARY KEY")
        elif not col.nullable:
            tokens.append("NOT NULL")
        definition = "    " + " ".join(tokens)
        elems.append((definition, _comment_text(col, include_examples)))

    for fk in table.foreign_keys:
        definition = (
            f'    FOREIGN KEY ("{fk.column}") '
            f'REFERENCES "{fk.ref_table}"("{fk.ref_column}")'
        )
        elems.append((definition, None))

    lines = []
    for i, (definition, comment) in enumerate(elems):
        sep = "," if i < len(elems) - 1 else ""
        lines.append(f"{definition}{sep}  -- {comment}" if comment else f"{definition}{sep}")

    body = "\n".join(lines)
    return f'CREATE TABLE "{table.name}" (\n{body}\n);'


MAX_DDL_LEN = 8000   # 超过此长度去掉示例值，避免超 embedding 模型输入限制


def format_table_ddl_safe(table: TableSchema, max_len: int = MAX_DDL_LEN) -> str:
    """生成 DDL；超长时去掉示例值降级，保证可被 embedding 模型接受。"""
    content = format_table_ddl(table)
    if len(content) <= max_len:
        return content
    return format_table_ddl(table, include_examples=False)


class DataSource(Protocol):
    id: str
    engine: str
    dialect: str                          # 喂给 sqlglot：postgres / sqlite

    async def get_table_schemas(self) -> list[TableSchema]: ...

    async def execute(self, sql: str) -> QueryResult: ...

    async def close(self) -> None: ...
