"""DeepSeek transport, bounded tools, recovery and an offline training cycle."""
from __future__ import annotations

import io
import json
import os
import tempfile
import time
import unittest
from dataclasses import replace
import urllib.error
from pathlib import Path
from unittest.mock import patch

from config import model_api
from skilltrain import agent, memory, run
from skilltrain.local_tools import LocalTools
from skilltrain.workflows import s0_prepare_data, s1_diffuse, s5_train

CARD = "---\ndescription: Read for scenes with an abrupt ending.\n---\n\n## Rules\nCut on the action.\n"


def answer(content="Done.", calls=None, reasoning=None):
    message = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = calls
    if reasoning:
        message["reasoning_content"] = reasoning
    return {"message": message, "usage": {"prompt_tokens": 10}}


def call(name, **args):
    return {"id": "call-1", "type": "function", "function": {
        "name": name, "arguments": json.dumps(args)}}


def stream(*events):
    lines = [b": keep-alive\n\n"]
    for event in events:
        lines.append(b"data: " + json.dumps(event).encode() + b"\n\n")
    lines.append(b"data: [DONE]\n\n")
    return io.BytesIO(b"".join(lines))


def chunk(delta=None, finish=None):
    return {"choices": [{"index": 0, "delta": delta or {}, "finish_reason": finish}]}


class FilesCase(unittest.TestCase):
    def setUp(self):
        # Explicitly retain fixtures; no TemporaryDirectory/rmtree cleanup.
        self.root = Path(tempfile.mkdtemp(prefix="skilltrain-deepseek-test-"))

    def tools(self, *, git=False):
        pool = self.root / "memory"
        memory.init(pool, self.root / "lint.txt")
        return LocalTools(workdir=self.root, read_paths=[pool],
                          write_paths=[pool / f for f in memory.FOLDER_NAMES],
                          git_pool=pool if git else None)


class TestModelAPI(unittest.TestCase):
    def test_training_profile_is_scoped_and_restored_after_failure(self):
        with patch.multiple(model_api, DEEPSEEK_THINKING="disabled", DEEPSEEK_MAX_TOKENS=8192,
                            TRAIN_MODEL="deepseek_flash", TRAIN_THINKING="enabled", TRAIN_MAX_TOKENS=32768):
            training = model_api.get_training_api()
            self.assertEqual((training.api_model, training.thinking, training.max_tokens),
                             ("deepseek-flash", "enabled", 32768))
            with self.assertRaisesRegex(RuntimeError, "stop"):
                with model_api.use_model_api(training):
                    self.assertEqual(model_api.get_model_api("deepseek_flash"), training)
                    self.assertEqual(model_api.get_model_api("deepseek_v4_pro").thinking, "disabled")
                    raise RuntimeError("stop")
            self.assertEqual(model_api.get_model_api("deepseek_flash").thinking, "disabled")
            self.assertEqual(model_api.get_model_api("deepseek_flash").max_tokens, 8192)

    def test_explicit_model_selection_is_independent_of_legacy_default(self):
        with patch.object(model_api, "DEEPSEEK_MODEL", "configured-default"):
            for name, expected in (("deepseek_flash", "deepseek-flash"),
                                   (" DeepSeek_V4_Pro ", "deepseek-v4-pro"),
                                   ("deepseek-flash", "deepseek-flash"),
                                   ("deepseek-v4-pro", "deepseek-v4-pro")):
                with self.subTest(name=name):
                    api = model_api.get_model_api(name)
                    self.assertEqual(api.provider, "deepseek")
                    self.assertEqual(api.api_model, expected)
            self.assertEqual(model_api.get_model_api().api_model, "deepseek-flash")
            self.assertEqual(model_api.get_model_api("deepseek").api_model, "configured-default")

    def test_provider_selection_is_case_insensitive(self):
        for name in ("deepseek", "Deepseek", "DeepSeek", " DEEPSEEK "):
            self.assertEqual(model_api.get_model_api(model=name).provider, "deepseek")

    def test_unknown_provider_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "deepseek"):
            model_api.get_model_api(model="unknown")

    def test_file_configuration_wins_over_legacy_environment(self):
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "wrong-env-key",
                                     "DEEPSEEK_BASE_URL": "https://wrong.example",
                                     "DEEPSEEK_MODEL": "wrong-model"}), patch.multiple(
                model_api, DEEPSEEK_API_KEY="file-key",
                DEEPSEEK_BASE_URL="https://file.example/v1/", DEEPSEEK_MODEL="file-model"):
            settings = model_api.get_model_api(model="deepseek")
        self.assertEqual(settings.api_key, "file-key")
        self.assertEqual(settings.base_url, "https://file.example/v1")
        self.assertEqual(settings.api_model, "file-model")
        self.assertNotIn("file-key", repr(settings))

    def test_invalid_limits_and_thinking_are_rejected(self):
        for name, value in (("DEEPSEEK_MAX_TOKENS", 0), ("DEEPSEEK_MAX_TURNS", "80"),
                            ("DEEPSEEK_THINKING", "maybe")):
            with self.subTest(name=name), patch.object(model_api, name, value):
                with self.assertRaises(ValueError):
                    model_api.get_model_api(model="deepseek")


