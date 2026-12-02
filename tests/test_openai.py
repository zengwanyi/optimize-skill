"""Offline OpenAI Responses integration: text, native tool replay and training."""
from __future__ import annotations

import io
import json
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from config import model_api
from skilltrain import agent, memory
from skilltrain.openai_api import endpoint_for
from skilltrain.workflows import s5_train


def response(output, *, status="completed"):
    event = {"type": "response.completed", "response": {
        "status": status, "output": output,
        "usage": {"input_tokens": 10, "output_tokens": 20, "total_tokens": 30}}}
    return sse(event)


def sse(*events):
    return io.BytesIO(b": keep-alive\n\n" + b"".join(
        b"event: " + e["type"].encode() + b"\ndata: " + json.dumps(e).encode() + b"\n\n"
        for e in events))


def text_item(text):
    return {"type": "message", "role": "assistant", "id": "msg-1", "status": "completed",
            "phase": "final_answer", "content": [{"type": "output_text", "text": text, "annotations": []}]}


def function_item(name, **args):
    return {"type": "function_call", "id": "fc-1", "call_id": "call-1", "name": name,
            "arguments": json.dumps(args), "status": "completed"}


@patch.object(model_api, "GPT_6_1_SOL_API_KEY", "openai-test-key")
class TestOpenAI(unittest.TestCase):
    def directory(self):
        return Path(tempfile.mkdtemp(prefix="skilltrain-openai-test-"))  # retained, no recursive cleanup

    def test_configuration_case_insensitive_and_secret_hidden(self):
        for name in ("GPT_6.1_sol", "GPT_6_1_SOL", "gpt6.1sol", "gpt-6.1-sol",
                     "openai", "OpenAI", " OPENAI "):
            settings = model_api.get_model_api(name)
            self.assertEqual(settings.provider, "openai")
            self.assertEqual(settings.api_key, "openai-test-key")
            self.assertNotIn("openai-test-key", repr(settings))
        for name, value in (("GPT_6_1_SOL_MAX_TOKENS", 0), ("GPT_6_1_SOL_MAX_TURNS", True),
                            ("GPT_6_1_SOL_REASONING_EFFORT", "bogus"), ("GPT_6_1_SOL_BASE_URL", "")):
            with self.subTest(name=name), patch.object(model_api, name, value):
                with self.assertRaises(ValueError):
                    model_api.get_model_api("openai")

    def test_endpoint_root_versioned_and_complete(self):
        for base in ("https://api.openai.com", "https://api.openai.com/v1",
                     "https://api.openai.com/v1/responses"):
            self.assertEqual(endpoint_for(base), "https://api.openai.com/v1/responses")
        self.assertEqual(endpoint_for("http://localhost:8000/v1"), "http://localhost:8000/v1/responses")
        for base in ("http://remote.example/v1", "https://user:key@remote.example/v1",
                     "https://remote.example/v1?api_key=secret"):
            with self.assertRaises(agent.AgentError):
                endpoint_for(base)

    def test_run_text_uses_responses_parameters(self):
        with patch("urllib.request.urlopen", return_value=response([text_item("回答" * 110)])) as req:
            self.assertEqual(agent.run_text("评估剧本", model="GPT_6.1_sol", retries=0), "回答" * 110)
        request = req.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
        self.assertEqual(request.get_header("Authorization"), "Bearer openai-test-key")
        self.assertEqual(payload["model"], model_api.GPT_6_1_SOL_MODEL)
        self.assertEqual(payload["input"], [{"role": "user", "content": "评估剧本"}])
        self.assertEqual(payload["reasoning"]["effort"], model_api.GPT_6_1_SOL_REASONING_EFFORT)
        self.assertEqual(payload["max_output_tokens"], model_api.GPT_6_1_SOL_MAX_TOKENS)
        self.assertFalse(payload["store"])
        self.assertNotIn("thinking", payload)
        self.assertNotIn("messages", payload)
        self.assertNotIn("max_tokens", payload)
        self.assertNotIn("tools", payload)
        with patch.object(model_api, "GPT_6_1_SOL_REASONING_EFFORT", ""), patch(
                "urllib.request.urlopen", return_value=response([text_item("done")])) as req:
            agent.run_text("test", model="openai", min_chars=1, retries=0)
        self.assertNotIn("reasoning", json.loads(req.call_args.args[0].data))

    def test_missing_key_sends_no_request(self):
        with patch.object(model_api, "GPT_6_1_SOL_API_KEY", ""), patch("urllib.request.urlopen") as req:
            with self.assertRaisesRegex(agent.AgentError, "GPT_6_1_SOL_API_KEY"):
                agent.run_text("test", model="openai", retries=0)
        req.assert_not_called()

    def test_quota_error_is_saved_safely_and_not_retried(self):
        event = {"type": "error", "code": "credit_balance_exhausted",
                 "message": "openai-test-key", "param": None}
        with patch("urllib.request.urlopen", return_value=sse(event)) as req:
            with self.assertRaises(agent.AgentError) as caught:
                agent.run_text("test", model="GPT_6.1_sol", retries=2)
        self.assertEqual(req.call_count, 1)
        self.assertIn("credit_balance_exhausted", str(caught.exception))
        self.assertNotIn("openai-test-key", str(caught.exception))

    def test_http_errors_are_sanitized_and_retryable_as_appropriate(self):
        for code in (401, 429, 500):
            error = urllib.error.HTTPError("https://api.openai.com", code,
                                          "openai-test-key", {}, io.BytesIO(b"openai-test-key"))
            with patch("urllib.request.urlopen", side_effect=error):
                with self.assertRaises(agent.AgentError) as caught:
                    agent._complete([], model="openai", deadline=time.monotonic() + 10)
            self.assertNotIn("openai-test-key", str(caught.exception))
            self.assertIn(str(code), str(caught.exception))
            self.assertEqual(caught.exception.retryable, code != 401)

    def test_incomplete_refused_or_broken_output_is_not_success(self):
        replies = [sse({"type": "response.output_text.delta", "delta": "partial"}),
                   sse({"type": "response.incomplete"}),
                   sse({"type": "error", "message": "openai-test-key"}),
                   sse({"type": "response.failed"}),
                   response([text_item("partial")], status="incomplete"),
                   response([{"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}]),
                   response([{"type": "function_call", "name": "Read", "arguments": "{}"}]),
                   response([])]
        for reply in replies:
            with patch("urllib.request.urlopen", return_value=reply):
                with self.assertRaises(agent.AgentError) as caught:
                    agent._complete([], model="openai", deadline=time.monotonic() + 10)
            self.assertNotIn("openai-test-key", str(caught.exception))

    def test_tool_session_replays_encrypted_reasoning_and_records_reads(self):
        root = self.directory()
        notes, script = root / "notes.txt", root / "script.txt"
        notes.write_text("创作要求", encoding="utf-8")
        reasoning = {"type": "reasoning", "id": "rs-1", "summary": [], "encrypted_content": "encrypted-state"}
        commentary = text_item("先读要求。")
        commentary["phase"] = "commentary"
        first = [reasoning, commentary, function_item("Read", file_path=str(notes))]
        responses = [response(first), response([function_item("Write", file_path=str(script), content="完整剧本")]),
                     response([text_item("已写入")])]
        with patch("urllib.request.urlopen", side_effect=responses) as req:
            rc = agent.run_agent(role="writer", prompt="写剧本", workdir=root, out_dir=root / "logs",
                                 model="openai", read_paths=[notes], expect=script, retries=0)
        self.assertEqual(rc, 0)
        self.assertEqual(script.read_text(), "完整剧本")
        second = json.loads(req.call_args_list[1].args[0].data)
        self.assertEqual(second["input"][2:5], first)
        self.assertEqual(second["input"][5], {"type": "function_call_output", "call_id": "call-1", "output": "创作要求"})
        read = next(t for t in second["tools"] if t["name"] == "Read")
        self.assertFalse(read["strict"])
        self.assertEqual(read["parameters"]["required"], ["file_path"])
        self.assertNotIn("function", read)
        self.assertEqual((root / "logs/writer_reads.txt").read_text().strip(), str(notes.resolve()))
        log = (root / "logs/writer.jsonl").read_text()
        self.assertIn('"provider": "openai"', log)
        self.assertNotIn("openai-test-key", log)
        self.assertNotIn("encrypted-state", log)

    def test_full_openai_training_cycle_and_resume(self):
        root = self.directory()
        work = root / "data/example"
        work.mkdir(parents=True)
        (work / "ep01.txt").write_text("EP 1\nA professional scene.")
        (work / "story.md").write_text("# Chapter 1: Arrival\nA conflict begins.")
        run_root = root / "runs/openai-demo"
        output = run_root / "epoch_00/step_00/example/scripts/ep01.txt"
        report = run_root / "loss/epoch_00/step_00/example.md"
        card = run_root / "memory/01_craft_elements/ending.md"
        card_text = "---\ndescription: Read for scenes with an abrupt ending.\n---\n\n## Rules\nCut on the action.\n"

        def respond(request, **kwargs):
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], model_api.GPT_6_1_SOL_MODEL)
            items = payload["input"]
            prompt = items[1]["content"] if items[0]["role"] == "system" else items[0]["content"]
            rounds = sum(x.get("type") == "function_call_output" for x in items)
            if prompt.startswith("你将看到同一故事"):
                return response([text_item("The model resolves the scene too early. The human cuts on the action. " * 5)])
            if prompt.startswith("你是一位中文剧本编剧"):
                return response([function_item("Write", file_path=str(output), content="EP 1\nINT. ROOM - DAY\nA door slams.")]
                                if rounds == 0 else [text_item("Done.")])
            if prompt.startswith("你是剧本技能训练循环中的优化器"):
                actions = [function_item("Read", file_path=str(report)),
                           function_item("Write", file_path=str(card), content=card_text),
                           function_item("Git", action="commit", message="训练更新 第1轮 第1步 第1/1次共享更新",
                                         body="example ep01-01")]
                if rounds:
                    self.assertNotIn("Error", items[-1]["output"])
                return response([actions[rounds]] if rounds < len(actions) else [text_item("Done.")])
            self.fail("Unexpected training prompt")

        args = ["--work", str(work), "--runs-dir", str(root / "runs"), "--run-id", "openai-demo",
                "--steps", "1", "--episodes-per-step", "1", "--model", "GPT_6.1_sol"]
        with patch("urllib.request.urlopen", side_effect=respond) as req:
            s5_train.main(args)
            count = req.call_count
            s5_train.main(args)
            self.assertEqual(req.call_count, count)
        self.assertEqual(card.read_text(), card_text)
        self.assertTrue(memory.is_clean(run_root / "memory"))
        config_text = (run_root / "config.json").read_text()
        config = json.loads(config_text)
        self.assertEqual(config["backend"], "openai")
        self.assertEqual(config["thinking"], model_api.GPT_6_1_SOL_REASONING_EFFORT)
        self.assertNotIn("openai-test-key", config_text)
