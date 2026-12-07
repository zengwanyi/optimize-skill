"""Train a separate Chinese skill library from the frozen five-episode work."""
from pathlib import Path
import sys
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skilltrain import prompts
from skilltrain.workflows import s5_train

def main():
    if os.environ.get('ANTHROPIC_BASE_URL', '').rstrip('/') != 'https://api.deepseek.com/anthropic':
        raise SystemExit('Set ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic in this terminal.')
    if not os.environ.get('ANTHROPIC_AUTH_TOKEN'):
        raise SystemExit('Set ANTHROPIC_AUTH_TOKEN to your DeepSeek key in this terminal.')
    run = ROOT / 'runs/zh-memory-deepseek'
    prompt_dir = run / 'training_prompts'
    if not prompt_dir.exists():
        prompt_dir.mkdir(parents=True)
        prompts.snapshot(prompt_dir)
    # Reuse these exact prompt snapshots when resuming.
    prompts.PROMPT_DIR = prompt_dir
    s5_train.main(['--work', str(ROOT / 'data/zh-transfer'),
                   '--runs-dir', str(ROOT / 'runs'), '--run-id', 'zh-memory-deepseek',
                   '--steps', '5', '--episodes-per-step', '1', '--epochs', '1',
                   '--workers', '1', '--model', 'deepseek-flash[1m]'])


if __name__ == '__main__':
    main()
