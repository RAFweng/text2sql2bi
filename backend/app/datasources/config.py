"""解析 datasources.yaml，取出当前 active 的数据源配置。

一个数据源 = 一个可查询的库（PG 的某个 database / 一个 sqlite 文件）。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from app.core.config import BACKEND_ROOT, PROJECT_ROOT

CONFIG_FILE = BACKEND_ROOT / "datasources.yaml"


@dataclass
class DataSourceConfig:
    id: str
    engine: str            # "postgres" | "sqlite"
    dsn: str | None = None      # postgres 用
    path: Path | None = None    # sqlite 用（绝对路径）


def _to_config(raw: dict) -> DataSourceConfig:
    engine = raw.get("engine")
    cfg = DataSourceConfig(id=raw["id"], engine=engine)

    if engine == "postgres":
        cfg.dsn = raw.get("dsn")
    elif engine == "sqlite":
        p = Path(raw["path"])
        cfg.path = p if p.is_absolute() else PROJECT_ROOT / p
    else:
        raise ValueError(f"不支持的数据源引擎: {engine}")

    return cfg


def load_active_config() -> DataSourceConfig:
    data = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
    active_id = data.get("active")
    if not active_id:
        raise ValueError("datasources.yaml 缺少 active 字段")

    for raw in data.get("datasources", []):
        if raw.get("id") == active_id:
            return _to_config(raw)

    raise ValueError(f"active 指向的 '{active_id}' 未在 datasources.yaml 中定义")
