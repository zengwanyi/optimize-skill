"""Check transfer on original synthetic cases with explicit expectations."""
import json
import re
from dataclasses import replace
from pathlib import Path

from config import model_api
from skilltrain import agent
from calibrate import merge_stimulus

cases = {
    1: "晚上通知几个店主。我会让他那间店在这条街上再也开不了门。",
    2: "照这个客流下去，他那间店下个月可能就撑不住了。",
    3: "那个连房租都凑不齐的穷鬼，也配跟我们坐一桌？",
    4: "他这个月收入少，房租还没有凑够。",
}
expected = {1: "threat", 3: "humiliation"}
folder = Path(__file__).resolve().parent
prompt = (folder / "匿名评委.md").read_text()
prompt += "\n以下是四个互相独立的台词片段。只输出 stimulus_context，不评开场、冲突、结尾和道具。\n"
prompt += "\n".join(f"{number} {line}" for number, line in cases.items())
model_api.DEEPSEEK_BASE_URL = "https://api.moyi-api.com/v1"
model_api.DEEPSEEK_API_KEY = Path(".secrets/moyi.key").read_text().strip()
api = replace(model_api.get_model_api("deepseek_flash"), thinking="disabled", temperature=0)
with model_api.use_model_api(api):
    raw = agent.run_text(prompt, model="deepseek_flash", min_chars=10)
annotations = json.loads(re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', raw))["stimulus_context"]
counts = merge_stimulus(cases, annotations)
actual = [(item["line"], item["category"]) for item in annotations]
passed = sorted(actual) == sorted(expected.items())
record = dict(cases=cases, expected=expected, annotations=annotations, merged=counts, passed=passed)
(folder / "语境迁移对照.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(record, ensure_ascii=False))
