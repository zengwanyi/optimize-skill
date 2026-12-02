"""OpenAI Responses transport, normalized for the shared text/tool agent loop.

Only local bounded function tools are supplied. Native output items are retained
in memory and replayed, including encrypted reasoning and assistant phase.
No SDK dependency, server-side response storage or previous_response_id is used.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from config.model_api import ModelAPI
from .agent import AgentError


def api_event_error(event: dict) -> AgentError:
    """Expose only bounded machine codes, never raw error bodies or keys."""
    detail = event.get("error") or (event.get("response") or {}).get("error") or event
    if not isinstance(detail, dict):
        detail = {}
    labels = []
    for key in ("type", "code", "param"):
        value = detail.get(key)
        if (isinstance(value, str) and not value.startswith("sk-")
                and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", value)):
            labels.append(f"{key}={value}")
    retryable = detail.get("code") in ("rate_limit_exceeded", "server_error", "internal_error")
    retryable = retryable or detail.get("type") in ("server_error", "rate_limit_error")
    note = "；API账户余额不足，请充值后续跑" if detail.get("code") == "credit_balance_exhausted" else ""
    return AgentError("OpenAI API error" + (": " + ", ".join(labels) if labels else "") + note,
                      retryable=retryable)


def response_input(messages: list[dict]) -> list[dict]:
    items = []
    for message in messages:
        if "_openai_output" in message:
            items.extend(message["_openai_output"])
        elif message["role"] == "tool":
            items.append({"type": "function_call_output", "call_id": message["tool_call_id"],
                          "output": message["content"]})
        else:
            items.append({"role": message["role"], "content": message["content"]})
    return items


def endpoint_for(base: str) -> str:
    parsed = urllib.parse.urlsplit(base)
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise AgentError("GPT_6_1_SOL_BASE_URL must use HTTPS (HTTP is allowed for localhost tests)")
    if not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise AgentError("GPT_6_1_SOL_BASE_URL must be an API root or /responses endpoint")
    path = parsed.path.rstrip("/")
    if not path:
        path = "/v1/responses"
    elif not path.endswith("/responses"):
        path += "/responses"
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def parse_response(response: dict) -> dict:
    if response.get("status") != "completed":
        raise AgentError("incomplete OpenAI response; check GPT_6_1_SOL_MAX_TOKENS in config/model_api.py")
    output = response.get("output")
    if not isinstance(output, list):
        raise AgentError("OpenAI response is missing output items")
    texts, calls = [], []
    for item in output:
        kind = item.get("type")
        if kind == "message":
            for block in item.get("content", []):
                if block.get("type") == "output_text":
                    texts.append(block["text"])
                elif block.get("type") == "refusal":
                    raise AgentError("OpenAI declined this request")
        elif kind == "function_call":
            if (not item.get("call_id") or not item.get("name")
                    or not isinstance(item.get("arguments"), str)):
                raise AgentError("incomplete function call in OpenAI response")
            calls.append({"id": item["call_id"], "type": "function", "function": {
                "name": item["name"], "arguments": item["arguments"]}})
        elif kind != "reasoning":
            raise AgentError("unsupported output item in OpenAI response")
    message = {"role": "assistant", "content": "".join(texts), "_openai_output": output}
    if calls:
        message["tool_calls"] = calls
    if not texts and not calls:
        raise AgentError("OpenAI returned no text or function calls")
    return {"message": message, "usage": response.get("usage") or {}}


def complete(messages: list[dict], *, settings: ModelAPI, deadline: float,
             tools: list[dict] | None = None) -> dict:
    if not settings.api_key:
        raise AgentError("请在 config/model_api.py 的 GPT_6_1_SOL_API_KEY 中填写密钥")
    endpoint = endpoint_for(settings.base_url)
    payload = {"model": settings.api_model, "input": response_input(messages),
               "stream": True, "store": False, "max_output_tokens": settings.max_tokens,
               "include": ["reasoning.encrypted_content"]}
    if settings.thinking:
        payload["reasoning"] = {"effort": settings.thinking}
    if tools:
        # Existing schemas have optional tool arguments; explicitly disable strict
        # conversion so optional Read.offset/limit and Git.body remain optional.
        payload["tools"] = [{"type": "function", **tool["function"], "strict": False}
                            for tool in tools]
    request = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Authorization": f"Bearer {settings.api_key}",
                                              "Content-Type": "application/json"})
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise AgentError("agent deadline exceeded")
    completed = None
    try:
        with urllib.request.urlopen(request, timeout=min(remaining, 600)) as reply:
            for raw in reply:
                if time.monotonic() >= deadline:
                    raise AgentError("agent deadline exceeded")
                line = raw.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                body = line[5:].strip()
                if body == "[DONE]":
                    break
                event = json.loads(body)
                kind = event.get("type")
                if kind == "response.completed":
                    completed = event["response"]
                elif kind == "response.incomplete":
                    raise AgentError("incomplete OpenAI response; increase GPT_6_1_SOL_MAX_TOKENS in config/model_api.py if length-limited")
                elif kind in ("error", "response.failed"):
                    raise api_event_error(event)
    except urllib.error.HTTPError as e:
        code = e.code
        e.close()
        raise AgentError(f"OpenAI HTTP {code}; check credentials, model, quota and endpoint",
                         retryable=code == 429 or code >= 500) from None
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as e:
        raise AgentError(f"OpenAI transport/stream error ({type(e).__name__})",
                         retryable=True) from None
    if completed is None:
        raise AgentError("interrupted OpenAI stream (missing response.completed)", retryable=True)
    try:
        return parse_response(completed)
    except (KeyError, TypeError, AttributeError) as e:
        raise AgentError(f"invalid OpenAI response ({type(e).__name__})") from None
