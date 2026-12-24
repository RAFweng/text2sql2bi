"""BIRD mini-dev 评估：两种模式 + 自定义 run_id 分轮续跑。

- baseline：用 BIRD 官方 prompt（全量 schema）→ LLM，作为「模型基准」。
- ours：走我们自己的链路（Qdrant 检索 + 自己的 sql_generation_prompt）→ LLM。

EX 口径与官方 evaluation_ex.py 一致：预测 SQL 与 gold SQL 的结果集 set 相等（float round 6 位容差），分难度统计。

运行按 run_id 分轮：同一 run_id 多次运行会续跑（补完剩余题），不同 run_id 是不同轮次。
进行中的结果存 runs/{run_id}.jsonl（账本+详情合一，每行完整结果、实时落盘）；
跑完自动转成 runs/{run_id}.json 快照（供 /eval 页面分轮展示），并删除 jsonl。

用法（在 backend/ 下）：
  python -m app.eval.run_full_eval ours --run-id round1 [题数]   # 新开一轮
  python -m app.eval.run_full_eval ours --run-id round1          # 续跑补完剩余
  python -m app.eval.run_full_eval ours --run-id round2 [题数]   # 再开一轮
  python -m app.eval.run_full_eval baseline --run-id base1       # 基准轮
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
import selectors
import sqlite3
from datetime import datetime
from pathlib import Path

from app.core.config import PROJECT_ROOT, settings
from app.services.eval_service import summarize
from app.services.llm import invoke_text
from app.services.schema_catalog import search_schema_for
from app.services.text2sql import generate_sql_text

DATA_DIR = PROJECT_ROOT / "tmp" / "bird" / "minidev" / "minidev" / "dev_databases"
QUESTIONS_FILE = PROJECT_ROOT / "tmp" / "bird" / "baseline_inference" / "mini_dev_sqlite.jsonl"
EVAL_DIR = PROJECT_ROOT / "backend" / "app" / "eval"
RUNS_DIR = EVAL_DIR / "runs"
CONCURRENCY = 5


def open_db(db_id: str) -> sqlite3.Connection:
    path = DATA_DIR / db_id / f"{db_id}.sqlite"
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def extract_sql(text: str) -> str:
    text = text.strip()
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1).strip().rstrip(";")
    m = re.search(r"\bSELECT\b", text, re.IGNORECASE)
    if m:
        return text[m.start():].strip().rstrip(";")
    return text.rstrip(";")


# ── 瞬时错误重试 ────────────────────────────────────────────────
MAX_ATTEMPTS = 3
RETRY_BASE_DELAY = 1.5

_TRANSIENT_NAMES = {
    "APIConnectionError", "APITimeoutError", "RateLimitError",
    "InternalServerError", "ServiceUnavailableError", "BadGatewayError",
    "TimeoutException", "Timeout", "ConnectError", "ConnectTimeout",
    "ReadTimeout", "ReadError", "RemoteProtocolError", "PoolTimeout",
    "AuthenticationError",
}
_TRANSIENT_HINTS = ("timeout", "timed out", "rate limit", "429", "500", "502",
                    "503", "504", "connection", "overloaded", "temporarily")


class GenFailed(Exception):
    """把 generate_sql_text 返回的错误文案提升成异常，让重试层统一判断。"""


def is_transient(e: Exception) -> bool:
    if isinstance(e, GenFailed):
        return str(e).startswith("调用模型失败")
    name = e.__class__.__name__
    msg = str(e).lower()
    return name in _TRANSIENT_NAMES or any(h in msg for h in _TRANSIENT_HINTS)


async def call_with_retry(label: str, fn, *args, **kwargs):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return await fn(*args, **kwargs)
        except Exception as e:
            if not is_transient(e) or attempt == MAX_ATTEMPTS:
                raise
            delay = RETRY_BASE_DELAY * (2 ** (attempt - 1)) * random.uniform(0.5, 1.5)
            print(f"    ↻ {label} 第 {attempt} 次失败（{e.__class__.__name__}），"
                  f"{delay:.1f}s 后重试", flush=True)
            await asyncio.sleep(delay)


def execute(db_id: str, sql: str) -> list[tuple] | None:
    conn = open_db(db_id)
    try:
        return conn.execute(sql.strip().rstrip(";")).fetchall()
    finally:
        conn.close()


def _norm(v):
    if isinstance(v, float):
        return round(v, 6)
    return v


def calculate_ex(pred: list[tuple] | None, gold: list[tuple] | None) -> bool:
    if pred is None or gold is None:
        return False
    pred_norm = {tuple(_norm(x) for x in row) for row in pred}
    gold_norm = {tuple(_norm(x) for x in row) for row in gold}
    return pred_norm == gold_norm


async def generate_pred(q: dict, mode: str) -> str:
    qid = q["question_id"]
    if mode == "baseline":
        text = await call_with_retry(f"q{qid} llm", invoke_text, q["prompt"])
        return extract_sql(text or "")
    if mode == "ours":
        docs = await call_with_retry(f"q{qid} retrieve", search_schema_for,
                                     f"bird_{q['db_id']}", q["question"])
        if not docs:
            raise GenFailed("检索结果为空：该数据源的 collection 尚未同步")
        schema_context = "\n\n".join(d["content"] for d in docs)
        question_text = q["question"]
        if q.get("evidence"):
            question_text += f"\n\n补充说明：{q['evidence']}"

        async def _gen():
            sql, error = await generate_sql_text(schema_context, question_text, dialect="sqlite")
            if error:
                raise GenFailed(error)
            return sql

        sql = await call_with_retry(f"q{qid} gen", _gen)
        return (sql or "").rstrip(";")

    raise ValueError(f"未知 mode: {mode}")


# ── run 文件管理：jsonl 账本+详情 → json 快照 ─────────────────────

def _run_jsonl(run_id: str) -> Path:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    return RUNS_DIR / f"{run_id}.jsonl"


def _load_done_ids(run_id: str) -> set[int]:
    """读进行中的 jsonl，返回已完成的 question_id（续跑时跳过）。"""
    path = _run_jsonl(run_id)
    if not path.exists():
        return set()
    ids = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            ids.add(json.loads(line)["question_id"])
        except Exception:
            continue
    return ids


def _append_result(run_id: str, mode: str, r: dict) -> None:
    """每完成一题实时落盘完整结果（含 mode/model 元信息）；瞬时失败不写。"""
    if r.get("status") == "transient":
        return
    rec = {**r, "mode": mode, "model": settings.LLM_MODEL,
           "created_at": datetime.now().isoformat()}
    with open(_run_jsonl(run_id), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _read_run(run_id: str) -> list[dict]:
    """读当前 run 的完整结果（按 question_id 排序）。"""
    path = _run_jsonl(run_id)
    if not path.exists():
        return []
    results = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    results.sort(key=lambda r: r["question_id"])
    return results


async def eval_one(q: dict, mode: str, sem: asyncio.Semaphore) -> dict:
    async with sem:
        db_id, gold_sql, qid = q["db_id"], q["SQL"], q["question_id"]
        base = {"question_id": qid, "db_id": db_id, "difficulty": q["difficulty"],
                "question": q["question"], "gold_sql": gold_sql,
                "pred_sql": None, "pred_res": None, "gold_res": None,
                "correct": None, "status": "ok", "error": None}

        try:
            gold_res = execute(db_id, gold_sql)
        except Exception as e:
            base.update(status="gold_failed", error=f"gold 执行失败：{e.__class__.__name__}: {e}")
            return base
        base["gold_res"] = [list(r) for r in gold_res]

        try:
            base["pred_sql"] = await generate_pred(q, mode)
        except GenFailed as e:
            base.update(status="gen_failed", error=f"生成失败：{e}")
            return base
        except Exception as e:
            transient = is_transient(e)
            base.update(status="transient" if transient else "gen_failed",
                        error=f"{'瞬时失败' if transient else '生成异常'}：{e.__class__.__name__}")
            return base

        try:
            pred_res = execute(db_id, base["pred_sql"])
        except Exception as e:
            base.update(status="exec_failed", error=f"pred 执行失败：{e.__class__.__name__}: {e}")
            return base
        base["pred_res"] = [list(r) for r in pred_res]
        base["correct"] = calculate_ex(pred_res, gold_res)
        base["status"] = "correct" if base["correct"] else "wrong"
        return base


async def main() -> None:
    parser = argparse.ArgumentParser(description="BIRD mini-dev 评估")
    parser.add_argument("mode", choices=["baseline", "ours"], nargs="?", default="baseline")
    parser.add_argument("limit", type=int, nargs="?", default=None, help="本次最多跑几题")
    parser.add_argument("--run-id", dest="run_id", default=None, help="轮次 id；同一 id 续跑")
    args = parser.parse_args()

    mode = args.mode
    if args.run_id:
        if any(c in args.run_id for c in ("/", "\\", "..")):
            raise SystemExit("run_id 不能包含路径分隔符")
        run_id = args.run_id
    else:
        run_id = f"{mode}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    rows = [json.loads(l) for l in QUESTIONS_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
    done_ids = _load_done_ids(run_id)
    todo = [q for q in rows if q["question_id"] not in done_ids]
    if args.limit is not None:
        todo = todo[:args.limit]

    print(f"run_id: {run_id} | 模式: {mode} | 模型: {settings.LLM_MODEL} | "
          f"已完成 {len(done_ids)} | 本次待跑 {len(todo)}\n", flush=True)

    if todo:
        sem = asyncio.Semaphore(CONCURRENCY)
        total, finished = len(todo), 0

        async def run(q):
            nonlocal finished
            r = await eval_one(q, mode, sem)
            _append_result(run_id, mode, r)
            finished += 1
            mark = {"correct": "OK", "wrong": "X"}.get(r["status"], "-")
            err = f"  [{r['error']}]" if r["error"] else ""
            print(f"[{finished}/{total}] q{q['question_id']} {q['db_id']} {mark}{err}", flush=True)
            return r

        await asyncio.gather(*[run(q) for q in todo])

    results = _read_run(run_id)
    if not results:
        print("没有任何可汇总的结果", flush=True)
        return

    s = summarize(results)
    print("\n" + "=" * 70, flush=True)
    print(f"run_id: {run_id}（{s['total']} 题参与判分）", flush=True)
    print(f"{'难度':<16}{'计入':>6}{'正确':>8}{'准确率':>10}", flush=True)
    for d, st in s["difficulty"].items():
        acc = st["correct"] / st["count"] * 100 if st["count"] else 0
        print(f"{d:<16}{st['count']:>6}{st['correct']:>8}{acc:>9.2f}%", flush=True)
    print("-" * 70, flush=True)
    tot, cor = s["total"], s["correct"]
    print(f"{'总体':<16}{tot:>6}{cor:>8}{cor / tot * 100 if tot else 0:>9.2f}%", flush=True)
    if s["excluded"]:
        print(f"（另有 {s['excluded']} 题 gold 跑不通，已剔除）", flush=True)
    print(f"状态分布: {s['status_breakdown']}", flush=True)
    print("=" * 70, flush=True)
    print(f"\n账本文件: {_run_jsonl(run_id)}", flush=True)


if __name__ == "__main__":
    asyncio.run(main(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
