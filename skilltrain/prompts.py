"""Load and fill the current templates in `prompts/short_drama/`.

Every prompt the system sends lives in that folder as plain markdown with
`{{placeholder}}` slots. Nothing is built by string-concatenation in Python, so
adapting this project to a different craft means editing markdown, not code.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

DEFAULT_PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts" / "short_drama"
PROMPT_DIR = DEFAULT_PROMPT_DIR
_SLOT = re.compile(r"\{\{(\w+)\}\}")


def snapshot(destination: Path) -> None:
    """Freeze the complete current prompt set for a new run."""
    shutil.copytree(DEFAULT_PROMPT_DIR, destination, dirs_exist_ok=True)


def render(name: str, *, prompt_dir: Path | None = None, **values: object) -> str:
    """Fill a template in PROMPT_DIR. Every slot must be given a value."""
    folder = prompt_dir if prompt_dir is not None else PROMPT_DIR
    source = folder / f"{name}.md"
    if name == "forward" and not source.is_file():
        source = folder / "forward_template.md"  # historical comparison exports
    template = source.read_text(encoding="utf-8")
    if "{{screenplay_spec}}" in template:
        values.setdefault("screenplay_spec", (folder / "screenplay.md").read_text(encoding="utf-8"))
    missing = {slot for slot in _SLOT.findall(template)} - set(values)
    if missing:
        raise KeyError(f"prompts/{name}.md needs {sorted(missing)}")
    return _SLOT.sub(lambda m: str(values[m.group(1)]), template)

