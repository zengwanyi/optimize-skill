"""公开运行配置：直接修改本文件即可，无需设置终端环境变量。

密钥和接口地址仍填在本地 model_api.py；显式命令行参数覆盖这里的默认值。
训练共用 TRAIN 配置，避免 forward/loss/backward 各自选择不同模型。
"""
from __future__ import annotations

# 通用默认值：其他阶段通过 **DEFAULT 继承，再覆盖需要单独设置的项。
DEFAULT = {
    "model": "deepseek_flash",  # 模型选择，密钥和接口地址仍在 model_api.py
    "thinking": "enabled",     # DeepSeek 思考模式：enabled 开启，disabled 关闭
    "max_tokens": 8192,         # 单次回复 token 上限，不是目标字数
    "max_turns": 80,            # 工具任务最多交互80轮，不是训练的 steps
    "temperature": None,        # None 沿用接口默认值；当前仅 DeepSeek 传输支持
}

# OpenAI 默认参数：选择 GPT 时使用；DeepSeek 的 thinking 不控制 GPT。
OPENAI = {
    "reasoning_effort": "high", # GPT 推理强度
    "max_tokens": 16384,        # 默认回复预算，包含推理消耗
    "max_turns": 80,            # 工具任务交互轮数上限
}

# 训练：重构 → 对照原稿分析差异 → 合并反馈 → 更新同一个技能库。
TRAIN = {
    **DEFAULT,
    "max_tokens": 32768,        # 训练单次回复上限
    "steps": 4,                 # 每个 epoch 处理几段集数
    "episodes_per_step": 5,     # 每一步从每部剧取几集；默认4步覆盖20集
    "epochs": 1,                # 将这些训练集数重复学习几轮
    "group_size": 4,            # 每次技能更新合并几部作品的反馈；0表示全部
    "workers": 4,               # 同时处理的作品数
    "language": "zh",           # 剧本文字语言，当前提示词使用中文
    "forward_timeout": 2400,    # 重构阶段超时，单位秒
    "loss_timeout": 1800,       # 差异分析及反馈合并超时，单位秒
    "backward_timeout": 5400,   # 技能更新超时，单位秒
}

# 提纲：逐集生成简短提纲和事实表，不额外调用模型核查。
OUTLINE = {
    **DEFAULT,
    "thinking": "disabled",    # 提纲关闭 thinking
    "timeout": 1800,            # 单次调用超时，单位秒
    "retries": 2,               # 单次 API 调用失败后的重试次数
    "attempts": 6,              # 每次启动中，每集最多生成/修正6次
}

# 独立重构：使用已训练技能库写剧本，或生成无技能对照；不更新技能。
REWRITE = {
    **DEFAULT,
    "timeout": 2400,            # 单次重构任务超时，单位秒
    "retries": 2,               # 失败后重试次数
    "language": "zh",           # 当前模板使用中文
}

# 独立评估：匿名比较两版剧本，交换AB顺序，保存评分和理由。
EVALUATE = {
    "model": "GPT_6.1_sol",     # 评估模型，可单独切换为 DeepSeek
    "thinking": None,           # None 沿用所选提供商的默认配置
    "max_tokens": None,         # None 沿用所选提供商的默认回复预算
    "max_turns": None,          # None 沿用默认交互轮数上限
    "temperature": None,        # None 不指定采样温度
    "timeout": 1800,            # 单次评估超时，单位秒
    "retries": 2,               # 单次调用失败后的重试次数
}

# 提示词选择：填写 prompts/ 中的文件名，不带 .md；正文继续在对应文件里改。
# 同一角色在训练和独立运行时共用选择；替换模板要保留所需变量和输出结构。
PROMPTS = {
    "outline": "diffuse_heavy",         # heavy/light 生成章节；diffuse_fact 保留历史事实表协议
    "screenplay": "screenplay",         # 分集写作规范，嵌入 forward 请求
    "forward": "forward",               # 使用技能库重构
    "forward_no_skill": "forward_no_skill", # 无技能对照重构
    "loss": "loss",                     # 对照原稿分析重构差异
    "reduce": "reduce",                 # 合并多部作品的共同反馈
    "backward": "backward",             # 根据反馈更新技能卡
    "memory_policy": "memory_policy",   # 技能卡的格式和容量约束
    "evaluate": "evaluate",             # AB盲评规则及评分JSON格式
}
# 已停用的 diffuse_fact_review 不参与选择。
# diffuse_heavy/light 返回普通文本，不能直接代替 outline 所需的事实表JSON模板。


def get(stage: str, overrides: dict | None = None) -> dict:
    """每次读取并检查配置；失败时在发起模型调用前给出错误。"""
    names = {"default": DEFAULT, "train": TRAIN, "outline": OUTLINE,
             "rewrite": REWRITE, "evaluate": EVALUATE}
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
    from skilltrain import prompts
    roles = {"outline": ["outline"], "rewrite": ["forward", "forward_no_skill"], "evaluate": ["evaluate"]}
    result["prompts"] = prompts.fingerprints(roles.get(stage, []))
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
