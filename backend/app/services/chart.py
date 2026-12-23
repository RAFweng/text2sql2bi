"""图表推荐：LLM 判断图表类型，失败回退启发式规则，最终拼 ECharts 配置。"""
import json
import logging
import re
from numbers import Number
from typing import Any

from app.core.config import settings
from app.core.prompts import chart_recommendation_prompt
from app.services.llm import invoke_text

logger = logging.getLogger(__name__)

# 支持的图表类型
CHART_TYPES = {"kpi", "bar", "line", "pie", "scatter", "stacked_bar", "table"}

_DATE_RE = re.compile(
    r"^\d{4}[-/]\d{1,2}([-/]\d{1,2})?([ T]\d{1,2}(:\d{2})?(:\d{2})?)?$"
)


# ──────────────────────────────────────────────────────────────
# 兜底：原有的启发式规则（LLM 失败时降级到这里）
# ──────────────────────────────────────────────────────────────
def chart_spec(
        question: str,
        columns: list[str],
        rows: list[list[Any]],
):
    title = question.rstrip("？?")

    if not rows:
        return {
            "type": "table",
            "title": title,
            "option": {},
        }

    numeric_indexs = [
        i for i, value in enumerate(rows[0]) if isinstance(value, Number)
    ]

    if len(rows) == 1 and len(numeric_indexs) == 1:
        return {
            "type": "kpi",
            "title": title,
            "option": {
                "value": rows[0][numeric_indexs[0]],
            },
        }

    if len(columns) >= 2 and numeric_indexs:
        value_index = numeric_indexs[-1]
        dimension_index = 0 if value_index != 0 else 1

        labels = [str(row[dimension_index]) for row in rows]

        values = [row[value_index] for row in rows]

        dimension_name = columns[dimension_index].lower()

        if len(rows) <= 8 and any(
                key in dimension_name
                for key in ("region", "status", "category", "channel")
        ):
            return {
                "type": "pie",
                "title": title,
                "option": {
                    "tooltip": {"trigger": "item"},
                    "legend": {"bottom": 0},
                    "series": [
                        {
                            "type": "pie",
                            "radius": ["40%", "70%"],
                            "data": [
                                {"name": label, "value": value} for label, value in zip(labels, values, strict=True, )
                            ]
                        }
                    ]
                },
            }

        chart_type = (
            "line"
            if any(
                key in dimension_name
                for key in ("date", "month", "year", "week")
            )
            else "bar"
        )

        return {
            "type": chart_type,
            "title": title,
            "option": {
                "tooltip": {"trigger": "axis"},
                "grid": {
                    "left": "3%",
                    "right": "4%",
                    "top": "10%",
                    "bottom": "3%",
                    "containLabel": True,
                },
                "xAxis": {
                    "type": "category",
                    "data": labels,
                    "axisLabel": {"rotate": 20},
                },
                "yAxis": {
                    "type": "value",
                    "splitLine": {"lineStyle": {"color": "#edf0f4"}},
                },
                "series": [
                    {
                        "name": columns[value_index],
                        "type": chart_type,
                        "smooth": True,
                        "data": values,
                    }
                ]
            },
        }
    return {
        "type": "table",
        "title": title,
        "option": {},
    }


# ──────────────────────────────────────────────────────────────
# 字段类型推断
# ──────────────────────────────────────────────────────────────
def infer_column_types(
        columns: list[str],
        rows: list[list[Any]],
        known_types: dict[str, str] | None = None,
) -> dict[str, str]:
    known_types = known_types or {}
    types: dict[str, str] = {}
    for idx, col in enumerate(columns):
        kind = known_types.get(col)
        if kind in ("number", "date", "text"):
            types[col] = kind
        else:
            types[col] = _infer_one(col, idx, rows)
    return types


def _infer_one(col: str, idx: int, rows: list[list[Any]]) -> str:
    samples = [row[idx] for row in rows if idx < len(row)]
    non_none = [v for v in samples if v is not None]
    if not non_none:
        return "text"

    if all(isinstance(v, Number) and not isinstance(v, bool) for v in non_none):
        return "number"

    name = col.lower()
    if any(k in name for k in ("date", "month", "year", "week", "day", "time")):
        return "date"

    texts = [v for v in non_none if isinstance(v, str)]
    if texts and all(_DATE_RE.match(t) for t in texts[:5]):
        return "date"

    return "text"


