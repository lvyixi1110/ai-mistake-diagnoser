"""版本化提示词。

命名规则：`<stage>.<system|user>.<version>.md`。
改提示词 = 加一个新版本文件 + 改 PROMPT_VERSION，旧版本留在仓库里，
评测报告才能说清「这份指标是哪个版本的提示词跑出来的」。
"""

from __future__ import annotations

import re
from pathlib import Path

PROMPT_VERSION = "v0.2.1"

_DIR = Path(__file__).resolve().parent
_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def load(name: str, version: str = PROMPT_VERSION) -> str:
    path = _DIR / f"{name}.{version}.md"
    if not path.exists():
        raise FileNotFoundError(f"提示词文件不存在：{path.name}")
    return path.read_text(encoding="utf-8").strip()


def system(stage: str, version: str = PROMPT_VERSION) -> str:
    return load(f"{stage}.system", version)


def user(stage: str, version: str = PROMPT_VERSION, **values: object) -> str:
    """用 {{name}} 占位符替换，避免 str.format 被 JSON 示例里的大括号干扰。"""
    template = load(f"{stage}.user", version)
    rendered = _PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), "")), template)
    if "{{" in rendered:
        missing = sorted(set(_PLACEHOLDER.findall(template)) - set(values))
        raise KeyError(f"提示词缺少占位符取值：{missing}")
    return rendered