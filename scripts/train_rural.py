"""Train the rural memory pool using the saved configuration."""
import json
import argparse
import os
from pathlib import Path
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skilltrain import prompts, rural_prompts
from skilltrain.workflows import s5_train


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default='data/rural/training_config.json')
    parser.add_argument('--run-id', help='覆盖配置中的运行 ID，用于启动新训练')
    parser.add_argument('--check-api', action='store_true', help='只验证 API 文本与工具调用，不启动训练')
    args = parser.parse_args()
    config = json.loads((ROOT / args.config).read_text())
    if args.run_id:
        config['run_id'] = args.run_id
    backend = config.get('backend', 'anthropic')
    if backend == 'openai':
        os.environ['SKILLTRAIN_BACKEND'] = 'openai'
        os.environ['OPENAI_BASE_URL'] = config['base_url']
        os.environ['SKILLTRAIN_WIRE_API'] = config.get('wire_api', 'chat/completions')
        if config.get('thinking'):
            os.environ['SKILLTRAIN_THINKING'] = config['thinking']
        else:
            os.environ.pop('SKILLTRAIN_THINKING', None)
        if not os.environ.get('OPENAI_API_KEY', '').isascii() or not os.environ.get('OPENAI_API_KEY'):
            raise SystemExit('请在当前终端设置有效的 OPENAI_API_KEY。')
    elif os.environ.get('ANTHROPIC_BASE_URL', '').rstrip('/') != 'https://api.deepseek.com/anthropic':
        raise SystemExit('请设置 ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic')
    token = os.environ.get('ANTHROPIC_AUTH_TOKEN') or os.environ.get('ANTHROPIC_API_KEY', '')
    if backend != 'openai' and (not token or not token.isascii()):
        raise SystemExit('请在当前终端设置有效的 DeepSeek API 密钥。')
    model = config['model'].removesuffix('[1m]')
    if args.check_api:
        if backend != 'openai':
            raise SystemExit('--check-api 当前仅支持 OpenAI 兼容接口')
        from skilltrain.openai_backend import request
        try:
            reply = request([{'role': 'user', 'content': 'Reply OK.'}], model, 60)
            if not reply.get('content'):
                raise RuntimeError('API returned no text')
            tool = {'type': 'function', 'function': {'name': 'ping', 'description': 'Test connectivity',
                    'parameters': {'type': 'object', 'properties': {}, 'required': []}}}
            reply = request([{'role': 'user', 'content': 'Call the ping tool once.'}], model, 60, [tool])
            if not reply.get('tool_calls'):
                raise RuntimeError('API did not return a tool call; training requires tool support')
            calls = reply['tool_calls']
            if any(call['function']['name'] != 'ping' for call in calls):
                raise RuntimeError('API returned an unexpected tool')
            history = [{'role': 'user', 'content': 'Call the ping tool once.'}, reply]
            history.extend({'role': 'tool', 'tool_call_id': call['id'], 'content': 'pong'}
                           for call in calls)
            history.append({'role': 'user', 'content': 'The tool returned pong. Reply OK without calling tools.'})
            final = request(history, model, 60, [tool])
            if not final.get('content') or final.get('tool_calls'):
                raise RuntimeError('API tool-result continuation failed')
        except Exception as error:
            raise SystemExit(str(error)) from None
        print(f'API 文本、工具调用与工具结果续接检查通过；model={model}；未启动训练。')
        return
    for key in ('ANTHROPIC_MODEL', 'ANTHROPIC_CUSTOM_MODEL_OPTION',
                'ANTHROPIC_DEFAULT_SONNET_MODEL', 'ANTHROPIC_DEFAULT_OPUS_MODEL'):
        os.environ[key] = model
    os.environ['ANTHROPIC_DEFAULT_HAIKU_MODEL'] = 'deepseek-flash'
    run = ROOT / config['runs_dir'] / config['run_id']
    prompt_dir = run / 'training_prompts'
    if not (run / 'config.json').exists():
        prompt_dir.mkdir(parents=True, exist_ok=True)
        for name in rural_prompts.NAMES:
            source = prompts.DEFAULT_PROMPT_DIR / 'api' / f'{name}.txt'
            (prompt_dir / source.name).write_bytes(source.read_bytes())
        (run / 'launch_config.json').write_text(json.dumps(dict(config, prompt_set='rural-zh'), ensure_ascii=False, indent=2))
    if (run / 'config.json').exists() and (prompt_dir / 'outline.txt').exists():
        launch_path = run / 'launch_config.json'
        launch = json.loads(launch_path.read_text()) if launch_path.exists() else {}
        if launch.get('prompt_set') != 'rural-zh':
            raise SystemExit('现有运行使用历史模板。启动中文 Prompt 训练请指定新的 --run-id。')
    if (prompt_dir / 'outline.txt').exists():
        # Historical snapshots predate the optional writer context. Do not
        # mutate their contracts while resuming an existing run.
        missing = [name for name in rural_prompts.NAMES if name != 'writer_context'
                   and not (prompt_dir / f'{name}.txt').is_file()]
        if missing:
            raise SystemExit(f'缺少中文 Prompt：{", ".join(missing)}')
    prompts.PROMPT_DIR = prompt_dir
    if backend == 'openai':
        transport = {'backend': backend, 'base_url': config['base_url'],
                     'wire_api': config.get('wire_api', 'chat/completions'), 'model': model,
                     'thinking': config.get('thinking'), 'workers': config['workers']}
        journal = run / 'transport_history.jsonl'
        prior = [json.loads(line) for line in journal.read_text().splitlines()] if journal.exists() else []
        if not prior or any(prior[-1].get(k) != v for k, v in transport.items()):
            with journal.open('a') as stream:
                stream.write(json.dumps({'time': datetime.now(timezone.utc).isoformat(),
                                         **transport}, ensure_ascii=False) + '\n')
    args = ['--runs-dir', str(ROOT / config['runs_dir']), '--run-id', config['run_id'], '--model', model]
    for work in config['works']:
        args.extend(['--work', str(ROOT / work)])
    for key in ('steps', 'episodes_per_step', 'epochs', 'workers', 'group_size',
                'forward_timeout', 'loss_timeout', 'backward_timeout'):
        args.extend(['--' + key.replace('_', '-'), str(config[key])])
    if config['no_backward']:
        args.append('--no-backward')
    if config['init_pool']:
        args.extend(['--init-pool', str(ROOT / config['init_pool'])])
    s5_train.main(args)


if __name__ == '__main__':
    main()