class TestTransport(unittest.TestCase):
    @patch.object(model_api, "DEEPSEEK_API_KEY", "test-key")
    def test_evaluation_temperature_does_not_change_default_requests(self):
        for temperature in (None, 0.0):
            api = replace(model_api.get_model_api("deepseek_flash"), temperature=temperature)
            with model_api.use_model_api(api), patch("urllib.request.urlopen", return_value=stream(chunk({"content": "完成"}, "stop"))) as req:
                agent.run_text("评估", model="deepseek_flash", min_chars=1, retries=0)
            payload = json.loads(req.call_args.args[0].data)
            if temperature is None:
                self.assertNotIn("temperature", payload)
            else:
                self.assertEqual(payload["temperature"], 0.0)

    @patch.object(model_api, "DEEPSEEK_API_KEY", "test-key")
    def test_training_http_request_uses_thinking_and_training_budget(self):
        with model_api.use_model_api(model_api.get_training_api("deepseek_flash")):
            with patch("urllib.request.urlopen", return_value=stream(chunk({"content": "完成"}, "stop"))) as req:
                agent.run_text("训练任务", model="deepseek_flash", min_chars=1, retries=0)
        payload = json.loads(req.call_args.args[0].data)
        self.assertEqual(payload["model"], "deepseek-flash")
        self.assertEqual(payload["thinking"]["type"], model_api.TRAIN_THINKING)
        self.assertEqual(payload["max_tokens"], model_api.TRAIN_MAX_TOKENS)

    @patch.object(model_api, "DEEPSEEK_API_KEY", "test-key")
    def test_pro_selector_reaches_http_payload(self):
        with patch("urllib.request.urlopen", return_value=stream(chunk({"content": "评估完成"}, "stop"))) as req:
            agent.run_text("评估", model="deepseek_v4_pro", min_chars=1, retries=0)
        payload = json.loads(req.call_args.args[0].data)
        self.assertEqual(payload["model"], "deepseek-v4-pro")

    @patch.multiple(model_api, DEEPSEEK_API_KEY="test-key",
                    DEEPSEEK_MODEL="test-api-model", DEEPSEEK_THINKING="enabled")
    def test_streamed_tool_fragments_reasoning_and_usage(self):
        reply = stream(chunk({"reasoning_content": "use a file"}),
                       chunk({"tool_calls": [{"index": 0, "id": "t1", "function": {
                           "name": "Read", "arguments": '{"file_'}}]}),
                       chunk({"tool_calls": [{"index": 0, "function": {
                           "arguments": 'path":"/allowed.txt"}'}}]}, "tool_calls"),
                       {"choices": [], "usage": {"total_tokens": 24}})
        with patch("urllib.request.urlopen", return_value=reply) as request:
            result = agent._complete([{"role": "user", "content": "hello"}],
                                     model="deepseek", deadline=time.monotonic() + 10)
        m = result["message"]
        self.assertEqual(m["reasoning_content"], "use a file")
        self.assertEqual(json.loads(m["tool_calls"][0]["function"]["arguments"]),
                         {"file_path": "/allowed.txt"})
        self.assertEqual(result["usage"]["total_tokens"], 24)
        payload = json.loads(request.call_args.args[0].data)
        self.assertEqual(payload["thinking"], {"type": "enabled"})
        self.assertEqual(payload["model"], "test-api-model")

    def test_missing_key_never_sends_a_request(self):
        with patch.object(model_api, "DEEPSEEK_API_KEY", ""), patch("urllib.request.urlopen") as req:
            with self.assertRaisesRegex(agent.AgentError, "DEEPSEEK_API_KEY"):
                agent._complete([], model="deepseek", deadline=time.monotonic() + 10)
            req.assert_not_called()

    @patch.object(model_api, "DEEPSEEK_API_KEY", "secret-test-key")
    def test_http_error_does_not_expose_credentials_or_response_body(self):
        error = urllib.error.HTTPError("https://api.deepseek.com", 401,
                                       "secret-test-key", {}, io.BytesIO(b"secret-test-key"))
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(agent.AgentError) as caught:
                agent._complete([], model="deepseek", deadline=time.monotonic() + 10)
        self.assertIn("401", str(caught.exception))
        self.assertNotIn("secret-test-key", str(caught.exception))

    @patch.object(model_api, "DEEPSEEK_API_KEY", "test-key")
    def test_truncated_and_interrupted_streams_fail(self):
        for reason in ("length", None):
            with self.subTest(reason=reason), patch("urllib.request.urlopen",
                    return_value=stream(chunk({"content": "partial"}, reason))):
                with self.assertRaises(agent.AgentError):
                    agent._complete([], model="deepseek", deadline=time.monotonic() + 10)

    def test_text_retries_short_answers_without_local_tools(self):
        with patch.object(agent, "_complete", side_effect=[answer("short"), answer("x" * 201)]) as api:
            self.assertEqual(agent.run_text("prompt", retries=1), "x" * 201)
            self.assertEqual(api.call_count, 2)
            self.assertNotIn("tools", api.call_args.kwargs)


