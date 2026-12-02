"""通用评估的配置、匿名输入冻结和 JSON 容错检查。"""
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from dataclasses import replace
from skilltrain import evaluate as evaluate
from config.model_api import get_model_api




class JudgeTests(unittest.TestCase):
    def test_judge_uses_local_api_configuration(self):
        out = Path(tempfile.mkdtemp(prefix="judge-config-")) / "response.json"
        api = replace(get_model_api("deepseek_flash"), api_key="test-only-secret")
        with patch.dict(evaluate.model_config.EVALUATE, {"model": "deepseek_flash"}), \
                patch.object(evaluate, "get_stage_api", return_value=api), \
                patch.object(evaluate.agent, "run_text", return_value='{"winner":"tie"}') as call:
            self.assertEqual(evaluate.request_judge("匿名评审", api.api_model, out), '{"winner":"tie"}')
        self.assertEqual(call.call_args.kwargs["model"], "deepseek_flash")
        self.assertNotIn("test-only-secret", out.read_text())

    def test_prepare_freezes_current_script_layout_and_rejects_changed_inputs(self):
        root = Path(tempfile.mkdtemp(prefix="judge-inputs-"))
        before, after = root / "before/scripts", root / "after/scripts"
        for folder in (before, after):
            folder.mkdir(parents=True)
        (before / "ep01.txt").write_text("EP 1\n无技能稿")
        (after / "ep01.txt").write_text("EP 1\n有技能稿")
        outline = root / "story.md"
        outline.write_text("# Chapter 1: 开场\n情节。")
        run = root / "judge"
        evaluate.prepare_inputs(run, before, after, outline, 1, 1)
        key = json.loads((run / "blind-review-key.json").read_text())
        self.assertEqual({item["arm"] for item in key["ep01"].values()}, {"empty", "trained"})
        snapshot = (run / "blind-review/ep01/A.txt").read_text()
        evaluate.prepare_inputs(run, before, after, outline, 1, 1)
        self.assertEqual((run / "blind-review/ep01/A.txt").read_text(), snapshot)
        (after / "ep01.txt").write_text("已修改")
        with self.assertRaises(ValueError):
            evaluate.prepare_inputs(run, before, after, outline, 1, 1)








if __name__ == '__main__':unittest.main()
