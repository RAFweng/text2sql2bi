"""评估结果读取：扫描 runs 目录的 jsonl，提供 run 列表与单次 run 详情。

每个 run_id 对应一个 runs/{run_id}.jsonl（续跑账本 + 完整详情合一），
读取时实时汇总 summary，前端按 run_id 分轮展示。
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from app.core.config import PROJECT_ROOT

RUNS_DIR = PROJECT_ROOT / "backend" / "app" / "eval" / "runs"

GRADED_STATUSES = ("correct", "wrong", "exec_failed", "gen_failed")


def _is_graded(r: dict) -> bool:
    """该题是否进准确率分母。

    gold_failed（gold SQL 本身跑不通）不计入；没有 status 字段的旧记录退回 correct is not None。
    """
    status = r.get("status")
    if status is None:
        return r.get("correct") is not None
    return status in GRADED_STATUSES


def summarize(results: list[dict]) -> dict:
    """从每题结果算汇总。

    分母口径与 BIRD 官方 evaluation_ex.py 一致：
      - gold 跑不通（gold_failed）的题剔除，不进分母；
      - 预测 SQL 执行失败（exec_failed）/ 生成失败（gen_failed）算答错，进分母。
    """
    graded = [r for r in results if _is_graded(r)]
    by_diff: dict[str, list] = defaultdict(list)
    for r in graded:
        by_diff[r["difficulty"]].append(r)

    def stat(rs):
        return {"count": len(rs), "correct": sum(1 for r in rs if r.get("correct") is True)}

    breakdown: dict[str, int] = defaultdict(int)
    for r in results:
        breakdown[r.get("status") or "unknown"] += 1

    return {
        "total": len(graded),
        "correct": sum(1 for r in graded if r.get("correct") is True),
        "excluded": len(results) - len(graded),
        "status_breakdown": dict(breakdown),
        "difficulty": {d: stat(by_diff[d]) for d in ("simple", "moderate", "challenging")
                       if by_diff[d]},
    }


def _read_jsonl(run_id: str) -> list[dict]:
    path = RUNS_DIR / f"{run_id}.jsonl"
    if not path.exists():
        return []
    # 同一 question_id 保留最后一行（最新结果），续跑重跑失败题后避免旧行重复计数
    latest: dict[int, dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        latest[r["question_id"]] = r
    results = sorted(latest.values(), key=lambda r: r["question_id"])
    return results


def list_runs() -> list[dict]:
    """列出所有 run（按文件修改时间倒序），只返回汇总信息。"""
    if not RUNS_DIR.exists():
        return []
    runs = []
    for f in sorted(RUNS_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        results = _read_jsonl(f.stem)
        if not results:
            continue
        first = results[0]
        runs.append({
            "run_id": f.stem,
            "mode": first.get("mode", "unknown"),
            "created_at": datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
            "model": first.get("model", "unknown"),
            "summary": summarize(results),
        })
    return runs


def get_run(run_id: str) -> dict | None:
    """获取单次 run 的完整详情（含每题结果 + 实时汇总）。"""
    if any(c in run_id for c in ("/", "\\", "..")):
        return None
    results = _read_jsonl(run_id)
    if not results:
        return None
    first = results[0]
    return {
        "run_id": run_id,
        "mode": first.get("mode", "unknown"),
        "created_at": first.get("created_at"),
        "model": first.get("model", "unknown"),
        "summary": summarize(results),
        "results": results,
    }
