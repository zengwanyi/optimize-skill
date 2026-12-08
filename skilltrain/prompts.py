"""Load and fill the prompt templates in `prompts/`.

Every prompt the system sends lives in that folder as plain markdown with
`{{placeholder}}` slots. Nothing is built by string-concatenation in Python, so
adapting this project to a different craft means editing markdown, not code.
"""

from __future__ import annotations

import re
import hashlib
from config import model as model_config
from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts" / "short_drama"
_SLOT = re.compile(r"\{\{(\w+)\}\}")


def uses_screenplay_spec(role: str) -> bool:
    path = PROMPT_DIR / (selected(role) + ".md")
    return "{{screenplay_spec}}" in path.read_text(encoding="utf-8")


def render(name: str, **values: object) -> str:
    """Fill `prompts/<name>.md`. Every slot must be given a value."""
    template = (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")
    if "{{screenplay_spec}}" in template:
        values.setdefault("screenplay_spec", render_selected("screenplay"))
    missing = {slot for slot in _SLOT.findall(template)} - set(values)
    if missing:
        raise KeyError(f"prompts/{name}.md needs {sorted(missing)}")
    return _SLOT.sub(lambda m: str(values[m.group(1)]), template)


def selected(role: str) -> str:
    """从集中配置读取角色对应的模板名，并检查文件是否存在。"""
    name = model_config.PROMPTS.get(role)
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError(f"config/model.py PROMPTS[{role!r}] 应为不带.md的模板文件名")
    if not (PROMPT_DIR / f"{name}.md").is_file():
        raise ValueError(f"提示词文件不存在：prompts/{name}.md（配置角色：{role}）")
    return name


def render_selected(role: str, **values: object) -> str:
    """按角色选用模板；保留原有必填变量检查。"""
    return render(selected(role), **values)


def fingerprints(roles) -> dict:
    """归档模板名与内容摘要，避免更换提示词后混用旧结果。"""
    result = {}
    for role in roles:
        name = selected(role)
        result[role] = {"name": name, "sha256": hashlib.sha256(
            (PROMPT_DIR / f"{name}.md").read_bytes()).hexdigest()}
    if "forward" in result and uses_screenplay_spec("forward"):
        result.update(fingerprints(["screenplay"]))
    return result
