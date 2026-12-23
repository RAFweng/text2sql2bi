"""Text2SQL 核心链路：LangGraph 状态机（检索→生成→校验→执行→可视化），带错误重试回边。"""
import asyncio
import json
import selectors
from typing import Any, TypedDict

from langgraph.constants import START, END
from langgraph.graph import StateGraph

from app.core.config import settings
from app.core.prompts import sql_generation_prompt
from app.datasources import get_datasource
from app.services.chart import generate_chart
from app.services.llm import invoke_text
from app.services.schema_catalog import search_schema
from app.services.sql_guard import secure_sql


class BIState(TypedDict, total=False):
    question: str
    schema_context: str
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    error: str | None
    attempt: int
    history: list[dict]
    chart: dict[str, Any]
    chart_type: str
    column_types: dict[str, str]


async def retrieve_schema(state: BIState) -> dict:
    """节点1：向量检索相关表结构，拼成 schema 上下文。"""
    try:
        documents = await search_schema(state['question'])
    except Exception as e:
        return {"error": f"search schema failed: {e}"}

    content_list = []
    for doc in documents:
        content_list.append(doc['content'])

    context = "\n\n".join(content_list)

    if not context:
        return {"error": "尚未同步数据源 Schema，请先同步数据源"}

    return {"schema_context": context, "error": None}


async def generate_sql(state: BIState) -> dict:
    """节点2：调用 LLM 生成只读 SQL（JSON 输出，失败可重试）。"""
    attempt = state.get('attempt', 0) + 1

    error_msg = state.get('error', None)

    history_msgs = state.get('history', [])[-6:]
    history_list = []
    for item in history_msgs:
        history_str = f"{item['role']}: {item['content']}"
        history_list.append(history_str)

    history = "\n".join(history_list)

    prompt = sql_generation_prompt(
        state.get('schema_context', ''),
        history,
        state['question'],
        error_msg,
        get_datasource().dialect,
    )

    try:
        content = await invoke_text(prompt)
    except Exception as e:
        return {"error": f"调用模型失败：{e.__class__.__name__}", "attempt": attempt}

    try:
        data = json.loads(content.strip())
    except json.JSONDecodeError:
        return {"error": "SQL 生成失败：模型没有返回合法JSON", "attempt": attempt}

    if not isinstance(data, dict):
        return {"error": "SQL 生成失败：模型返回结果必须是JSON对象", "attempt": attempt}

    # 模型明确说答不了：直接把 error 和 attempt 交回状态，走正常结束
    if data.get("error"):
        return {
            "error": f"当前数据源无法回答该问题：{str(data['error']).strip()}",
            "attempt": attempt,
        }

    try:
        sql = extract_sql(data)
    except Exception as e:
        return {"error": f"SQL 生成失败：{e}", "attempt": attempt, }

    if not sql:
        return {
            "error": "模型没有返回SQL",
            "attempt": attempt,
        }
    return {
        "sql": sql,
        "error": None,
        "attempt": attempt,
    }


def extract_sql(payload: dict) -> str:
    if not isinstance(payload, dict):
        raise ValueError(
            "模型返回结果必须是JSON对象"
        )

    sql = payload.get("sql").strip()
    if not isinstance(sql, str) or not sql:
        raise ValueError(
            "模型返回结果缺少有效的 SQL 语句"
        )

    return sql


async def validate_sql(state: BIState) -> dict:
    """节点3：sqlglot 校验 SQL 只读性，强制外层 LIMIT。"""
    try:
        sql = state['sql']
        safe_sql = secure_sql(sql, settings.SQL_MAX_ROWS, get_datasource().dialect)
        return {
            "sql": safe_sql,
            "error": None,
        }
    except Exception as e:
        return {
            "error": f"SQL 校验失败：{e}"
        }


async def execute_sql(state: BIState) -> dict:
    """节点4：只读执行 SQL，返回列/行/列类型。"""
    try:
        result = await get_datasource().execute(state['sql'])
        return {
            "columns": result.columns,
            "rows": result.rows,
            "row_count": len(result.rows),
            "column_types": result.column_types,
            "error": None,
        }
    except Exception as e:
        return {
            "columns": [],
            "rows": [],
            "row_count": 0,
            "column_types": {},
            "error": f"执行sql失败，原因是{e}",
        }


async def visualize(state: BIState):
    """节点5：推荐图表类型并拼 ECharts 配置。"""
    columns = state.get('columns')
    rows = state.get('rows')

    chart = await generate_chart(state['question'], columns, rows, state.get('column_types'))
    chart_type = chart["type"]

    return {
        "chart": chart,
        "chart_type": chart_type,
    }


def _can_retry(state: BIState) -> bool:
    return state.get("attempt", 0) < settings.SQL_MAX_RETRY


def route_after_schema(state: BIState) -> str:
    if state.get("error"):
        return "end"
    return "generate_sql"


def route_after_generate(state: BIState) -> str:
    if state.get('error'):
        return "generate_sql" if _can_retry(state) else "end"
    return "validate_sql"


def route_after_validate(state: BIState) -> str:
    if state.get('error'):
        return "generate_sql" if _can_retry(state) else "end"
    return "execute_sql"


def route_after_execute(state: BIState) -> str:
    if state.get('error'):
        return "generate_sql" if _can_retry(state) else "end"
    return "visualize"


def build_graph():
    """构建 LangGraph 状态机：检索→生成→校验→执行→可视化，带重试回边。"""
    builder = StateGraph(BIState)
    builder.add_node(retrieve_schema)
    builder.add_node(generate_sql)
    builder.add_node(validate_sql)
    builder.add_node(execute_sql)
    builder.add_node(visualize)

    builder.add_edge(START, "retrieve_schema")

    builder.add_conditional_edges(
        "retrieve_schema",
        route_after_schema,
        {
            "generate_sql": "generate_sql",
            "end": END,
        }
    )

    builder.add_conditional_edges(
        "generate_sql",
        route_after_generate,
        {
            "generate_sql": "generate_sql",
            "validate_sql": "validate_sql",
            "end": END,
        }
    )
    builder.add_conditional_edges(
        "validate_sql",
        route_after_validate,
        {
            "generate_sql": "generate_sql",
            "execute_sql": "execute_sql",
            "end": END,
        }
    )

    builder.add_conditional_edges(
        "execute_sql",
        route_after_execute,
        {
            "generate_sql": "generate_sql",
            "visualize": "visualize",
            "end": END,
        }
    )

    builder.add_edge("visualize", END)

    graph = builder.compile()

    return graph


compiled_graph = build_graph()

if __name__ == '__main__':

    graph_drawable = compiled_graph.get_graph()

    try:
        from app.core.config import PROJECT_ROOT

        graph_path = PROJECT_ROOT / "graph.png"
        with open(graph_path, "wb") as f:
            f.write(graph_drawable.draw_mermaid_png())
    except Exception as e:
        print(f"PNG 渲染失败：{e}")

    result = asyncio.run(
        compiled_graph.ainvoke({
            "question": "统计每个地区的已支付订单销售额",
            # "question": "统计每个用户在投广告上的消耗金额",
            "error": None,
        }),
        loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
    )
    print(result.get("sql", ""))
    print(result.get("rows", []))
    print(result.get("error"))
    print(result.get("attempt", 0))
