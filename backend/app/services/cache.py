# 提供redis 新增、查询服务的

import asyncio
import hashlib
import json

from app.core.clients import get_redis
from app.core.config import settings


def _key(question):
    new_question = "".join(question.split())
    return "text2sql:query" + hashlib.sha256(new_question.encode()).hexdigest()


async def set_cached(question: str, payload: dict):
    redis_client = await get_redis()
    ttl_seconds = settings.CACHE_TTL_SECONDS
    key = _key(question)
    await redis_client.set(key, json.dumps(payload, ensure_ascii=False), ex=ttl_seconds)


async def get_cached(question: str):
    redis_client = await get_redis()
    key = _key(question)
    cached = await redis_client.get(key)
    if cached:
        return json.loads(cached)
    return None


async def key_exists(question: str):
    redis_client = await get_redis()
    key = _key(question)
    exists = await redis_client.exists(key)
    return True if exists == 1 else False


if __name__ == '__main__':
    # asyncio.run(set_cached("2026年 全年的   营业额 是多少", {"2026": 100000000}))
    print(asyncio.run(get_cached("2026年 全年的营业额 是多少")))
