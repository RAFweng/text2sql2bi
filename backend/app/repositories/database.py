"""应用数据（meta）存储层的连接池。

这里的 meta 库存的是「我们这个项目自身的数据」（历史 / 看板），
和 app/datasources 下的「业务数据源」（要分析的外部库）是两回事。
"""
import asyncio
import selectors

from psycopg_pool import AsyncConnectionPool

from app.core.config import settings


# 全局 meta 连接池实例；初始 None 代表还没初始化
_meta_pool: AsyncConnectionPool | None = None
_meta_lock: asyncio.Lock | None = None


async def create_meta_pool() -> AsyncConnectionPool:
    """创建 meta 库的 PostgreSQL 异步连接池（存历史/看板等应用数据）。"""
    global _meta_pool, _meta_lock

    if _meta_pool is not None:
        return _meta_pool

    if _meta_lock is None:
        _meta_lock = asyncio.Lock()

    async with _meta_lock:
        if _meta_pool is None:  # double-check
            pool = AsyncConnectionPool(
                conninfo=settings.POSTGRES_DSN,
                min_size=1,
                max_size=10,
                open=False,
                timeout=10,
            )
            await pool.open(wait=True)
            _meta_pool = pool
    return _meta_pool


async def close_pools() -> None:
    global _meta_pool, _meta_lock
    if _meta_pool:
        await _meta_pool.close()
        _meta_pool = None
        _meta_lock = None


async def ping_database() -> bool:
    """使用 SELECT 1 校验 meta 池连接是否正常。"""
    try:
        meta_pool = await create_meta_pool()
        if meta_pool is None or meta_pool.closed:
            return False
        async with meta_pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT 1;")
                result = await cur.fetchone()
                return result is not None and result[0] == 1
    except Exception:
        return False


if __name__ == '__main__':
    result = asyncio.run(
        ping_database(),
        loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()),
    )
    print(result)
