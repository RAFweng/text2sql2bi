import asyncio
import selectors
import uuid

from collections import defaultdict
from qdrant_client import models

from app.core.clients import get_qdrant, embed_texts
from app.core.config import settings
from app.core.database import create_meta_pool


async def _schema_documents() -> list[dict]:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute("""
                              SELECT c.table_name,
                                     c.column_name,
                                     c.data_type,
                                     c.is_nullable,
                                     tc.constraint_type,
                                     kcu2.table_name  AS foreign_table,
                                     kcu2.column_name AS foreign_column
                              FROM information_schema.columns c
                                       LEFT JOIN information_schema.key_column_usage kcu
                                                 ON c.table_schema = kcu.table_schema
                                                     AND c.table_name = kcu.table_name
                                                     AND c.column_name = kcu.column_name
                                       LEFT JOIN information_schema.table_constraints tc
                                                 ON kcu.constraint_name = tc.constraint_name
                                                     AND kcu.table_schema = tc.table_schema
                                       LEFT JOIN information_schema.referential_constraints rc
                                                 ON tc.constraint_name = rc.constraint_name
                                                     AND tc.constraint_schema = rc.constraint_schema
                                       LEFT JOIN information_schema.key_column_usage kcu2
                                                 ON rc.unique_constraint_name = kcu2.constraint_name
                                                     AND rc.unique_constraint_schema = kcu2.constraint_schema
                              WHERE c.table_schema = 'public'
                                AND c.table_name NOT LIKE 'bi_%'
                              ORDER BY c.table_name, c.ordinal_position
                              """)
            rows = await cur.fetchall()
            grouped = defaultdict(list)
            for item in rows:
                grouped[item[0]].append(item)

            documents = []
            for table_name, columns in grouped.items():
                lines = [f"TABLE {table_name}"]
                for (_,
                     column,
                     data_type,
                     nullable,
                     constraint,
                     foreign_table,
                     foreign_column) in columns:
                    flags = []
                    if constraint == "PRIMARY KEY":
                        flags.append("PRIMARY KEY")

                    if constraint == "FOREIGN KEY" and foreign_table:
                        flags.append(f"REFERENCES {foreign_table}({foreign_column})")

                    if nullable == "NO":
                        flags.append("NOT NULL")

                    suffix = " " + " ".join(flags) if flags else ""
                    lines.append(f"- {column} {data_type}{suffix}")
                content = "\n".join(lines)
                documents.append({
                    "table_name": table_name,
                    "content": content
                })
    return documents


async def ensure_collection():
    qdrant_client = get_qdrant()

    COLLECTION_NAME = settings.QDRANT_COLLECTION
    exists = await qdrant_client.collection_exists(collection_name=COLLECTION_NAME)
    if not exists:
        await qdrant_client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=models.VectorParams(
                size=settings.EMBEDDING_DIM,
                distance=models.Distance.COSINE
            )
        )


async def sync_schema() -> int:
    documents = await _schema_documents()
    if not documents:
        return 0

    await ensure_collection()

    text_list = [item["content"] for item in documents]
    vec_list = await embed_texts(text_list)

    points = []
    for document, vector in zip(documents, vec_list, strict=True):
        print(f"text2sql2bi:{document['table_name']}")
        points.append(
            models.PointStruct(
                id=str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        f"text2sql2bi:{document['table_name']}"
                    )
                ),
                vector=vector,
                payload=document
            )
        )

    await get_qdrant().upsert(
        collection_name=settings.QDRANT_COLLECTION,
        points=points,
        wait=True
    )

    return len(text_list)


async def search_schema(query_text: str, top_k: int = 6):
    await ensure_collection()

    query_vector = (await embed_texts([query_text]))[0]

    result = await get_qdrant().query_points(
        collection_name=settings.QDRANT_COLLECTION,
        query=query_vector,
        limit=top_k,
        with_payload=True,
        with_vectors=False
    )

    results = []
    for item in result.points:
        d = {}  # 创建一个新字典
        d.update(item.payload)  # 把 payload 里所有 key-value 拷进去
        d["score"] = item.score  # 再加上 score
        results.append(d)
    return results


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
