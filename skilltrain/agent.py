"""DeepSeek/OpenAI API workers and a bounded local file/Git tool loop.

Uses only Python's standard library. Edit config/model_api.py and call with
model="deepseek" or model="GPT_6.1_sol". Logs retain the trajectory/read-trace format.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path

from config.model_api import ModelAPI, get_model_api

from .files import archive
from .trajectory import collect_read_trace, render_trajectory

class AgentError(RuntimeError):
    """A failed API request or incomplete agent session."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def _settings(model: str) -> ModelAPI:
    try:
        return get_model_api(model=model)
    except ValueError:
        raise AgentError('invalid config/model_api.py configuration; use model="deepseek" or model="GPT_6.1_sol" '
                         'and check the configuration fields') from None


def _complete(messages: list[dict], *, model: str, deadline: float,
              tools: list[dict] | None = None, on_content=None) -> dict:
    """Assemble streamed content and indexed tool-call fragments from the API."""
    settings = _settings(model)
    if settings.provider == "openai":
        from .openai_api import complete
        return complete(messages, settings=settings, deadline=deadline, tools=tools)
    key = settings.api_key
    if not key:
        raise AgentError("请在 config/model_api.py 的 DEEPSEEK_API_KEY 中填写密钥")
    base = settings.base_url
    # Accept a service root, a /v1 root, or the complete endpoint.
    endpoint = base if base.endswith("/chat/completions") else base + "/chat/completions"
    if not endpoint.startswith("https://") and not endpoint.startswith(("http://localhost:", "http://127.0.0.1:")):
        raise AgentError("DEEPSEEK_BASE_URL must use HTTPS (HTTP is allowed for localhost tests)")
    payload = {"model": settings.api_model, "messages": messages, "stream": True,
               "stream_options": {"include_usage": True},
               "max_tokens": settings.max_tokens,
               "thinking": {"type": settings.thinking}}
    if settings.temperature is not None:
        payload["temperature"] = settings.temperature
    if tools:
        payload["tools"] = tools
    request = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Authorization": f"Bearer {key}",
                                              "Content-Type": "application/json"})
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise AgentError("agent deadline exceeded")
    content: list[str] = []
    reasoning: list[str] = []
    calls: dict[int, dict] = {}
    finish = None
    usage: dict = {}
    try:
        with urllib.request.urlopen(request, timeout=min(remaining, 600)) as response:
            for raw in response:
                if time.monotonic() >= deadline:
                    raise AgentError("agent deadline exceeded")
                line = raw.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue  # SSE comments/keep-alives and blank lines
                body = line[5:].strip()
                if body == "[DONE]":
                    break
                event = json.loads(body)
                if event.get("error"):
                    raise AgentError("DeepSeek returned an API error event")
                if event.get("usage"):
                    usage = event["usage"]
                for choice in event.get("choices", []):
                    if choice.get("index", 0) != 0:
                        continue
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        content.append(delta["content"])
                        if on_content is not None:
                            on_content(len(delta["content"]))
                    if delta.get("reasoning_content"):
                        reasoning.append(delta["reasoning_content"])
                    for fragment in delta.get("tool_calls") or []:
                        item = calls.setdefault(fragment["index"], {
                            "id": "", "type": "function",
                            "function": {"name": "", "arguments": ""}})
                        if fragment.get("id"):
                            item["id"] = fragment["id"]
                        for field in ("name", "arguments"):
                            item["function"][field] += fragment.get("function", {}).get(field) or ""
                    finish = choice.get("finish_reason") or finish
    except urllib.error.HTTPError as e:
        # Do not echo request headers, credentials, response bodies, or prompts.
        e.close()
        raise AgentError(f"DeepSeek HTTP {e.code}; check credentials, model, quota and endpoint",
                         retryable=e.code == 429 or e.code >= 500) from None
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        raise AgentError(f"DeepSeek transport/stream error ({type(e).__name__})",
                         retryable=True) from None
    if finish not in ("stop", "tool_calls"):
        raise AgentError(f"incomplete DeepSeek response (finish_reason={finish!r}); "
                         "increase DEEPSEEK_MAX_TOKENS in config/model_api.py if length-limited",
                         retryable=finish is None)
    message: dict = {"role": "assistant", "content": "".join(content)}
    if reasoning:
        # Thinking-mode tool rounds must replay reasoning_content verbatim.
        message["reasoning_content"] = "".join(reasoning)
    if calls:
        message["tool_calls"] = [calls[i] for i in sorted(calls)]
        if any(not c["id"] or not c["function"]["name"] for c in message["tool_calls"]):
            raise AgentError("incomplete tool call in DeepSeek response")
    return {"message": message, "usage": usage}


