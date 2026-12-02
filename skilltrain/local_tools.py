"""Local tools for API agents: explicit paths, file writes and fixed Git actions.

There is no shell tool. Reads are limited to supplied evidence; writes target
only episode files or skill cards. Delete accepts one explicitly named card.
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path
from collections.abc import Sequence

from . import memory


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties,
                           "required": required, "additionalProperties": False}}}


class LocalTools:
    def __init__(self, *, workdir: Path, read_paths: Sequence[Path],
                 write_paths: Sequence[Path], off_limits: Sequence[Path] = (),
                 git_pool: Path | None = None):
        self.workdir = workdir.resolve()
        self.read_paths = [p.resolve() for p in read_paths]
        self.write_paths = [p.resolve() for p in write_paths]
        self.off_limits = [p.resolve() for p in off_limits]
        self.git_pool = git_pool.resolve() if git_pool else None

    def path(self, value: str) -> Path:
        if not isinstance(value, str) or not value:
            raise ValueError("a non-empty path is required")
        p = Path(value)
        return (p if p.is_absolute() else self.workdir / p).resolve()

    @staticmethod
    def _within(path: Path, roots: Sequence[Path]) -> bool:
        return any(path == root or (root.is_dir() and root in path.parents) for root in roots)

    def _check(self, path: Path, *, write: bool = False) -> None:
        if ".git" in path.parts or self._within(path, self.off_limits):
            raise PermissionError("path is outside this task's permitted files")
        allowed = self.write_paths if write else self.read_paths + self.write_paths
        if not self._within(path, allowed):
            raise PermissionError("path is outside this task's permitted files")
        if write and self.git_pool:
            rel = path.relative_to(self.git_pool)
            if len(rel.parts) != 2 or rel.parts[0] not in memory.FOLDER_NAMES or path.suffix != ".md":
                raise PermissionError("only individual Markdown cards in the three skill folders may be changed")

    def instructions(self) -> str:
        return (
            "使用提供的函数工具执行文件操作，没有终端。Read(file_path)读取UTF-8文本，"
            "Write(file_path, content)写入完整文件，List(directory)列出允许访问的文件，"
            "Delete(file_path)只删除一个明确路径的技能卡，禁止递归删除和批量清理。"
            "使用Git(action='log'/'status'/'diff')查看技能仓库，"
            "Git(action='commit', message=..., body=...)暂存三个技能目录并执行强制格式检查后提交。"
            "使用任务指定的提交标题与正文。工具错误是反馈，应按反馈修复并重试。"
            "所有人类可读的标题、正文、技能规则、总结与解释用简体中文；工具名、参数键、目录标识保留程序原样。"
            "只有所需文件或提交确实完成后才用中文简短报告。"
            f"当前目录：{self.workdir}。"
        )

    def schemas(self) -> list[dict]:
        string = {"type": "string"}
        tools = [
            _tool("Read", "读取允许访问的UTF-8文件；offset为从1开始的行号。",
                  {"file_path": string, "offset": {"type": "integer"},
                   "limit": {"type": "integer"}}, ["file_path"]),
            _tool("List", "列出允许目录的直接子项，排除.git和归档。",
                  {"directory": string}, ["directory"]),
            _tool("Write", "创建或覆盖允许的文本文件，必须提供完整内容。",
                  {"file_path": string, "content": string}, ["file_path", "content"]),
        ]
        if self.git_pool:
            tools += [
                _tool("Delete", "合并时只删除一个明确路径的Markdown技能卡，禁止目录和通配符。",
                      {"file_path": string}, ["file_path"]),
                _tool("Git", "检查或提交技能库，提交时执行格式检查。",
                      {"action": {"type": "string", "enum": ["status", "log", "diff", "commit"]},
                       "message": string, "body": string}, ["action"]),
            ]
        return tools

    def execute(self, name: str, args: dict, *, deadline: float) -> tuple[str, bool]:
        try:
            if time.monotonic() >= deadline:
                raise TimeoutError("agent deadline exceeded")
            if name in ("Read", "Write", "Delete"):
                path = self.path(args["file_path"])
                args["file_path"] = str(path)
                self._check(path, write=name != "Read")
                if name == "Read":
                    offset, limit = args.get("offset", 1), args.get("limit", 200)
                    if not isinstance(offset, int) or not isinstance(limit, int) or offset < 1 or not 1 <= limit <= 2000:
                        raise ValueError("offset must be positive; limit must be 1..2000")
                    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
                    text = "".join(lines[offset - 1:offset - 1 + limit])
                    return (text[:40000] + ("\n[truncated; use offset/limit to read more]" if len(text) > 40000 else "")), False
                if name == "Write":
                    if not isinstance(args["content"], str) or not args["content"].strip():
                        raise ValueError("content must be non-empty text")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(args["content"], encoding="utf-8")
                    reply = f"Wrote {path} ({len(args['content'].splitlines())} lines)."
                    if self.git_pool:
                        problems = memory.lint_entry(path)
                        if problems:
                            reply += ("\nSaved, but fix these format issues before committing:\n"
                                      + "\n".join(problems))
                    return reply, False
                if not self.git_pool or not path.is_file() or path.is_symlink():
                    raise ValueError("Delete requires one existing skill-card file")
                path.unlink()
                return f"Deleted one file: {path}", False
            if name == "List":
                path = self.path(args["directory"])
                self._check(path)
                entries = []
                for child in sorted(path.iterdir()):
                    if child.name.startswith("."):
                        continue
                    try:
                        self._check(child.resolve())
                    except PermissionError:
                        continue
                    entries.append(child.name + ("/" if child.is_dir() else ""))
                return "\n".join(entries) or "(empty)", False
            if name == "Git" and self.git_pool:
                memory.require_own_repo(self.git_pool)
                action = args["action"]
                commands = {"status": ["status", "--porcelain"],
                            "log": ["log", "-5", "--stat"],
                            "diff": ["diff", "HEAD", "--", *memory.FOLDER_NAMES]}
                if action == "commit":
                    message = args.get("message", "")
                    body = args.get("body", "")
                    if not isinstance(message, str) or not message.strip() or not isinstance(body, str):
                        raise ValueError("commit requires a non-empty message and optional text body")
                    stages = [["add", "--", *memory.FOLDER_NAMES],
                              ["commit", "--allow-empty", "-m", message, "-m", body]]
                elif action in commands:
                    stages = [commands[action]]
                else:
                    raise ValueError("unsupported Git action")
                results = []
                for command in stages:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("agent deadline exceeded")
                    proc = subprocess.run(["git", "-C", str(self.git_pool), *command],
                                          capture_output=True, text=True, check=False,
                                          timeout=min(60, remaining))
                    results.append(proc.stdout + proc.stderr)
                    if proc.returncode:
                        return "\n".join(results)[-40000:], True
                return "\n".join(results)[-40000:] or "OK", False
            raise ValueError("unknown or unavailable tool")
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
            return f"{type(e).__name__}: {e}", True
