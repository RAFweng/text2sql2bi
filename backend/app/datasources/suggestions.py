"""推荐问题：从包内资源 app/assets/suggestions.json 读取，按当前数据源随机抽取。

问题作为「资产」随代码打包（app/assets/），与运行配置（.env / datasources.yaml）分离。
"""
from __future__ import annotations

import json
import random
from importlib.resources import files

from app.datasources.config import load_active_config


def _load() -> dict[str, list[str]]:
    try:
        text = files("app.assets").joinpath("suggestions.json").read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    return json.loads(text)


def get_suggestions(limit: int = 4) -> list[str]:
    questions = _load().get(load_active_config().id, [])
    if not questions:
        return []
    if len(questions) <= limit:
        return list(questions)
    return random.sample(questions, limit)