def run_text(prompt: str, *, model: str = "deepseek_flash", timeout: int = 1800,
             retries: int = 2, min_chars: int = 200) -> str:
    """One prompt -> one answer; no local tools exposed."""
    last = ""
    for attempt in range(max(0, retries) + 1):
        try:
            result = _complete([{"role": "user", "content": prompt}],
                               model=model, deadline=time.monotonic() + timeout)
            message = result["message"]
            answer = (message.get("content") or "").strip()
            if message.get("tool_calls") or len(answer) < min_chars:
                raise AgentError(f"expected prose, received {len(answer)} characters", retryable=True)
            return answer
        except AgentError as e:
            last = str(e)
            print(f"[{model}] attempt {attempt + 1} failed: {last}", flush=True)
            if not e.retryable:
                break
    raise AgentError(f"text call failed after {attempt + 1} attempts: {last}")


def _event(log, event: dict) -> None:
    log.write(json.dumps(event, ensure_ascii=False) + "\n")
    log.flush()


def _complete_turn(messages: list[dict], *, model: str, deadline: float,
                   tools: list[dict]) -> dict:
    """Retry a transient API failure without replaying completed local tools."""
    for attempt in range(3):
        try:
            return _complete(messages, model=model, deadline=deadline, tools=tools)
        except AgentError as e:
            delay = 2 ** attempt
            if not e.retryable or attempt == 2 or deadline - time.monotonic() <= delay:
                raise
            print(f"[{model}] transient request failure; retrying this turn "
                  f"({attempt + 1}/2)", flush=True)
            time.sleep(delay)
    raise AgentError("request retries exhausted")


def _session(*, prompt: str, model: str, workdir: Path, timeout: int, log,
             read_paths: Sequence[Path], write_paths: Sequence[Path],
             off_limits: Sequence[Path], git_pool: Path | None, json_delivery: bool = False) -> str:
    from .local_tools import LocalTools
    toolbox = LocalTools(workdir=workdir, read_paths=read_paths, write_paths=write_paths,
                         off_limits=off_limits, git_pool=git_pool)
    messages = [{"role": "system", "content": toolbox.instructions() + (" 本次剧本由调用方保存，最终回复须为请求规定的 JSON。" if json_delivery else "")},
                {"role": "user", "content": prompt}]
    started = time.monotonic()
    deadline = started + timeout
    settings = _settings(model)
    _event(log, {"type": "system", "subtype": "init", "model": settings.api_model,
                 "provider": settings.provider,
                 "session_id": f"{settings.provider}-{time.time_ns()}"})
    usage: dict[str, int] = {}
    schemas = toolbox.schemas()
    if json_delivery:
        schemas = [tool for tool in schemas if tool["function"]["name"] in ("Read", "List")]
    for turn in range(settings.max_turns):
        result = _complete_turn(messages, model=model, deadline=deadline, tools=schemas)
        message = result["message"]
        messages.append(message)
        for k, v in result["usage"].items():
            if isinstance(v, int):
                usage[k] = usage.get(k, 0) + v
        blocks = []
        if message.get("reasoning_content"):
            blocks.append({"type": "thinking", "thinking": message["reasoning_content"]})
        if message.get("content"):
            blocks.append({"type": "text", "text": message["content"]})
        calls = message.get("tool_calls") or []
        pending = []
        for call in calls:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"]["arguments"])
                if not isinstance(args, dict):
                    raise ValueError("tool arguments must be an object")
                # Store absolute paths in read traces even when the model used relative paths.
                if name in ("Read", "Write", "Delete") and isinstance(args.get("file_path"), str):
                    args["file_path"] = str(toolbox.path(args["file_path"]))
                tool_result, error = toolbox.execute(name, args, deadline=deadline)
            except (ValueError, TypeError, OSError) as e:
                args = {"invalid_arguments": True}
                tool_result, error = f"Invalid tool arguments: {type(e).__name__}", True
            blocks.append({"type": "tool_use", "id": call["id"], "name": name, "input": args})
            pending.append((call["id"], tool_result, error))
        _event(log, {"type": "assistant", "message": {"content": blocks}})
        if not calls:
            if not (message.get("content") or "").strip():
                raise AgentError("agent returned no answer and no tool calls")
            _event(log, {"type": "result", "num_turns": turn + 1,
                         "duration_ms": int((time.monotonic() - started) * 1000),
                         "usage": usage})
            return message["content"]
        for call_id, text, error in pending:
            messages.append({"role": "tool", "tool_call_id": call_id, "content": text})
            _event(log, {"type": "user", "message": {"content": [{
                "type": "tool_result", "tool_use_id": call_id, "content": text,
                "is_error": error}]}})
    limit = "GPT_6_1_SOL_MAX_TURNS" if settings.provider == "openai" else "DEEPSEEK_MAX_TURNS"
    raise AgentError(f"agent reached {limit} (config/model_api.py) before finishing")


