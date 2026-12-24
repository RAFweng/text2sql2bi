import asyncio
import selectors
import uuid

"""Schema 向量检索：表结构写入 Qdrant，按问题召回相关表。"""
from qdrant_client import models

from app.core.clients import get_qdrant, embed_texts
from app.core.config import settings
from app.datasources import get_datasource
from app.datasources.base import format_table_ddl_safe


def _collection_name() -> str:
    """schema 向量集合按数据源隔离，切库不串味。"""
    return f"{settings.QDRANT_COLLECTION}_{get_datasource().id}"


async def _schema_documents() -> list[dict]:
    tables = await get_datasource().get_table_schemas()
    return [
        {"table_name": t.name, "content": format_table_ddl_safe(t)}
        for t in tables
    ]


async def ensure_collection():
    qdrant_client = get_qdrant()

    COLLECTION_NAME = _collection_name()
    exists = await qdrant_client.collection_exists(collection_name=COLLECTION_NAME)
    if not exists:
        await qdrant_client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=models.VectorParams(
                size=settings.EMBEDDING_DIM,
                distance=models.Distance.COSINE
            )
        )


async def _existing_table_points() -> dict[str, dict]:
    """Qdrant 现有表点：table_name -> {id, content}。"""
    qdrant_client = get_qdrant()
    result: dict[str, dict] = {}
    offset = None
    while True:
        records, offset = await qdrant_client.scroll(
            collection_name=_collection_name(),
            limit=100,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        for rec in records:
            payload = rec.payload or {}
            table_name = payload.get("table_name")
            if table_name:
                result[table_name] = {"id": rec.id, "content": payload.get("content")}
        if offset is None:
            break
    return result


async def sync_schema() -> int:
    """把 Qdrant 中的表结构对齐到数据库现状：删已删除的、增改新增/变动的。"""
    await ensure_collection()
    qdrant_client = get_qdrant()

    db_tables = {doc["table_name"]: doc for doc in await _schema_documents()}
    existing = await _existing_table_points()

    # 1) 删除数据库中已不存在的表
    stale_ids = [v["id"] for name, v in existing.items() if name not in db_tables]
    if stale_ids:
        await qdrant_client.delete(
            collection_name=_collection_name(),
            points_selector=models.PointIdsList(points=stale_ids),
        )

    # 2) 新增的、内容有变动的表重新向量化并 upsert
    to_upsert = [
        doc for name, doc in db_tables.items()
        if name not in existing or existing[name]["content"] != doc["content"]
    ]
    if to_upsert:
        vectors = await embed_texts([doc["content"] for doc in to_upsert])
        points = [
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"text2sql2bi:{doc['table_name']}")),
                vector=vector,
                payload=doc,
            )
            for doc, vector in zip(to_upsert, vectors, strict=True)
        ]
        await qdrant_client.upsert(
            collection_name=_collection_name(),
            points=points,
            wait=True,
        )

    return len(db_tables)


async def search_schema_for(datasource_id: str, query_text: str, top_k: int = 10):
    """在指定数据源的 collection 里检索相关表（供生产与评估复用）。"""
    query_vector = (await embed_texts([query_text]))[0]

    result = await get_qdrant().query_points(
        collection_name=f"{settings.QDRANT_COLLECTION}_{datasource_id}",
        query=query_vector,
        limit=top_k,
        with_payload=True,
        with_vectors=False
    )

    results = []
    for item in result.points:
        d = dict(item.payload)
        d["score"] = item.score
        results.append(d)
    return results


async def search_schema(query_text: str, top_k: int = 10):
    """检索当前 active 数据源的相关表。"""
    await ensure_collection()
    return await search_schema_for(get_datasource().id, query_text, top_k)


if __name__ == '__main__':
    # result = asyncio.run(_schema_documents(),
    #                      loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
    # result = asyncio.run(sync_schema(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
    result = asyncio.run(search_schema("orders表结构是什么", top_k=2),
                         loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
    # print(result)

    content_list = []
    for doc in result:
        content_list.append(doc['content'])

    context = "\n\n".join(content_list)
    print(context)
