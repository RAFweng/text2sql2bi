"""数据源入口：按 datasources.yaml 的 active 创建当前活跃数据源单例。"""
from __future__ import annotations

from app.datasources.config import load_active_config
from app.datasources.postgres import PostgresDataSource
from app.datasources.sqlite import SQLiteDataSource

_current = None


def get_datasource():
    """返回当前 active 数据源（懒加载，一次只活一个）。"""
    global _current
    if _current is None:
        cfg = load_active_config()
        if cfg.engine == "postgres":
            _current = PostgresDataSource(cfg.id, cfg.dsn)
        elif cfg.engine == "sqlite":
            _current = SQLiteDataSource(cfg.id, cfg.path)
        else:
            raise ValueError(f"不支持的数据源引擎: {cfg.engine}")
    return _current
