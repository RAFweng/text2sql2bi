import asyncio
import json
import selectors
from typing import Any, TypedDict

from fastapi.encoders import jsonable_encoder
from langgraph.constants import START, END
from langgraph.graph import StateGraph

from app.core.config import settings
from app.core.database import create_query_pool
from app.services.chart import chart_spec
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


async def retrieve_schema(state: BIState) -> dict:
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
    attempt = state.get('attempt', 0) + 1

    error_msg = state.get('error', None)

    history_msgs = state.get('history', [])[-6:]
    history_list = []
    for item in history_msgs:
        history_str = f"{item['role']}: {item['content']}"
        history_list.append(history_str)

    history = "\n".join(history_list)

    prompt = f"""你是资深 BI 数据分析师。根据 PostgreSQL Schema，把用户问题转换成一条只读 SELECT SQL。

        输出规则：
        1. 只输出一个 JSON 对象，不要解释、不要 Markdown 包裹：能回答时 {{"sql":"..."}}；不能回答时 {{"error":"一句话说明缺什么"}}。
        2. 只能使用Schema中存在的表和字段，问题涉及的表或字段不存在时，不要勉强生成。
        3. 收入金额使用order_items.quantity * order_items.unit_price。
        4. 除非用户明确要求，否则订单分析只统计status='paid'。
        5. 使用PostgreSQL方言。
        6. 只生成一条SELECT查询，不得生成写操作和DDL。

        Schema：
        {state.get('schema_context', '')}
        
        最近对话消息：
        {history or "无"}

        用户问题：
        {state['question']}
        
        上一次的错误：
        {error_msg}
        """

    content = await invoke_text(prompt)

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
        sql = extract_sql(content)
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


def extract_sql(text: str) -> str:
    try:
        data = json.loads(text.strip())
    except json.JSONDecodeError as exc:
        raise ValueError(
            "模型没有返回合法JSON"
        ) from exc

    if not isinstance(data, dict):
        raise ValueError(
            "模型返回结果必须是JSON对象"
        )

    sql = data.get("sql").strip()
    if not isinstance(sql, str) or not sql:
        raise ValueError(
            "模型返回结果缺少有效的 SQL 语句"
        )

    return sql


async def validate_sql(state: BIState) -> dict:
    try:
        sql = state['sql']
        safe_sql = secure_sql(sql, settings.SQL_MAX_ROWS)
        return {
            "sql": safe_sql,
            "error": None,
        }
    except Exception as e:
        return {
            "error": f"SQL 校验失败：{e}"
        }


async def execute_sql(state: BIState) -> dict:
    try:
        query_pool = await create_query_pool()
        async with query_pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SET TRANSACTION READ ONLY")
                await cur.execute(f"SET LOCAL statement_timeout = {settings.SQL_TIMEOUT_SECONDS * 1000}")
                await cur.execute(state['sql'])

                rows = await cur.fetchall()

                columns = [desc.name for desc in cur.description]

                return {
                    "columns": columns,
                    # jsonable_encoder 将 数据中的一些特殊数据类型转换为json 可以序列化 的类型，比如Decimal,DateTime,UUID
                    "rows": jsonable_encoder([list(row) for row in rows]),
                    "row_count": len(rows),
                    "error": None
                }
    except Exception as e:
        return {
            "columns": [],
            "rows": [],
            "row_count": 0,
            "error": f"执行sql失败，原因是{e}"
        }


async def visualize(state: BIState):
    columns = state.get('columns')
    rows = state.get('rows')

    chart = chart_spec(state['question'], columns, rows)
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
    return "end"


def build_graph():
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
            "end": END,
        }
    )

    builder.add_edge("execute_sql", "visualize")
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
            # "question": "统计每个地区的已支付订单销售额",
            "question": "统计每个用户在投广告上的消耗金额",
            "error": None,
        }),
        loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
    )
    print(result.get("sql", ""))
    print(result.get("rows", []))
    print(result.get("error"))
    print(result.get("attempt", 0))
