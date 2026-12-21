import time

from app.repositories.query_history import save_query_history
from app.schemas.schema import QueryRequest, QueryResponse
from app.services.cache import get_cached, set_cached, key_exists
from app.services.text2sql import compiled_graph


async def run_query(body: QueryRequest) -> QueryResponse:
    started = time.perf_counter()
    question = body.question

    # 是否使用缓存
    use_cache = not body.force_refresh and not body.history

    if use_cache and await key_exists(question):
        print("本次使用缓存")
        result = await get_cached(question)
        return QueryResponse(**result)

    result_state = await compiled_graph.ainvoke(
        {
            "question": question,
            "history": [
                item.model_dump()
                for item in body.history
            ],
            "attempt": 0
        }

    )

    error = result_state.get("error")
    rows = result_state.get("rows", [])

    if error:
        answer = error
        success = False
    elif not rows:
        answer = "查询成功，但没有符合条件的数据。"
        success = True
    else:
        answer = f"查询成功，共返回 {len(rows)} 条结果。"
        success = True

    duration_ms = round(
        (time.perf_counter() - started) * 1000
    )

    chart = result_state.get("chart")
    # chart 是完整的图表配置（dict），入库只需要图表类型字符串
    chart_type = result_state.get("chart_type")

    query_response = QueryResponse(
        question=body.question,
        answer=answer,
        sql=result_state.get("sql", ""),
        success=success,
        columns=result_state.get("columns", []),
        rows=result_state.get("rows", []),
        row_count=result_state.get("row_count", 0),
        duration_ms=duration_ms,
        error=error,
        chart=chart,
    )

    if success:
        await save_query_history(
            question=question,
            sql=result_state["sql"],
            duration_ms=duration_ms,
            chart_type=chart_type,
        )

    if success and use_cache:
        await set_cached(question, query_response.model_dump())

    return query_response
