"""Pydantic 请求/响应模型。"""
from typing import Any, Literal

from pydantic import BaseModel, Field


class SchemaSyncResponse(BaseModel):
    tables: int
    collection: str


# 存放用户的问题或者AI的回答
class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class QueryRequest(BaseModel):
    question: str = Field(
        min_length=2,
        max_length=2000,
    )
    history: list[HistoryItem] = Field(default_factory=list, max_length=10)
    attempt: int = Field(default=0)
    force_refresh: bool = Field(default=False)


class ChartSpec(BaseModel):
    type: Literal["kpi", "bar", "line", "pie", "scatter", "stacked_bar", "table"]
    title: str
    option: dict[str, Any] = Field(default_factory=dict)


class QueryResponse(BaseModel):
    question: str
    answer: str
    sql: str
    success: bool
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = Field(default=0)
    duration_ms: int = Field(default=0)
    error: str | None = None
    chart: ChartSpec | None = None
    from_cache: bool = False


class QueryHistoryRecord(BaseModel):
    id: int
    question: str
    sql: str
    duration_ms: int
    created_at: str
    chart_type: str


class DashboardCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    definition: dict[str, Any] = Field(default_factory=dict)


class Dashboard(BaseModel):
    id: str
    name: str
    description: str
    definition: dict[str, Any]
    created_at: str
    updated_at: str


class SuggestionsResponse(BaseModel):
    suggestions: list[str]


# ── 语义层 ──────────────────────────────────────────────
class SemanticUpsert(BaseModel):
    kind: Literal["table", "column", "rule"]
    table_name: str | None = Field(default=None, max_length=200)
    column_name: str | None = Field(default=None, max_length=200)
    name: str = Field(default="", max_length=200)   # rule 可空（无天然标题），table/column 填友好名
    content: str = Field(min_length=1, max_length=5000)
    aliases: list[str] = Field(default_factory=list)
    enabled: bool = True


class Semantic(SemanticUpsert):
    id: int
    datasource_id: str
    created_at: str
    updated_at: str


# ── 指标层 ──────────────────────────────────────────────
class MetricUpsert(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=2000)
    formula_nl: str = Field(min_length=1, max_length=2000)
    formula_sql: str | None = Field(default=None, max_length=2000)
    aggregation: str | None = Field(default=None, max_length=50)
    dimensions: list[str] = Field(default_factory=list)
    unit: str | None = Field(default=None, max_length=50)
    aliases: list[str] = Field(default_factory=list)
    enabled: bool = True


class Metric(MetricUpsert):
    id: int
    datasource_id: str
    created_at: str
    updated_at: str