def run_agent(*, role: str, prompt: str, workdir: Path, out_dir: Path,
              model: str = "deepseek_flash", timeout: int = 2400,
              expect: Path | Sequence[Path] | None = None, retries: int = 2,
              deliver: Callable[[str], None] | None = None,
              retry_on_error: bool = False, before_retry: Callable[[], None] | None = None,
              read_paths: Sequence[Path] = (), write_paths: Sequence[Path] = (),
              off_limits: Sequence[Path] = (), git_pool: Path | None = None) -> int:
    """Run a provider tool session, retaining prompts, attempts and read traces."""
    out_dir.mkdir(parents=True, exist_ok=True)
    prompt_path = out_dir / f"{role}_prompt.md"
    log_path = out_dir / f"{role}.jsonl"
    for artifact in (prompt_path, log_path, out_dir / f"{role}_trajectory.md",
                     out_dir / f"{role}_reads.txt", out_dir / f"{role}.stderr"):
        archive(artifact)
    prompt_path.write_text(prompt, encoding="utf-8")
    wanted = [expect] if isinstance(expect, Path) else list(expect or ())
    rc = 1
    for path in wanted:
        archive(path)
    for attempt in range(max(0, retries) + 1):
        if attempt:
            if before_retry:
                before_retry()
            for artifact in (log_path, out_dir / f"{role}_trajectory.md",
                             out_dir / f"{role}_reads.txt", out_dir / f"{role}.stderr"):
                archive(artifact)
            for path in wanted:
                archive(path)
        try:
            with log_path.open("w", encoding="utf-8") as log:
                answer = _session(prompt=prompt, model=model, workdir=workdir,
                         timeout=timeout, log=log, read_paths=read_paths,
                         write_paths=() if deliver else (write_paths or wanted), off_limits=off_limits,
                         git_pool=git_pool, json_delivery=deliver is not None)
                if deliver:
                    deliver(answer)
            rc = 0
        except AgentError as e:
            (out_dir / f"{role}.stderr").write_text(str(e) + "\n", encoding="utf-8")
            print(f"[{role}] {e}", flush=True)
            rc = 1
        (out_dir / f"{role}_trajectory.md").write_text(render_trajectory(log_path), encoding="utf-8")
        (out_dir / f"{role}_reads.txt").write_text(
            "\n".join(collect_read_trace(log_path)) + "\n", encoding="utf-8")
        if not any(not p.is_file() or not p.stat().st_size for p in wanted) and rc == 0:
            return 0
        if not retry_on_error and not wanted:
            break
    return rc if rc else 1
