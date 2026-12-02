"""公开运行配置：直接修改本文件即可，无需设置终端环境变量。

密钥和接口地址仍填在本地 model_api.py；显式命令行参数覆盖这里的默认值。
训练共用 TRAIN 配置，避免 forward/loss/backward 各自选择不同模型。
"""
from __future__ import annotations

DEFAULT = {
    "model": "deepseek_flash", "thinking": "enabled", "max_tokens": 8192,
    "max_turns": 80, "temperature": None,
}
OPENAI = {"reasoning_effort": "high", "max_tokens": 16384, "max_turns": 80}
TRAIN = {
    **DEFAULT, "max_tokens": 32768,
    "steps": 4, "episodes_per_step": 5, "epochs": 1,
    "group_size": 4, "workers": 4, "language": "zh",
    "forward_timeout": 2400, "loss_timeout": 1800, "backward_timeout": 5400,
}
OUTLINE = {
    **DEFAULT, "thinking": "disabled", "timeout": 1800, "retries": 2,
    "attempts": 6, "review": True, "workers": 8, "noise": "heavy",
}
REWRITE = {**DEFAULT, "timeout": 2400, "retries": 2, "language": "zh"}
EVALUATE = {
    "model": "GPT_6.1_sol", "thinking": None, "max_tokens": None,
    "max_turns": None, "temperature": None, "timeout": 1800, "retries": 2,
}
LOSS = {**DEFAULT, "timeout": 1800}
BACKWARD = {**DEFAULT, "timeout": 5400}


def get(stage: str, overrides: dict | None = None) -> dict:
    """每次读取并检查配置；失败时在发起模型调用前给出错误。"""
    names = {"default": DEFAULT, "train": TRAIN, "outline": OUTLINE,
             "rewrite": REWRITE, "evaluate": EVALUATE, "loss": LOSS,
             "backward": BACKWARD}
    if stage not in names:
        raise ValueError(f"未知配置阶段：{stage}")
    value = dict(names[stage])
    value.update(overrides or {})
    if not isinstance(value.get("model"), str) or not value["model"].strip():
        raise ValueError(f"config/model.py {stage}.model 必须为非空字符串")
    if value.get("thinking") not in (None, "enabled", "disabled"):
        raise ValueError(f"config/model.py {stage}.thinking 必须为 enabled/disabled/None")
    positive = ("max_tokens", "max_turns", "steps", "episodes_per_step", "epochs",
                "workers", "timeout", "attempts", "forward_timeout", "loss_timeout", "backward_timeout")
    for key in positive + ("group_size", "retries"):
        item = value.get(key)
        if item is not None and (type(item) is not int or item < (0 if key in ("group_size", "retries") else 1)):
            raise ValueError(f"config/model.py {stage}.{key} 数值无效")
    temperature = value.get("temperature")
    if temperature is not None and (type(temperature) not in (int, float) or not 0 <= temperature <= 2):
        raise ValueError(f"config/model.py {stage}.temperature 必须为0至2或None")
    if "language" in value and value["language"] not in ("zh", "en"):
        raise ValueError(f"config/model.py {stage}.language 必须为zh/en")
    if "review" in value and type(value["review"]) is not bool:
        raise ValueError(f"config/model.py {stage}.review 必须为布尔值")
    if "noise" in value and value["noise"] not in ("light", "heavy"):
        raise ValueError(f"config/model.py {stage}.noise 必须为light/heavy")
    return value


def save_snapshot(path, stage, api, overrides=None):
    """只归档公开参数，避免将认证信息写入结果目录。"""
    import json
    from pathlib import Path
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    result = {"stage": stage, "parameters": get(stage, overrides),
              "api": {key: getattr(api, key) for key in
                      ("provider", "api_model", "thinking", "max_tokens", "max_turns", "temperature")}}
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
