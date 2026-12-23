"""BIRD mini-dev 官方基线评测（简化版，先每库跑 1 题 = 11 题）。

流程：直接读官方 baseline_inference/mini_dev_sqlite.jsonl 里拼好的 `prompt` 字段
      -> 用项目统一的 invoke_text 调 LLM 生成 SQL
      -> 在对应 sqlite 库执行
      -> 与 gold SQL 的结果集对比，判 EX（Execution Accuracy）。

与项目统一：配置用 app.core.config.settings，LLM 调用用 app.services.llm.invoke_text。

用法（用 conda 环境，在 backend/ 目录下）：
    python -m app.eval.run_baseline
"""
from __future__ import annotations

import asyncio
import json
import re
import selectors
import sqlite3
from collections import OrderedDict

from app.core.config import PROJECT_ROOT, settings
from app.services.llm import invoke_text

# ── 路径 ─────────────────────────────────────────────────
# 数据统一从 tmp/bird 下取（官方仓库快照）
DATA_DIR = PROJECT_ROOT / "tmp" / "bird" / "minidev" / "minidev" / "dev_databases"
# 官方拼好 prompt 的文件（含 schema + question + evidence）
BASELINE_FILE = (
    PROJECT_ROOT / "tmp" / "bird" / "baseline_inference" / "mini_dev_sqlite.jsonl"
)

NUM_PER_DB = 1   # 每个库取几条题。先 1 条（共 11 题）；改这里跑全量


# ── 工具 ─────────────────────────────────────────────────
def open_db(db_id: str) -> sqlite3.Connection:
    path = DATA_DIR / db_id / f"{db_id}.sqlite"
    if not path.exists():
        raise FileNotFoundError(f"找不到库: {path}")
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def extract_sql(text: str) -> str:
    """从模型输出里抠出 SQL（官方要求输出 sql 代码块，优先提取它）。"""
    text = text.strip()
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1).strip().rstrip(";")
    m = re.search(r"\bSELECT\b", text, re.IGNORECASE)
    if m:
        return text[m.start():].strip().rstrip(";")
    return text.rstrip(";")


def execute(db_id: str, sql: str) -> list[tuple]:
    conn = open_db(db_id)
    try:
        cur = conn.cursor()
        cur.execute(sql.strip().rstrip(";"))
        return cur.fetchall()
    finally:
        conn.close()


def normalize(rows: list[tuple]) -> list[tuple]:
    """结果集标准化：单元格统一为字符串，整行排序，便于集合对比。

    简化点：float 统一到 6 位小数、整数值 float 归一为 int、不区分列顺序。
    BIRD 官方 EX 对浮点/列序有更细的容差，这里先保证流程跑通。
    """
    def cell(v):
        if v is None:
            return "NULL"
        if isinstance(v, bool):
            return str(int(v))
        if isinstance(v, float):
            return str(int(v)) if v.is_integer() else f"{v:.6f}"
        return str(v)

    return sorted(tuple(cell(x) for x in row) for row in rows)


# ── 主流程 ───────────────────────────────────────────────
async def main() -> None:
    rows = [
        json.loads(line)
        for line in BASELINE_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    # 每个 db_id 取前 NUM_PER_DB 条
    by_db: OrderedDict[str, list] = OrderedDict()
    for r in rows:
        by_db.setdefault(r["db_id"], []).append(r)
    selected = [qs[0] for qs in by_db.values()]

    print(f"模型: {settings.LLM_MODEL}")
    print(f"输入: 官方 baseline prompt（{BASELINE_FILE.name}，共 {len(rows)} 题，{len(by_db)} 个库）")
    print(f"本次: 每库取 {NUM_PER_DB} 题，共 {len(selected)} 题\n")

    correct = 0
    for i, q in enumerate(selected, 1):
        db_id, gold, qid = q["db_id"], q["SQL"], q["question_id"]

        # 直接发官方拼好的 prompt（项目统一 LLM 调用）
        try:
            raw = await invoke_text(q["prompt"]) or ""
        except Exception as e:
            print(f"[{i}/{len(selected)}] {db_id} (q{qid}) LLM 调用失败: {e}")
            continue

        pred_sql = extract_sql(raw)

        # 执行 gold，作为基准
        try:
            gold_rows = execute(db_id, gold)
        except Exception as e:
            print(f"[{i}/{len(selected)}] {db_id} (q{qid}) gold SQL 执行失败: {e}")
            continue

        # 执行预测 SQL 并对比
        ok, err = False, ""
        try:
            pred_rows = execute(db_id, pred_sql)
            ok = normalize(pred_rows) == normalize(gold_rows)
        except Exception as e:
            err = f"执行失败: {e}"

        if ok:
            correct += 1
        mark = "OK" if ok else "X"
        print(f"[{i}/{len(selected)}] {mark} {db_id} (q{qid}, {q['difficulty']})")
        print(f"    Q   : {q['question'][:90]}")
        print(f"    pred: {pred_sql[:110]}")
        if not ok:
            print(f"    gold: {gold[:110]}")
            if err:
                print(f"    {err}")

    n = len(selected)
    print(f"\n===== EX: {correct}/{n} = {correct / n * 100:.1f}% =====")


if __name__ == "__main__":
    asyncio.run(
        main(),
        loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()),
    )
