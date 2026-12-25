"""语义层 / 指标层初始化导入：把 BIRD 素材沉淀到 PG + Qdrant。

三个来源：
1. 列级语义：database_description/{table}.csv 的列描述/取值说明 → bi_semantic(kind=column)
2. 业务规则：mini_dev_sqlite.jsonl 的 evidence（按库去重）→ bi_semantic(kind=rule)
3. 指标抽取：value_description 里的 "X rate = A / B" 等式 → bi_metric

用法（backend/ 下）：
  python -m app.semantic.importer             # 追加导入 + 同步 Qdrant
  python -m app.semantic.importer --reset     # 先清空再导入 + 同步
  python -m app.semantic.importer --no-sync   # 只写 PG，不碰 Qdrant
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import re
import selectors
from pathlib import Path

from app.core.config import PROJECT_ROOT
from app.core.normalize_text import normalize_text
from app.repositories import metric as metric_repo
from app.repositories import semantic as semantic_repo
from app.repositories.database import create_meta_pool
from app.schemas.schema import MetricUpsert, SemanticUpsert
from app.services import vector_store

DATA_DIR = PROJECT_ROOT / "tmp" / "bird" / "minidev" / "minidev" / "dev_databases"
QUESTIONS_FILE = PROJECT_ROOT / "tmp" / "bird" / "baseline_inference" / "mini_dev_sqlite.jsonl"

_SKIP_VALUES = {"unuseful", "not useful", "useless", "none", "n/a"}
_RATIO_HINT = re.compile(r"rate|ratio|percentage|percent|share|proportion", re.I)


def _ds_id(db_id: str) -> str:
    return f"bird_{db_id}"


def _db_ids() -> list[str]:
    if not DATA_DIR.exists():
        return []
    return sorted(p.name for p in DATA_DIR.iterdir() if (p / f"{p.name}.sqlite").exists())


# ── 列级语义 ──────────────────────────────────────────────
def _column_content(val_desc: str) -> str:
    """列级语义正文只保留 schema DDL 没有的增量：value_description。

    column_description 已作为列注释进入 CREATE TABLE，这里不再重复携带。
    """
    if val_desc and val_desc.lower() not in _SKIP_VALUES:
        return val_desc.strip()
    return ""


async def import_column_semantics() -> dict[str, int]:
    counts: dict[str, int] = {}
    for db_id in _db_ids():
        ds_id = _ds_id(db_id)
        desc_dir = DATA_DIR / db_id / "database_description"
        if not desc_dir.exists():
            continue
        n = 0
        for csv_path in sorted(desc_dir.glob("*.csv")):
            table = csv_path.stem
            try:
                with open(csv_path, encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.DictReader(f))
            except Exception:
                continue
            for row in rows:
                orig = normalize_text(row.get("original_column_name"))
                if not orig:
                    continue
                colname = normalize_text(row.get("column_name"))
                val_desc = normalize_text(row.get("value_description"))
                content = normalize_text(_column_content(val_desc))
                if not content:
                    continue  # 无 value_description 的列，schema 已覆盖，不进语义层
                body = SemanticUpsert(
                    kind="column",
                    table_name=table,
                    column_name=orig,               # 真实列名（定位字段）
                    name=(colname or orig)[:200],   # 友好名，空则回退真实列名
                    content=content[:5000],
                    aliases=[],
                )
                await semantic_repo.create_semantic(ds_id, body)
                n += 1
        counts[ds_id] = n
    return counts


# ── 业务规则（evidence）───────────────────────────────────
async def import_evidence_rules() -> dict[str, int]:
    counts: dict[str, int] = {}
    seen: set[tuple[str, str]] = set()
    if not QUESTIONS_FILE.exists():
        return counts
    for line in QUESTIONS_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            q = json.loads(line)
        except json.JSONDecodeError:
            continue
        db_id = q.get("db_id") or ""
        evidence = normalize_text(q.get("evidence"))
        if not db_id or not evidence:
            continue
        ds_id = _ds_id(db_id)
        if (ds_id, evidence) in seen:
            continue
        seen.add((ds_id, evidence))
        body = SemanticUpsert(
            kind="rule",
            table_name=None,
            column_name=None,
            name="",   # rule 无天然标题，留空由用户在前端自定义
            content=evidence[:5000],
            aliases=[],
        )
        await semantic_repo.create_semantic(ds_id, body)
        counts[ds_id] = counts.get(ds_id, 0) + 1
    return counts


# ── 指标自动抽取 ──────────────────────────────────────────
def _extract_metrics(table: str, orig: str, val_desc: str) -> list[dict]:
    if not val_desc or val_desc.lower() in _SKIP_VALUES:
        return []
    text = re.sub(r"commonsense\s+evidence\s*[:：]?\s*", "", val_desc, flags=re.I)
    out: list[dict] = []
    for m in re.finditer(r"([^\n=]{2,80}?)\s*=\s*([^\n]{1,120})", text):
        lhs = m.group(1).strip().rstrip(":。 ")
        rhs = m.group(2).strip()
        if not lhs or not rhs or not _RATIO_HINT.search(lhs):
            continue
        out.append({
            "name": lhs,
            "description": f"{lhs}（来自 {table}.{orig}）",
            "formula_nl": rhs,
            "formula_sql": None,
            "aggregation": "ratio",
            "dimensions": [],
            "unit": None,
            "aliases": [],
            "enabled": True,
        })
    return out


async def import_extracted_metrics() -> dict[str, int]:
    counts: dict[str, int] = {}
    for db_id in _db_ids():
        ds_id = _ds_id(db_id)
        desc_dir = DATA_DIR / db_id / "database_description"
        if not desc_dir.exists():
            continue
        existing: set[str] = set()
        n = 0
        for csv_path in sorted(desc_dir.glob("*.csv")):
            table = csv_path.stem
            try:
                with open(csv_path, encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.DictReader(f))
            except Exception:
                continue
            for row in rows:
                orig = (row.get("original_column_name") or "").strip()
                val_desc = (row.get("value_description") or "").strip()
                for m in _extract_metrics(table, orig, val_desc):
                    if m["name"] in existing:
                        continue
                    existing.add(m["name"])
                    await metric_repo.create_metric(ds_id, MetricUpsert(**m))
                    n += 1
        counts[ds_id] = n
    return counts


# ── 清理 ──────────────────────────────────────────────────
async def _clear(ds_id: str) -> None:
    pool = await create_meta_pool()
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute("DELETE FROM bi_semantic WHERE datasource_id = %s", (ds_id,))
            await cur.execute("DELETE FROM bi_metric WHERE datasource_id = %s", (ds_id,))
            await conn.commit()


def _print_summary(title: str, counts: dict[str, int]) -> None:
    total = sum(counts.values())
    print(f"== {title} ==")
    for ds_id, n in sorted(counts.items()):
        print(f"  {ds_id}: {n}")
    print(f"  合计: {total}\n")


async def main() -> None:
    parser = argparse.ArgumentParser(description="语义层/指标层初始化导入")
    parser.add_argument("--reset", action="store_true", help="导入前先清空各库的语义/指标数据")
    parser.add_argument("--no-sync", action="store_true", help="只写 PG，不同步 Qdrant")
    args = parser.parse_args()

    if args.reset:
        ds_ids = {_ds_id(db) for db in _db_ids()}
        for ds_id in sorted(ds_ids):
            await _clear(ds_id)
        print(f"已清空 {len(ds_ids)} 个库的语义/指标数据\n")

    col = await import_column_semantics()
    _print_summary("1) 列级语义", col)

    rule = await import_evidence_rules()
    _print_summary("2) 业务规则(evidence)", rule)

    metric = await import_extracted_metrics()
    _print_summary("3) 指标自动抽取", metric)

    if args.no_sync:
        print("跳过 Qdrant 同步（--no-sync）")
        return

    all_ds = set(col) | set(rule) | set(metric)
    print("== 同步 Qdrant ==")
    for ds_id in sorted(all_ds):
        try:
            s = await vector_store.sync_semantic_for(ds_id)
            m = await vector_store.sync_metric_for(ds_id)
            print(f"  OK {ds_id}: 语义 {s} / 指标 {m}")
        except Exception as e:
            print(f"  X  {ds_id}: {type(e).__name__}: {e}")


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
