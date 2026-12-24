"""LLM 调用封装：LangChain 单例 + 文本调用。"""
from typing import Any

from langchain.chat_models import init_chat_model

from app.core.config import settings

# 获取大模型对象
_llm = None


def get_llm():
    global _llm

    if _llm is not None:
        return _llm

    _llm = init_chat_model(
        model=settings.LLM_MODEL,
        model_provider=settings.LLM_MODEL_PROVIDER,
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_BASE_URL,
        temperature=0,
        # 单次请求超时（秒），避免请求挂起长期占用并发槽位
        timeout=settings.LLM_TIMEOUT_SECONDS,
        # 关闭 SDK 内部静默重试，重试统一交给调用方（评估 call_with_retry / 生产 LangGraph 回边）
        max_retries=settings.LLM_MAX_RETRIES,
    )

    return _llm


async def invoke_text(prompt: str) -> str:
    response = await get_llm().ainvoke(prompt)
    if isinstance(response.content, str):
        return response.content.strip()
    return "".join(
        str(part)
        for part in response.content
    ).strip()


if __name__ == '__main__':
    import asyncio
    import selectors

    result = asyncio.run(invoke_text("你好，你是谁"),
                         loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
    print(result)
