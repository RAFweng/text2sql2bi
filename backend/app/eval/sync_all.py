"""一次性把 datasources.yaml 里所有 SQLite 数据源的表结构同步到 Qdrant。

每个数据源一个独立 collection（schema_catalog_{id}），互不干扰。
用法：在 backend/ 下 `python -m app.eval.sync_all`
"""
import asyncio
import selectors
import uuid

import yaml
from qdrant_client import models

from app.core.clients import get_qdrant, embed_texts
from app.core.config import settings
from app.datasources.base import format_table_ddl_safe
from app.datasources.config import CONFIG_FILE, _to_config
from app.datasources.sqlite import SQLiteDataSource


def _load_sqlite_configs():
    data = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
    configs = [_to_config(raw) for raw in data.get("datasources", [])]
    return [cfg for cfg in configs if cfg.engine == "sqlite"]


async def sync_one(cfg) -> tuple[str, int]:
    ds = SQLiteDataSource(cfg.id, cfg.path)
    collection = f"{settings.QDRANT_COLLECTION}_{cfg.id}"
    qdrant = get_qdrant()

    if not await qdrant.collection_exists(collection_name=collection):
        await qdrant.create_collection(
            collection_name=collection,
            vectors_config=models.VectorParams(
                size=settings.EMBEDDING_DIM,
                distance=models.Distance.COSINE,
            ),
        )

    tables = await ds.get_table_schemas()
    docs = [{"table_name": t.name, "content": format_table_ddl_safe(t)} for t in tables]

    if docs:
        vectors = await embed_texts([d["content"] for d in docs])
        points = [
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"text2sql2bi:{d['table_name']}")),
                vector=vector,
                payload=d,
            )
            for d, vector in zip(docs, vectors, strict=True)
        ]
        await qdrant.upsert(collection_name=collection, points=points, wait=True)

    await ds.close()
    return cfg.id, len(docs)


async def main() -> None:
    configs = _load_sqlite_configs()
    print(f"共 {len(configs)} 个 SQLite 数据源\n")

    total = 0
    for cfg in configs:
        try:
            ds_id, n = await sync_one(cfg)
            total += n
            print(f"  OK {ds_id}: {n} 张表")
        except Exception as e:
            print(f"  X {cfg.id}: {type(e).__name__}: {e}")

    print(f"\n完成：共 {total} 张表")


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
