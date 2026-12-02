# Copy this file to config/model_api.py and fill in your own credentials.
"""模型接口统一配置。直接修改本文件，不需要设置终端环境变量。"""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
DEEPSEEK_API_KEY = ''
DEEPSEEK_BASE_URL = 'https://api.deepseek.com'
DEEPSEEK_MODEL = 'deepseek-flash'
DEEPSEEK_THINKING = 'enabled'
DEEPSEEK_MAX_TOKENS = 8192
DEEPSEEK_MAX_TURNS = 80
TRAIN_MODEL = 'deepseek_flash'
TRAIN_THINKING = 'enabled'
TRAIN_MAX_TOKENS = 32768
OUTLINE_MODEL = 'deepseek_flash'
OUTLINE_THINKING = 'disabled'
OUTLINE_MAX_TOKENS = 8192
GPT_6_1_SOL_API_KEY = ''
GPT_6_1_SOL_BASE_URL = 'https://api.openai.com/v1'
GPT_6_1_SOL_MODEL = 'gpt-6.1-sol'
GPT_6_1_SOL_REASONING_EFFORT = 'high'
GPT_6_1_SOL_MAX_TOKENS = 16384
GPT_6_1_SOL_MAX_TURNS = 80

@dataclass(frozen=True)
class ModelAPI:
    """调用配置；打印对象时不显示密钥。"""
    provider: str
    api_key: str = field(repr=False)
    base_url: str
    api_model: str
    thinking: str
    max_tokens: int
    max_turns: int
    temperature: float | None = None
_ACTIVE_API: ContextVar[ModelAPI | None] = ContextVar('skilltrain_active_api', default=None)

@contextmanager
def use_model_api(api: ModelAPI):
    token = _ACTIVE_API.set(api)
    try:
        yield
    finally:
        _ACTIVE_API.reset(token)

def get_outline_api(model: str | None=None) -> ModelAPI:
    api = get_model_api(OUTLINE_MODEL if model is None else model)
    if api.provider != 'deepseek':
        raise ValueError('压缩提纲流程使用 DeepSeek 接口')
    if OUTLINE_THINKING not in ('enabled', 'disabled'):
        raise ValueError('OUTLINE_THINKING 必须为 enabled 或 disabled')
    if type(OUTLINE_MAX_TOKENS) is not int or OUTLINE_MAX_TOKENS < 1:
        raise ValueError('OUTLINE_MAX_TOKENS 必须为正整数')
    return replace(api, thinking=OUTLINE_THINKING, max_tokens=OUTLINE_MAX_TOKENS)

def get_training_api(model: str | None=None) -> ModelAPI:
    api = get_model_api(TRAIN_MODEL if model is None else model)
    if api.provider != 'deepseek':
        return api
    if TRAIN_THINKING not in ('enabled', 'disabled'):
        raise ValueError('TRAIN_THINKING 必须为 enabled 或 disabled')
    if isinstance(TRAIN_MAX_TOKENS, bool) or not isinstance(TRAIN_MAX_TOKENS, int) or TRAIN_MAX_TOKENS < 1:
        raise ValueError('TRAIN_MAX_TOKENS 必须为正整数')
    return replace(api, thinking=TRAIN_THINKING, max_tokens=TRAIN_MAX_TOKENS)

def get_model_api(model: str='deepseek_flash') -> ModelAPI:
    """用 deepseek_flash / deepseek_v4_pro / GPT_6.1_sol 选择型号，兼容旧名称。"""
    if not isinstance(model, str):
        raise ValueError('model 必须是字符串，例如 model="deepseek"')
    model = model.strip().lower()
    if model in ('deepseek', 'deepseek_flash', 'deepseek_v4_pro', 'deepseek-flash', 'deepseek-v4-pro'):
        if model == 'deepseek_flash' or model == 'deepseek-flash':
            api_model = 'deepseek-flash'
        elif model == 'deepseek_v4_pro' or model == 'deepseek-v4-pro':
            api_model = 'deepseek-v4-pro'
        else:
            api_model = DEEPSEEK_MODEL
        for (name, value) in (('DEEPSEEK_API_KEY', DEEPSEEK_API_KEY), ('DEEPSEEK_BASE_URL', DEEPSEEK_BASE_URL), ('DEEPSEEK_MODEL', api_model)):
            if not isinstance(value, str):
                raise ValueError(f'model_api.py 中的 {name} 必须是字符串')
        if not DEEPSEEK_BASE_URL.strip() or not api_model.strip():
            raise ValueError('请在 model_api.py 中填写接口地址和实际模型名称')
        if DEEPSEEK_THINKING not in ('enabled', 'disabled'):
            raise ValueError('model_api.py 中 DEEPSEEK_THINKING 只能是 enabled 或 disabled')
        for (name, value) in (('DEEPSEEK_MAX_TOKENS', DEEPSEEK_MAX_TOKENS), ('DEEPSEEK_MAX_TURNS', DEEPSEEK_MAX_TURNS)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f'model_api.py 中的 {name} 必须是正整数')
        api = ModelAPI(provider='deepseek', api_key=DEEPSEEK_API_KEY.strip(), base_url=DEEPSEEK_BASE_URL.strip().rstrip('/'), api_model=api_model.strip(), thinking=DEEPSEEK_THINKING, max_tokens=DEEPSEEK_MAX_TOKENS, max_turns=DEEPSEEK_MAX_TURNS)
        active = _ACTIVE_API.get()
        return active if active and active.provider == api.provider and (active.api_model == api.api_model) else api
    if model in ('gpt_6.1_sol', 'gpt_6_1_sol', 'gpt6.1sol', 'gpt-6.1-sol', 'openai'):
        for (name, value) in (('GPT_6_1_SOL_API_KEY', GPT_6_1_SOL_API_KEY), ('GPT_6_1_SOL_BASE_URL', GPT_6_1_SOL_BASE_URL), ('GPT_6_1_SOL_MODEL', GPT_6_1_SOL_MODEL)):
            if not isinstance(value, str):
                raise ValueError(f'model_api.py 中的 {name} 必须是字符串')
        if not GPT_6_1_SOL_BASE_URL.strip() or not GPT_6_1_SOL_MODEL.strip():
            raise ValueError('请在 model_api.py 中填写 OpenAI 接口地址和实际模型名称')
        if GPT_6_1_SOL_REASONING_EFFORT not in ('', 'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'):
            raise ValueError('GPT_6_1_SOL_REASONING_EFFORT 必须为空串或受支持的推理级别')
        for (name, value) in (('GPT_6_1_SOL_MAX_TOKENS', GPT_6_1_SOL_MAX_TOKENS), ('GPT_6_1_SOL_MAX_TURNS', GPT_6_1_SOL_MAX_TURNS)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f'model_api.py 中的 {name} 必须是正整数')
        return ModelAPI(provider='openai', api_key=GPT_6_1_SOL_API_KEY.strip(), base_url=GPT_6_1_SOL_BASE_URL.strip().rstrip('/'), api_model=GPT_6_1_SOL_MODEL.strip(), thinking=GPT_6_1_SOL_REASONING_EFFORT, max_tokens=GPT_6_1_SOL_MAX_TOKENS, max_turns=GPT_6_1_SOL_MAX_TURNS)
    raise ValueError('不支持该模型接口；请使用 deepseek_flash、deepseek_v4_pro 或 GPT_6.1_sol')


# 独立评审模型；密钥与接口地址复用对应模型配置。
JUDGE_MODEL = "GPT_6.1_sol"
