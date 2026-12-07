"""Generate cached Chinese outlines for all rural training sets."""
import json
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skilltrain import dataset, prompts
from skilltrain.workflows import s1_diffuse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--smoke', action='store_true', help='只生成第一部作品的第一个集合大纲')
    parser.add_argument('--force', action='store_true', help='使用当前固定提示词重新生成，不复用旧缓存')
    args = parser.parse_args()
    config = json.loads((ROOT / 'data/rural/training_config.json').read_text())
    if os.environ.get('ANTHROPIC_BASE_URL', '').rstrip('/') != 'https://api.deepseek.com/anthropic':
        raise SystemExit('请在启动进程中设置 ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic')
    if not os.environ.get('ANTHROPIC_AUTH_TOKEN') and not os.environ.get('ANTHROPIC_API_KEY'):
        raise SystemExit('请通过环境变量设置 DeepSeek API 密钥，不要写入项目文件。')
    # [1m] is a Claude Code context selector, not a DeepSeek API model ID.
    config['model'] = config['model'].removesuffix('[1m]')
    os.environ['ANTHROPIC_MODEL'] = config['model']
    os.environ['ANTHROPIC_CUSTOM_MODEL_OPTION'] = config['model']
    os.environ['ANTHROPIC_DEFAULT_SONNET_MODEL'] = config['model']
    os.environ['ANTHROPIC_DEFAULT_OPUS_MODEL'] = config['model']
    os.environ['ANTHROPIC_DEFAULT_HAIKU_MODEL'] = 'deepseek-flash'
    prompts.PROMPT_DIR = prompts.DEFAULT_PROMPT_DIR
    for path in config['works']:
        work = dataset.load(ROOT / path)
        s1_diffuse.run(work, noise='heavy', model=config['model'],
                       workers=1 if args.smoke else config['workers'],
                       only=[1] if args.smoke else None, force=args.force)
        if args.smoke:
            break


if __name__ == '__main__':
    main()
