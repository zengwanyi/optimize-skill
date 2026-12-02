# 复制为 config/model_api.py 并填写密钥；运行参数统一编辑 config/model.py。
"""模型接口统一配置。直接修改本文件，不需要设置终端环境变量。"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from config import model as model_config

# ===== DeepSeek：====
DEEPSEEK_API_KEY = ""
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-flash"  # 仅 model="deepseek" 时使用；指定 Flash/Pro 时按名称选择
DEEPSEEK_THINKING = model_config.DEFAULT["thinking"]  # 兼容旧调用；参数编辑 config/model.py
DEEPSEEK_MAX_TOKENS = model_config.DEFAULT["max_tokens"]  # 兼容旧调用；参数编辑 config/model.py
DEEPSEEK_MAX_TURNS = model_config.DEFAULT["max_turns"]  # 兼容旧调用；参数编辑 config/model.py

# 训练循环专用；不会改变单独运行提纲、重构或评估时的配置。
TRAIN_MODEL = model_config.TRAIN["model"]  # 兼容旧调用；参数编辑 config/model.py
TRAIN_THINKING = model_config.TRAIN["thinking"]  # 兼容旧调用；参数编辑 config/model.py
TRAIN_MAX_TOKENS = model_config.TRAIN["max_tokens"]  # 兼容旧调用；参数编辑 config/model.py

# 压缩提纲专用配置；保留按 model 名称选择接口的方式。
OUTLINE_MODEL = model_config.OUTLINE["model"]  # 兼容旧调用；参数编辑 config/model.py
OUTLINE_THINKING = model_config.OUTLINE["thinking"]  # 兼容旧调用；参数编辑 config/model.py
OUTLINE_MAX_TOKENS = model_config.OUTLINE["max_tokens"]  # 兼容旧调用；参数编辑 config/model.py

# ===== GPT_6_1_SOL（OpenAI）：在 https://platform.openai.com/api-keys 创建密钥后填在这里 =====
GPT_6_1_SOL_API_KEY = ""
GPT_6_1_SOL_BASE_URL = "https://api.openai.com/v1"
GPT_6_1_SOL_MODEL = "gpt-6.1-sol"  # 按账户权限选择实际模型
GPT_6_1_SOL_REASONING_EFFORT = model_config.OPENAI["reasoning_effort"]  # 兼容旧调用；参数编辑 config/model.py
GPT_6_1_SOL_MAX_TOKENS = model_config.OPENAI["max_tokens"]  # 兼容旧调用；参数编辑 config/model.py
GPT_6_1_SOL_MAX_TURNS = model_config.OPENAI["max_turns"]  # 兼容旧调用；参数编辑 config/model.py


@dataclass(frozen=True)
class ModelAPI:
    """调用配置；打印对象时不显示密钥。"""

    provider: str
    api_key: str = field(repr=False)
    base_url: str
    api_model: str
    thinking: str  # DeepSeek: enabled/disabled；OpenAI: reasoning effort，空串表示默认
    max_tokens: int
    max_turns: int
    temperature: float | None = None  # None 保持原调用默认值；独立评估可设为 0


_ACTIVE_API: ContextVar[ModelAPI | None] = ContextVar("skilltrain_active_api", default=None)


@contextmanager
def use_model_api(api: ModelAPI):
    token = _ACTIVE_API.set(api)
    try:
        yield
    finally:
        _ACTIVE_API.reset(token)


def get_stage_api(stage: str, model: str | None = None) -> ModelAPI:
    profile = model_config.get(stage)
    api = get_model_api(profile["model"] if model is None else model)
    changes = {}
    for key in ("max_tokens", "max_turns", "temperature"):
        if profile.get(key) is not None:
            changes[key] = profile[key]
    if api.provider == "deepseek" and profile.get("thinking") is not None:
        changes["thinking"] = profile["thinking"]
    return replace(api, **changes)


def get_outline_api(model: str | None = None) -> ModelAPI:
    api = get_stage_api("outline", model)
    if api.provider != "deepseek":
        raise ValueError("压缩提纲流程使用 DeepSeek 接口")
    return api


def get_training_api(model: str | None = None) -> ModelAPI:
    return get_stage_api("train", model)


def get_model_api(model: str | None = None) -> ModelAPI:
    """用 deepseek_flash / deepseek_v4_pro / GPT_6.1_sol 选择型号，兼容旧名称。"""
    if model is None:
        active = _ACTIVE_API.get()
        if active is not None:
            return active
        model = model_config.get("default")["model"]
    if not isinstance(model, str):
        raise ValueError('model 必须是字符串，例如 model="deepseek"')
    model = model.strip().lower()

    if model in ("deepseek", "deepseek_flash", "deepseek_v4_pro", "deepseek-flash", "deepseek-v4-pro"):
        # 保留按 model 分支选择的逻辑；API 型号使用官方连字符名称。
        if model == "deepseek_flash" or model == "deepseek-flash":
            api_model = "deepseek-flash"
        elif model == "deepseek_v4_pro" or model == "deepseek-v4-pro":
            api_model = "deepseek-v4-pro"
        else:
            api_model = DEEPSEEK_MODEL
        for name, value in (("DEEPSEEK_API_KEY", DEEPSEEK_API_KEY),
                            ("DEEPSEEK_BASE_URL", DEEPSEEK_BASE_URL),
                            ("DEEPSEEK_MODEL", api_model)):
            if not isinstance(value, str):
                raise ValueError(f"model_api.py 中的 {name} 必须是字符串")
        if not DEEPSEEK_BASE_URL.strip() or not api_model.strip():
            raise ValueError("请在 model_api.py 中填写接口地址和实际模型名称")
        if DEEPSEEK_THINKING not in ("enabled", "disabled"):
            raise ValueError("model_api.py 中 DEEPSEEK_THINKING 只能是 enabled 或 disabled")
        for name, value in (("DEEPSEEK_MAX_TOKENS", DEEPSEEK_MAX_TOKENS),
                            ("DEEPSEEK_MAX_TURNS", DEEPSEEK_MAX_TURNS)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"model_api.py 中的 {name} 必须是正整数")
        api = ModelAPI(provider="deepseek", api_key=DEEPSEEK_API_KEY.strip(),
                        base_url=DEEPSEEK_BASE_URL.strip().rstrip("/"),
                        api_model=api_model.strip(), thinking=DEEPSEEK_THINKING,
                        max_tokens=DEEPSEEK_MAX_TOKENS, max_turns=DEEPSEEK_MAX_TURNS)
        active = _ACTIVE_API.get()
        return active if active and active.provider == api.provider and active.api_model == api.api_model else api

    if model in ("gpt_6.1_sol", "gpt_6_1_sol", "gpt6.1sol", "gpt-6.1-sol", "openai"):
        for name, value in (("GPT_6_1_SOL_API_KEY", GPT_6_1_SOL_API_KEY),
                            ("GPT_6_1_SOL_BASE_URL", GPT_6_1_SOL_BASE_URL),
                            ("GPT_6_1_SOL_MODEL", GPT_6_1_SOL_MODEL)):
            if not isinstance(value, str):
                raise ValueError(f"model_api.py 中的 {name} 必须是字符串")
        if not GPT_6_1_SOL_BASE_URL.strip() or not GPT_6_1_SOL_MODEL.strip():
            raise ValueError("请在 model_api.py 中填写 OpenAI 接口地址和实际模型名称")
        if GPT_6_1_SOL_REASONING_EFFORT not in ("", "none", "minimal", "low", "medium", "high", "xhigh", "max"):
            raise ValueError("GPT_6_1_SOL_REASONING_EFFORT 必须为空串或受支持的推理级别")
        for name, value in (("GPT_6_1_SOL_MAX_TOKENS", GPT_6_1_SOL_MAX_TOKENS),
                            ("GPT_6_1_SOL_MAX_TURNS", GPT_6_1_SOL_MAX_TURNS)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"model_api.py 中的 {name} 必须是正整数")
        api = ModelAPI(provider="openai", api_key=GPT_6_1_SOL_API_KEY.strip(),
                        base_url=GPT_6_1_SOL_BASE_URL.strip().rstrip("/"),
                        api_model=GPT_6_1_SOL_MODEL.strip(), thinking=GPT_6_1_SOL_REASONING_EFFORT,
                        max_tokens=GPT_6_1_SOL_MAX_TOKENS, max_turns=GPT_6_1_SOL_MAX_TURNS)
        active = _ACTIVE_API.get()
        return active if active and active.provider == api.provider and active.api_model == api.api_model else api

    raise ValueError('不支持该模型接口；请使用 deepseek_flash、deepseek_v4_pro 或 GPT_6.1_sol')


# 独立评审模型；密钥与接口地址复用对应模型配置。
JUDGE_MODEL = model_config.EVALUATE["model"]  # 兼容旧调用；参数编辑 config/model.py