class TestLocalTools(FilesCase):
    def test_line_limit_feedback_explains_how_many_lines_to_remove(self):
        toolbox = self.tools(git=True)
        card = toolbox.git_pool / "01_craft_elements" / "long.md"
        card.write_text(CARD + "\n" * 51)
        count = len(card.read_text().splitlines())
        problems = memory.lint_entry(card)
        diagnostic = next(p for p in problems if "lines, limit" in p)
        self.assertIn(f"remove at least {count - memory.MAX_LINES}", diagnostic)
        self.assertIn("Blank lines count too", diagnostic)

    def test_reads_cannot_escape_or_follow_symlinks_to_answers(self):
        toolbox = self.tools()
        secret = self.root / "human.txt"
        secret.write_text("ANSWER KEY")
        link = self.root / "memory" / "00_general_rules" / "leak.md"
        link.symlink_to(secret)
        for path in (secret, link, self.root / "memory" / ".git" / "config"):
            text, error = toolbox.execute("Read", {"file_path": str(path)},
                                          deadline=time.monotonic() + 5)
            self.assertTrue(error)
            self.assertNotIn("ANSWER KEY", text)

    def test_writes_only_cards_and_delete_only_one_file(self):
        toolbox = self.tools(git=True)
        card = self.root / "memory" / "01_craft_elements" / "ending.md"
        for path in (self.root / "unrelated.txt", card.parent / "nested" / "a.md",
                     card.parent / "a.txt"):
            self.assertTrue(toolbox.execute("Write", {"file_path": str(path), "content": CARD},
                                            deadline=time.monotonic() + 5)[1])
        self.assertFalse(toolbox.execute("Write", {"file_path": str(card), "content": CARD},
                                         deadline=time.monotonic() + 5)[1])
        self.assertTrue(toolbox.execute("Delete", {"file_path": str(card.parent)},
                                        deadline=time.monotonic() + 5)[1])
        self.assertFalse(toolbox.execute("Delete", {"file_path": str(card)},
                                         deadline=time.monotonic() + 5)[1])
        self.assertFalse(card.exists())

    def test_git_commit_cannot_skip_the_linter(self):
        toolbox = self.tools(git=True)
        card = self.root / "memory" / "01_craft_elements" / "broken.md"
        card.write_text("missing frontmatter")
        text, error = toolbox.execute("Git", {"action": "commit", "message": "test"},
                                      deadline=time.monotonic() + 10)
        self.assertTrue(error)
        self.assertIn("MEMORY_LINT_FAILED", text)
        card.write_text(CARD)
        self.assertFalse(toolbox.execute("Git", {"action": "commit", "message": "test"},
                                         deadline=time.monotonic() + 10)[1])

    def test_recovery_preserves_old_files_and_restores_commit_and_hook(self):
        toolbox = self.tools(git=True)
        pool = toolbox.git_pool
        card = pool / "01_craft_elements" / "ending.md"
        card.write_text(CARD)
        memory.git(pool, "add", "-A")
        self.assertEqual(memory.git(pool, "commit", "-m", "seed", capture=True).returncode, 0)
        before = memory.head(pool)
        card.write_text("bad edit")
        (pool / "scratch.md").write_text("keep this too")
        memory.reset(pool, before)
        self.assertEqual(card.read_text(), CARD)
        self.assertTrue(memory.is_clean(pool))
        archives = list(self.root.glob(".memory.archive-*"))
        self.assertEqual(len(archives), 1)
        self.assertEqual((archives[0] / "scratch.md").read_text(), "keep this too")
        card.write_text("bad again")
        memory.git(pool, "add", "-A")
        self.assertNotEqual(memory.git(pool, "commit", "-m", "blocked", capture=True).returncode, 0)

    def test_prepare_preserves_previous_episode_split(self):
        source = self.root / "source.txt"
        source.write_text("\n\n".join(f"INT. ROOM {n} - DAY\nA person sits."
                                      for n in range(1, 9)))
        work = self.root / "work"
        s0_prepare_data.main(["--text", str(source), "--work", str(work), "--episodes", "4"])
        old = (work / "ep04.txt").read_text()
        (work / "source.txt").write_text("keep original")
        (work / "story.md").write_text("old outline")
        cache = work / ".cache" / "heavy"
        cache.mkdir(parents=True)
        (cache / "ch01.md").write_text("old cached chapter")
        s0_prepare_data.main(["--text", str(source), "--work", str(work), "--episodes", "2"])
        self.assertEqual(len(list(work.glob("ep*.txt"))), 2)
        saved = next(work.glob(".ep04.txt.archive-*"))
        self.assertEqual(saved.read_text(), old)
        self.assertEqual((work / "source.txt").read_text(), "keep original")
        self.assertFalse((work / "story.md").exists())
        self.assertFalse((work / ".cache").exists())
        self.assertEqual(next(work.glob(".story.md.archive-*")).read_text(), "old outline")
        self.assertEqual((next(work.glob("..cache.archive-*")) / "heavy/ch01.md").read_text(), "old cached chapter")


