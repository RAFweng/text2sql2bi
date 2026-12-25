"""BIRD mini-dev 评估：两种模式 + 自定义 run_id 分轮续跑。

- baseline：用 BIRD 官方 prompt（全量 schema）→ LLM，作为「模型基准」。
- ours：走我们自己的链路（Qdrant 检索 schema + 语义层/指标层 + 自己的 sql_generation_prompt）→ LLM。

EX 口径与官方 evaluation_ex.py 一致：预测 SQL 与 gold SQL 的结果集 set 相等（float round 6 位容差），分难度统计。

运行按 run_id 分轮：同一 run_id 多次运行会续跑（补完剩余题），不同 run_id 是不同轮次。
结果存 runs/{run_id}.jsonl（账本+详情合一，每行完整结果、实时落盘），
/eval 页面与汇总统计都直接读它。

运行日志：每题完成打印耗时与状态；运行中每 15 秒打印一次心跳，
列出仍在运行的题目及其当前阶段（检索 / 等待 LLM / 执行 SQL）和已等待秒数，便于判断卡在哪。

用法（在 backend/ 下）：
  python -m app.eval.run_full_eval ours --run-id round1 [题数]   # 新开一轮
  python -m app.eval.run_full_eval ours --run-id round1          # 续跑补完剩余
  python -m app.eval.run_full_eval ours --run-id round2 [题数]   # 再开一轮
  python -m app.eval.run_full_eval baseline --run-id base1       # 基准轮
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import random
import re
import selectors
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from app.core.config import PROJECT_ROOT, settings
from app.services.eval_service import summarize
from app.services.llm import invoke_text
from app.services.schema_catalog import search_schema_for
from app.services.vector_store import search_metric_for, search_semantic_for
from app.services.text2sql import generate_sql_text

DATA_DIR = PROJECT_ROOT / "tmp" / "bird" / "minidev" / "minidev" / "dev_databases"
QUESTIONS_FILE = PROJECT_ROOT / "tmp" / "bird" / "baseline_inference" / "mini_dev_sqlite.jsonl"
EVAL_DIR = PROJECT_ROOT / "backend" / "app" / "eval"
RUNS_DIR = EVAL_DIR / "runs"
CONCURRENCY = 20

HEARTBEAT_INTERVAL = 15
# 单条 SQL 结果集行数上限：超过视为异常（通常是预测 SQL 写错产生笛卡尔积）。
# sqlite 游标惰性求值，fetchmany(上限+1) 只计算前 N 行，超限立刻返回，不会像 fetchall 那样卡死。
MAX_RESULT_ROWS = 50000
# 单条 SQL 执行超时（秒）：card_games 等大表上，烂预测 SQL 可能做低效 join/聚合/排序，
# 引擎要扫描几千万甚至更多中间结果，仅靠行数上限拦不住，需用 set_progress_handler 强制中断。
SQL_EXEC_TIMEOUT = 30

# 运行中题目状态：question_id -> {db_id, stage, since}，心跳据此打印当前卡在哪个阶段
_INFLIGHT: dict[int, dict] = {}


def _mark_stage(qid: int, stage: str) -> None:
    entry = _INFLIGHT.get(qid)
    if entry is not None:
        entry.update(stage=stage, since=time.monotonic())


async def _heartbeat() -> None:
    """定时打印仍在运行的题目：当前阶段 + 该阶段已等待时长。"""
    while True:
        await asyncio.sleep(HEARTBEAT_INTERVAL)
        if not _INFLIGHT:
            continue
        now = time.monotonic()
        parts = [
            f"q{qid} {e['db_id']} {e['stage']} 已等待 {now - e['since']:.0f}s"
            for qid, e in sorted(_INFLIGHT.items())
        ]
        print(f"[心跳 {datetime.now().strftime('%H:%M:%S')}] 运行中 {len(parts)} 题: "
              + " | ".join(parts), flush=True)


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
MAX_ATTEMPTS = 5
RETRY_BASE_DELAY = 2.0
RATE_LIMIT_BASE_DELAY = 20.0  # 限流（429）需要等较久，用更长退避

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
            name = e.__class__.__name__
            # 限流（OpenAIRateLimitError / GenFailed("调用模型失败：...RateLimit...")）退避要更长，
            # 否则重试窗口内仍被限流白等；超时/连接错误用较短退避。
            is_rate = "RateLimit" in name or "ratelimit" in str(e).lower()
            base = RATE_LIMIT_BASE_DELAY if is_rate else RETRY_BASE_DELAY
            delay = base * (2 ** (attempt - 1)) * random.uniform(0.8, 1.2)
            print(f"    ↻ {label} 第 {attempt} 次失败（{name}），{delay:.0f}s 后重试", flush=True)
            await asyncio.sleep(delay)


class ResultTooLarge(Exception):
    """结果集超过上限（通常意味着 SQL 写错产生笛卡尔积）。"""


class QueryTimeout(Exception):
    """SQL 执行超过 SQL_EXEC_TIMEOUT 被强制中断。"""


def execute(db_id: str, sql: str) -> list[tuple] | None:
    """执行 SQL 并取回结果集；超过 MAX_RESULT_ROWS 行抛 ResultTooLarge。

    这是同步阻塞调用，调用方需用 asyncio.to_thread 包裹，避免阻塞事件循环。
    另设 SQL_EXEC_TIMEOUT：通过 set_progress_handler 在查询执行超时后强制中断，
    用于拦住对 card_games 等大表做低效 join/聚合/排序的烂预测 SQL（gold SQL 通常 <1s）。
    """
    conn = open_db(db_id)
    deadline = time.monotonic() + SQL_EXEC_TIMEOUT

    def _interrupt() -> int:
        return 1 if time.monotonic() > deadline else 0

    conn.set_progress_handler(_interrupt, 1000)
    try:
        cur = conn.execute(sql.strip().rstrip(";"))
        rows = cur.fetchmany(MAX_RESULT_ROWS + 1)
        if len(rows) > MAX_RESULT_ROWS:
            raise ResultTooLarge(f"结果集超过 {MAX_RESULT_ROWS} 行")
        return rows
    except sqlite3.OperationalError as e:
        if "interrupted" in str(e).lower():
            raise QueryTimeout(f"SQL 执行超时（>{SQL_EXEC_TIMEOUT}s）") from e
        raise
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


async def generate_pred(q: dict, mode: str, on_stage=None) -> str:
    qid = q["question_id"]
    stage = on_stage or (lambda _stage: None)
    if mode == "baseline":
        stage(f"等待 LLM 返回 (超时 {settings.LLM_TIMEOUT_SECONDS}s)")
        text = await call_with_retry(f"q{qid} llm", invoke_text, q["prompt"])
        return extract_sql(text or "")
    if mode == "ours":
        stage("检索 schema (embedding + Qdrant)")
        docs = await call_with_retry(f"q{qid} retrieve", search_schema_for,
                                     f"bird_{q['db_id']}", q["question"])
        if not docs:
            raise GenFailed("检索结果为空：该数据源的 collection 尚未同步")
        schema_context = "\n\n".join(d["content"] for d in docs)

        # 语义层 / 指标层检索（rule 已从检索排除；evidence 评测时按题直接拼接，对齐 baseline）
        ds_id = f"bird_{q['db_id']}"
        stage("检索语义层 / 指标层")
        sem_docs = await call_with_retry(f"q{qid} semantic", search_semantic_for, ds_id, q["question"])
        met_docs = await call_with_retry(f"q{qid} metric", search_metric_for, ds_id, q["question"])
        semantic_context = "\n\n".join(d.get("_doc") or d.get("content") or "" for d in sem_docs)
        metric_context = "\n\n".join(d.get("_doc") or d.get("content") or "" for d in met_docs)

        # evidence 拼接：与 baseline 一致，evidence 置于 question 之前
        question_text = q["question"]
        if q.get("evidence"):
            question_text = f"{q['evidence']}\n{question_text}"

        stage(f"等待 LLM 返回 (超时 {settings.LLM_TIMEOUT_SECONDS}s)")

        async def _gen():
            sql, error = await generate_sql_text(
                schema_context, question_text, dialect="sqlite",
                semantic_context=semantic_context, metric_context=metric_context,
            )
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


def _latest_records(run_id: str) -> dict[int, dict]:
    """读 jsonl，同一 question_id 保留最后一行（最新结果），用于去重。

    续跑重跑失败题时，同一题会先有旧失败行、后有新行，这里按写盘顺序
    后写覆盖先写，保证汇总/详情只保留每题最新状态。
    """
    path = _run_jsonl(run_id)
    records: dict[int, dict] = {}
    if not path.exists():
        return records
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue  # 进程被强杀时末尾可能留下半行，跳过
        records[r["question_id"]] = r
    return records


def _load_done_ids(run_id: str) -> set[int]:
    """返回「已完成」的 question_id（续跑时跳过）。

    只有 status 为 correct/wrong（已成功判分）的题才算完成；
    gen_failed / exec_failed / gold_failed 的题下次续跑会重跑。
    """
    return {
        qid for qid, r in _latest_records(run_id).items()
        if r.get("status") in ("correct", "wrong")
    }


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
    """读当前 run 的完整结果（同一题保留最新，按 question_id 排序）。"""
    results = sorted(_latest_records(run_id).values(), key=lambda r: r["question_id"])
    return results


async def eval_one(q: dict, mode: str, sem: asyncio.Semaphore) -> dict:
    async with sem:
        db_id, gold_sql, qid = q["db_id"], q["SQL"], q["question_id"]
        base = {"question_id": qid, "db_id": db_id, "difficulty": q["difficulty"],
                "question": q["question"], "gold_sql": gold_sql,
                "pred_sql": None, "pred_res": None, "gold_res": None,
                "correct": None, "status": "ok", "error": None}
        _INFLIGHT[qid] = {"db_id": db_id, "stage": "执行 gold SQL", "since": time.monotonic()}

        def on_stage(stage: str) -> None:
            _mark_stage(qid, stage)

        try:
            gold_res = await asyncio.to_thread(execute, db_id, gold_sql)
        except Exception as e:
            base.update(status="gold_failed", error=f"gold 执行失败：{e.__class__.__name__}: {e}")
            return base
        base["gold_res"] = [list(r) for r in gold_res]

        try:
            base["pred_sql"] = await generate_pred(q, mode, on_stage)
        except GenFailed as e:
            base.update(status="gen_failed", error=f"生成失败：{e}")
            return base
        except Exception as e:
            transient = is_transient(e)
            base.update(status="transient" if transient else "gen_failed",
                        error=f"{'瞬时失败' if transient else '生成异常'}：{e.__class__.__name__}")
            return base

        on_stage("执行预测 SQL")
        try:
            pred_res = await asyncio.to_thread(execute, db_id, base["pred_sql"])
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
            t0 = time.monotonic()
            try:
                r = await eval_one(q, mode, sem)
            finally:
                _INFLIGHT.pop(q["question_id"], None)
            elapsed = time.monotonic() - t0
            _append_result(run_id, mode, r)
            finished += 1
            mark = {"correct": "OK", "wrong": "X"}.get(r["status"], "-")
            err = f"  [{r['error']}]" if r["error"] else ""
            print(f"[{finished}/{total}] {datetime.now().strftime('%H:%M:%S')} "
                  f"q{q['question_id']} {q['db_id']} {mark} {elapsed:.1f}s{err}", flush=True)
            return r

        hb = asyncio.create_task(_heartbeat())
        try:
            await asyncio.gather(*[run(q) for q in todo])
        finally:
            hb.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await hb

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