# ──────────────────────────────────────────────────────────────
# LLM 图表推荐
# ──────────────────────────────────────────────────────────────
async def recommend_chart(
        question: str,
        columns: list[str],
        rows: list[list[Any]],
        column_types: dict[str, str],
) -> dict:
    sample_rows = settings.CHART_SAMPLE_ROWS
    type_desc = ", ".join(f"{c}({column_types.get(c, 'text')})" for c in columns)

    sample = rows[:sample_rows]
    sample_lines = []
    for r in sample:
        parts = [
            f"{c}={r[i] if i < len(r) else ''}"
            for i, c in enumerate(columns)
        ]
        sample_lines.append("  " + ", ".join(parts))
    sample_text = "\n".join(sample_lines) if sample_lines else "（无样例）"

    prompt = chart_recommendation_prompt(question, type_desc, sample_text, len(sample))

    content = await invoke_text(prompt)
    data = json.loads(_extract_json(content))
    return data


def _extract_json(text: str) -> str:
    text = text.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start:end + 1]
    return text


# ──────────────────────────────────────────────────────────────
# 校验 + 清洗模型返回的 spec
# ──────────────────────────────────────────────────────────────
def validate_chart_spec(
        spec: Any,
        columns: list[str],
        column_types: dict[str, str],
) -> dict:
    if not isinstance(spec, dict):
        raise ValueError("chart spec 必须是 JSON 对象")

    chart_type = spec.get("chart_type")
    if chart_type not in CHART_TYPES:
        raise ValueError(f"不支持的图表类型：{chart_type}")

    title = str(spec.get("title") or "").strip()

    x_field = spec.get("x_field")
    if x_field not in columns:
        x_field = None

    series_field = spec.get("series_field")
    if series_field not in columns:
        series_field = None

    y_fields = spec.get("y_fields")
    if not isinstance(y_fields, list):
        y_fields = []
    y_fields = [
        c for c in y_fields
        if c in columns and column_types.get(c) == "number"
    ]

    order = spec.get("order") if spec.get("order") in ("asc", "desc") else None

    top_n = None
    if spec.get("top_n") is not None:
        try:
            top_n = int(spec["top_n"])
        except (TypeError, ValueError):
            top_n = None

    return {
        "chart_type": chart_type,
        "title": title,
        "x_field": x_field,
        "y_fields": y_fields,
        "series_field": series_field,
        "order": order,
        "top_n": top_n,
    }


# ──────────────────────────────────────────────────────────────
# ECharts option 构建
# ──────────────────────────────────────────────────────────────
def build_echarts(
        spec: dict,
        columns: list[str],
        rows: list[list[Any]],
        column_types: dict[str, str],
) -> dict:
    chart_type = spec.get("chart_type", "table")
    title = spec.get("title") or ""

    if chart_type == "table" or not rows or not columns:
        return {"type": "table", "title": title, "option": {}}

    numeric_cols = [c for c in columns if column_types.get(c) == "number"]
    if not numeric_cols:
        return {"type": "table", "title": title, "option": {}}

    # KPI：单数值
    if chart_type == "kpi":
        y_field = next(
            (c for c in spec.get("y_fields", []) if c in numeric_cols),
            numeric_cols[0],
        )
        value_index = columns.index(y_field)
        return {"type": "kpi", "title": title, "option": {"value": rows[0][value_index]}}

    # 维度字段
    x_field = spec.get("x_field") if spec.get("x_field") in columns else None
    if x_field is None:
        x_field = _pick_dimension(columns, column_types, numeric_cols)

    # 度量字段（排除维度）
    y_fields = [c for c in spec.get("y_fields", []) if c in numeric_cols and c != x_field]
    if not y_fields:
        y_fields = [c for c in numeric_cols if c != x_field][:1]

    series_field = (
        spec.get("series_field")
        if spec.get("series_field") in columns and spec.get("series_field") != x_field
        else None
    )

    # 散点图：需要两个数值变量
    if chart_type == "scatter":
        if len(numeric_cols) >= 2:
            xi = columns.index(numeric_cols[0])
            yi = columns.index(numeric_cols[1])
            data = [[_to_float(r[xi]), _to_float(r[yi])] for r in rows]
            return {
                "type": "scatter",
                "title": title,
                "option": _scatter_option(numeric_cols[0], numeric_cols[1], data),
            }
        chart_type = "bar"

    # 堆叠柱状图：需要分组维度
    if chart_type == "stacked_bar" and series_field:
        x_values, series = _stacked_series(rows, columns, x_field, y_fields[0], series_field)
        return {
            "type": "stacked_bar",
            "title": title,
            "option": _cartesian_option(x_values, series),
        }

    order = spec.get("order")
    top_n = spec.get("top_n")
    data = _apply_order_topn(rows, columns.index(y_fields[0]), order, top_n)

    # 饼图
    if chart_type == "pie":
        labels = [str(r[columns.index(x_field)]) for r in data]
        values = [r[columns.index(y_fields[0])] for r in data]
        return {
            "type": "pie",
            "title": title,
            "option": _pie_option(labels, values),
        }

    # 柱状图 / 折线图（可能多指标，并列多系列）
    series = _build_cartesian_series(data, columns, x_field, y_fields, chart_type)
    x_values = [r[columns.index(x_field)] for r in data]
    return {
        "type": chart_type,
        "title": title,
        "option": _cartesian_option(x_values, series),
    }


