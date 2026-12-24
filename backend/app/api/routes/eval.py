"""评估接口：列出 run、查看单次 run 详情。"""
from fastapi import APIRouter, HTTPException

from app.services.eval_service import get_run, list_runs

router = APIRouter(prefix="/eval", tags=["eval"])


@router.get("/runs", summary="列出所有评估 run")
async def runs():
    return list_runs()


@router.get("/runs/{run_id}", summary="查看单次评估详情")
async def run_detail(run_id: str):
    run = get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run 不存在")
    return run
