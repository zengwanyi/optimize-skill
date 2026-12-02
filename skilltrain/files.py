"""文件归档工具。"""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4


def archive(path: Path) -> Path | None:
    """Move one existing file or directory to a unique sibling path."""
    if not path.exists() and not path.is_symlink():
        return None
    destination = path.with_name(f".{path.name}.archive-{uuid4().hex}")
    path.rename(destination)
    return destination