def _pick_dimension(columns, column_types, numeric_cols):
    for c in columns:
        if column_types.get(c) != "number":
            return c
    return numeric_cols[0]


def _to_float(v):
    if v is None:
        return 0
    if isinstance(v, Number):
        return float(v)
    return v


def _apply_order_topn(rows, value_index, order, top_n):
    data = rows
    if order in ("asc", "desc"):
        def key(r):
            v = r[value_index]
            if v is None:
                return float("-inf")
            try:
                return float(v)
            except (TypeError, ValueError):
                return float("-inf")

        data = sorted(rows, key=key, reverse=(order == "desc"))
    if isinstance(top_n, int) and top_n > 0:
        data = data[:top_n]
    return data


def _build_cartesian_series(data, columns, x_field, y_fields, chart_type):
    series = []
    for yf in y_fields:
        yi = columns.index(yf)
        series.append({
            "name": yf,
            "type": chart_type,
            "smooth": chart_type == "line",
            "data": [r[yi] for r in data],
        })
    return series


def _stacked_series(rows, columns, x_field, y_field, series_field):
    xi = columns.index(x_field)
    yi = columns.index(y_field)
    si = columns.index(series_field)

    x_values = []
    series_names = []
    for r in rows:
        xv = r[xi]
        if xv not in x_values:
            x_values.append(xv)
        sv = r[si]
        if sv not in series_names:
            series_names.append(sv)

    data_map: dict[Any, dict[Any, Any]] = {}
    for r in rows:
        sv = r[si]
        xv = r[xi]
        data_map.setdefault(sv, {})[xv] = r[yi]

    series = [
        {
            "name": str(sn),
            "type": "bar",
            "stack": "total",
            "data": [data_map.get(sn, {}).get(xv, 0) for xv in x_values],
        }
        for sn in series_names
    ]
    return x_values, series


def _cartesian_option(x_values, series):
    return {
        "tooltip": {"trigger": "axis"},
        "grid": {
            "left": "3%",
            "right": "4%",
            "top": "10%",
            "bottom": "3%",
            "containLabel": True,
        },
        "xAxis": {
            "type": "category",
            "data": x_values,
            "axisLabel": {"rotate": 20},
        },
        "yAxis": {
            "type": "value",
            "splitLine": {"lineStyle": {"color": "#edf0f4"}},
        },
        "series": series,
    }


def _pie_option(labels, values):
    return {
        "tooltip": {"trigger": "item"},
        "legend": {"bottom": 0},
        "series": [
            {
                "type": "pie",
                "radius": ["40%", "70%"],
                "data": [
                    {"name": str(label), "value": value}
                    for label, value in zip(labels, values)
                ],
            }
        ],
    }


def _scatter_option(x_name, y_name, data):
    return {
        "tooltip": {"trigger": "item"},
        "grid": {
            "left": "3%",
            "right": "4%",
            "top": "10%",
            "bottom": "3%",
            "containLabel": True,
        },
        "xAxis": {
            "type": "value",
            "name": x_name,
            "splitLine": {"lineStyle": {"color": "#edf0f4"}},
        },
        "yAxis": {
            "type": "value",
            "name": y_name,
            "splitLine": {"lineStyle": {"color": "#edf0f4"}},
        },
        "series": [{"type": "scatter", "data": data}],
    }


# ──────────────────────────────────────────────────────────────
# 入口：LLM 推荐 → 校验 → 拼 ECharts；失败回退启发式规则
# ──────────────────────────────────────────────────────────────
async def generate_chart(
        question: str,
        columns: list[str],
        rows: list[list[Any]],
        known_types: dict[str, str] | None = None,
) -> dict:
    if not rows or not columns:
        return chart_spec(question, columns, rows)

    column_types = infer_column_types(columns, rows, known_types)
    try:
        spec = await recommend_chart(question, columns, rows, column_types)
        spec = validate_chart_spec(spec, columns, column_types)
        spec["title"] = spec.get("title") or question.rstrip("？?")
        return build_echarts(spec, columns, rows, column_types)
    except Exception as e:
        logger.warning("图表推荐失败，回退启发式规则：%s", e)
        return chart_spec(question, columns, rows)
