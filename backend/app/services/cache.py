"""查询结果缓存（Redis）：key = datasource_id + 规范化 question + 历史哈希。

历史也纳入 key，避免多轮对话下「相同问题、不同上下文」错误命中同一缓存。
"""
import hashlib
import json
import unicodedata

from app.core.clients import get_redis
from app.core.config import settings


def _normalize_question(question: str) -> str:
    """规范化问题文本，提高命中率：小写、去空白、去标点（含中文标点）。"""
    chars = []
    for ch in question.lower():
        if ch.isspace():
            continue
        if unicodedata.category(ch).startswith("P"):  # 标点
            continue
        chars.append(ch)
    return "".join(chars)


def _history_hash(history: list[dict]) -> str:
    """把对话历史序列化成稳定字符串再哈希；空历史返回固定值。"""
    if not history:
        return "none"
    h_str = "|".join(f"{h.get('role')}:{h.get('content')}" for h in history)
    return hashlib.sha256(h_str.encode()).hexdigest()


def _key(datasource_id: str, question: str, history: list[dict]) -> str:
    q_hash = hashlib.sha256(_normalize_question(question).encode()).hexdigest()
    return f"text2sql:query:{datasource_id}:{q_hash}:{_history_hash(history)}"


async def set_cached(datasource_id: str, question: str, history: list[dict], payload: dict):
    redis_client = get_redis()
    key = _key(datasource_id, question, history)
    await redis_client.set(key, json.dumps(payload, ensure_ascii=False), ex=settings.CACHE_TTL_SECONDS)


async def get_cached(datasource_id: str, question: str, history: list[dict]):
    redis_client = get_redis()
    key = _key(datasource_id, question, history)
    cached = await redis_client.get(key)
    if cached:
        return json.loads(cached)
    return None


async def key_exists(datasource_id: str, question: str, history: list[dict]) -> bool:
    redis_client = get_redis()
    key = _key(datasource_id, question, history)
    return await redis_client.exists(key) == 1