class TestAgentAndTraining(FilesCase):
    def test_outline_resume_keeps_completed_chapters_after_api_failure(self):
        work = self.root / "outline_resume"
        work.mkdir(parents=True)
        for n in (1, 2):
            (work / f"ep{n:02}.txt").write_text(f"EP {n}\nA scene.")
        chapters = [f"# Chapter {n}: Arrival\n" + "A conflict unfolds. " * 20 for n in (1, 2)]
        args = ["--work", str(work), "--workers", "1"]
        with patch.object(agent, "_complete", side_effect=[answer(chapters[0]), agent.AgentError("HTTP 402")]):
            with self.assertRaises(agent.AgentError):
                s1_diffuse.main(args)
        self.assertTrue((work / ".cache/heavy/ch01.md").is_file())
        self.assertFalse((work / "story.md").exists())
        with patch.object(agent, "_complete", return_value=answer(chapters[1])) as api:
            s1_diffuse.main(args)
        self.assertEqual(api.call_count, 1)
        text = (work / "story.md").read_text()
        self.assertEqual(text.count("# Chapter 1:"), 1)
        self.assertEqual(text.count("# Chapter 2:"), 1)

    def test_joint_training_stops_before_update_if_any_work_fails(self):
        works = []
        for name in ("work_a", "work_b"):
            work = self.root / name
            work.mkdir(parents=True)
            (work / "ep01.txt").write_text("EP 1\nA scene.")
            (work / "story.md").write_text("# Chapter 1: Arrival\nA story.")
            works.append(work)
        args = ["--runs-dir", str(self.root / "runs"), "--run-id", "joint",
                "--steps", "1", "--episodes-per-step", "1", "--require-all-works"]
        for work in works:
            args += ["--work", str(work)]
        with patch.object(s5_train, "forward_and_loss", side_effect=[{"work": "work_a"}, None]), patch.object(
                s5_train, "backward_step") as backward:
            with self.assertRaisesRegex(SystemExit, "stopping before updating"):
                s5_train.main(args)
        backward.assert_not_called()
        self.assertEqual(memory.entries(self.root / "runs/joint/memory"), [])

    def test_transient_request_retry_preserves_completed_writes(self):
        output = self.root / "episode.txt"
        out = self.root / "out"
        recovery = unittest.mock.Mock()
        with patch.object(agent, "_complete", side_effect=[
                answer("", [call("Write", file_path=str(output), content="complete script")]),
                agent.AgentError("interrupted stream", retryable=True), answer("done")
        ]) as api, patch("skilltrain.agent.time.sleep"):
            rc = agent.run_agent(role="forward", prompt="write", workdir=self.root,
                                 out_dir=out, expect=output, retries=0, before_retry=recovery)
        self.assertEqual(rc, 0)
        self.assertEqual(api.call_count, 3)
        self.assertEqual(output.read_text(), "complete script")
        recovery.assert_not_called()
        self.assertFalse(list(self.root.glob(".episode.txt.archive-*")))

    def test_thinking_tool_round_replays_reasoning_and_records_absolute_reads(self):
        path = self.root / "notes.md"
        path.write_text("rules")
        out = self.root / "out"
        def api(messages, **kwargs):
            if len(messages) == 2:
                return answer("", [call("Read", file_path="notes.md")], "read the rules")
            self.assertEqual(messages[2]["reasoning_content"], "read the rules")
            self.assertEqual(messages[3]["content"], "rules")
            return answer()
        with patch.object(agent, "_complete", side_effect=api):
            self.assertEqual(agent.run_agent(role="test", prompt="read", workdir=self.root,
                                            out_dir=out, read_paths=[path], retries=0), 0)
        self.assertEqual((out / "test_reads.txt").read_text().strip(), str(path.resolve()))

    def test_missing_outputs_fail_even_when_model_returns_success(self):
        with patch.object(agent, "_complete", return_value=answer("all done")):
            rc = agent.run_agent(role="test", prompt="write", workdir=self.root,
                                 out_dir=self.root / "out", expect=self.root / "never.txt", retries=0)
        self.assertNotEqual(rc, 0)

    def test_retry_archives_partial_outputs_and_requires_fresh_files(self):
        output = self.root / "episode.txt"
        out = self.root / "out"
        counter = 0
        def api(messages, **kwargs):
            nonlocal counter
            counter += 1
            if counter == 1:
                return answer("", [call("Write", file_path=str(output), content="partial")])
            if counter == 2:
                raise agent.AgentError("simulated connection failure")
            return answer("done without writing")
        with patch.object(agent, "_complete", side_effect=api):
            rc = agent.run_agent(role="forward", prompt="write", workdir=self.root,
                                 out_dir=out, expect=output, retries=1)
        self.assertNotEqual(rc, 0)
        self.assertFalse(output.exists())
        saved = next(self.root.glob(".episode.txt.archive-*"))
        self.assertEqual(saved.read_text(), "partial")
        self.assertTrue(list(out.glob(".forward.jsonl.archive-*")))

    def test_turn_limit_prevents_unbounded_tool_calls(self):
        path = self.root / "notes.txt"
        path.write_text("notes")
        with patch.object(model_api, "DEEPSEEK_MAX_TURNS", 1), patch.object(
                agent, "_complete", return_value=answer("", [call("Read", file_path=str(path))])):
            rc = agent.run_agent(role="test", prompt="read", workdir=self.root,
                                 out_dir=self.root / "out", read_paths=[path], retries=0)
        self.assertNotEqual(rc, 0)
        self.assertIn("DEEPSEEK_MAX_TURNS", (self.root / "out" / "test.stderr").read_text())

    def test_diffuse_defaults_to_deepseek_and_creates_story(self):
        work = self.root / "work"
        work.mkdir(parents=True)
        (work / "ep01.txt").write_text("EP 1\nA professional scene.")
        chapter = "# Chapter 1: Arrival\n" + "A conflict unfolds between two characters. " * 10
        with patch.object(agent, "_complete", return_value=answer(chapter)) as api:
            s1_diffuse.main(["--work", str(work), "--workers", "1"])
            original_story = (work / "story.md").read_bytes()
            calls = api.call_count
            s1_diffuse.main(["--work", str(work), "--workers", "1"])
            self.assertEqual(api.call_count, calls)
            self.assertEqual((work / "story.md").read_bytes(), original_story)
        self.assertEqual(api.call_args.kwargs["model"], "deepseek_flash")
        self.assertEqual((work / "story.md").read_text().strip(), chapter.strip())

    def test_resume_refuses_changed_actual_api_model(self):
        root = self.root / "run"
        config = {"works": ["work"], "episodes_per_step": 1, "model": "deepseek",
                  "backend": "deepseek", "api_model": "original-model"}
        run.open_run(root, config)
        with self.assertRaises(SystemExit):
            run.open_run(root, {**config, "api_model": "different-model"})

    def test_full_training_cycle_and_resume_with_mock_api(self):
        self._training_cycle("deepseek")

    def test_pro_training_preserves_selector_through_all_stages_and_resume(self):
        self._training_cycle("deepseek_v4_pro")

    def test_chinese_training_uses_chinese_reconstruction_and_pins_language(self):
        self._training_cycle("deepseek_flash", language="zh")

    def _training_cycle(self, model, language="en"):
        work = self.root / "data" / "example"
        work.mkdir(parents=True)
        (work / "ep01.txt").write_text("EP 1\nA professional scene.")
        (work / "story.md").write_text("# Chapter 1: Arrival\nA conflict begins.")
        run_root = self.root / "runs" / "demo"
        output = run_root / "epoch_00" / "step_00" / "example" / "scripts" / "ep01.txt"
        report = run_root / "loss" / "epoch_00" / "step_00" / "example.md"
        card = run_root / "memory" / "01_craft_elements" / "ending.md"
        def api(messages, **kwargs):
            self.assertEqual(kwargs["model"], model)
            effective = model_api.get_model_api(model)
            self.assertEqual(effective.thinking, model_api.TRAIN_THINKING)
            self.assertEqual(effective.max_tokens, model_api.TRAIN_MAX_TOKENS)
            prompt = messages[1]["content"] if messages[0]["role"] == "system" else messages[0]["content"]
            rounds = sum(m["role"] == "assistant" for m in messages)
            if prompt.startswith("你将看到同一故事"):
                return answer("The model resolves the scene too early. The human cuts on the action. " * 5)
            if prompt.startswith("你是一位中文剧本编剧"):
                self.assertTrue(prompt.startswith("你是一位中文剧本编剧"))
                if rounds == 0:
                    return answer("", [call("Write", file_path=str(output), content="EP 1\nINT. ROOM - DAY\nA door slams.")])
                return answer()
            if prompt.startswith("你是剧本技能训练循环中的优化器"):
                actions = [call("Read", file_path=str(report)),
                           call("Write", file_path=str(card), content=CARD),
                           call("Git", action="commit", message="训练更新 第1轮 第1步 第1/1次共享更新",
                                body="example ep01-01")]
                if rounds < len(actions):
                    if rounds:
                        self.assertFalse("Error" in messages[-1]["content"], messages[-1])
                    return answer("", [actions[rounds]])
                self.assertIn("训练更新 第1轮", messages[-1]["content"])
                return answer()
            self.fail("Unexpected API prompt")
        arguments = ["--work", str(work), "--runs-dir", str(self.root / "runs"),
                     "--run-id", "demo", "--steps", "1", "--episodes-per-step", "1",
                     "--model", model, "--language", language]
        with patch.object(agent, "_complete", side_effect=api) as mocked:
            s5_train.main(arguments)
            count = mocked.call_count
            s5_train.main(arguments)
            self.assertEqual(mocked.call_count, count, "resume must not call the model again")
        self.assertEqual(card.read_text(), CARD)
        backward = run_root / "epoch_00" / "step_00" / "backward" / "g01"
        self.assertTrue((backward / "commit.txt").is_file())
        self.assertIn("ending.md", (backward / "memory.patch").read_text())
        self.assertTrue(memory.is_clean(run_root / "memory"))
        config = json.loads((run_root / "config.json").read_text())
        self.assertEqual(config["backend"], "deepseek")
        self.assertEqual(config["model"], model)
        self.assertEqual(config["api_model"], model_api.get_model_api(model).api_model)
        self.assertEqual(config["thinking"], model_api.TRAIN_THINKING)
        self.assertEqual(config["max_tokens"], model_api.TRAIN_MAX_TOKENS)
        self.assertEqual(config["language"], language)
        self.assertNotIn("api_key", config)


if __name__ == "__main__":
    unittest.main()
