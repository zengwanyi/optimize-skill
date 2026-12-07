"""Frozen Chinese transfer comparison: three independent runs per arm."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skilltrain import dataset, memory, prompts
from skilltrain.workflows import s2_forward
from skilltrain.workflows.s2_forward import check_closed_book, is_done


def main():
    if os.environ.get('ANTHROPIC_BASE_URL', '').rstrip('/') != 'https://api.deepseek.com/anthropic':
        raise SystemExit('Configure the DeepSeek endpoint first.')
    if not (os.environ.get('ANTHROPIC_AUTH_TOKEN') or os.environ.get('ANTHROPIC_API_KEY')):
        raise SystemExit('Configure your DeepSeek key first.')
    run = ROOT / 'runs/compare-zh-transfer-deepseek'
    config_path = run / 'config.json'
    model = 'deepseek-flash[1m]'
    if not config_path.exists():
        if run.exists():
            raise SystemExit('Incomplete setup exists; inspect it before continuing.')
        (run / 'input').mkdir(parents=True)
        shutil.copy2(ROOT / 'data/zh-transfer/story.md', run / 'input/story.md')
        shutil.copytree(ROOT / 'runs/demo-deepseek/memory', run / 'pools/trained', ignore=shutil.ignore_patterns('.git'))
        for folder in memory.FOLDER_NAMES:
            (run / 'pools/empty' / folder).mkdir(parents=True, exist_ok=True)
        prompts.snapshot(run / 'prompts')
        config = {'model': model, 'episodes': [1, 5], 'repeats': 3,
                  'scope': 'English skills to Chinese supernatural short drama; no skill updates',
                  'hashes': {str(p.relative_to(run)): hashlib.sha256(p.read_bytes()).hexdigest()
                             for p in run.rglob('*') if p.is_file()}}
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2))
    config = json.loads(config_path.read_text())
    for name, digest in config['hashes'].items():
        if hashlib.sha256((run / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f'Frozen input changed: {name}')
    prompt_dir = run / 'prompts' if (run / 'prompts').is_dir() else run
    for repeat in range(1, 4):
        base = run / f'repeat_{repeat:02d}'
        arms = ('empty', 'trained') if repeat % 2 else ('trained', 'empty')
        for arm in arms:
            out = base / arm
            banned = [ROOT / 'data', ROOT / 'runs/demo-deepseek', ROOT / 'runs/compare-example-deepseek',
                      run / 'pools' / ('empty' if arm == 'trained' else 'trained')]
            banned += [run / f'repeat_{r:02d}' / a for r in range(1, 4)
                       for a in ('empty', 'trained') if (r, a) != (repeat, arm)]
            if (out / 'completed.txt').exists() and is_done(out, 1, 5):
                if not check_closed_book(out / 'forward_reads.txt', banned):
                    raise SystemExit('Forbidden reads detected')
                print(f'{repeat}/{arm}: already complete', flush=True)
                continue
            pool = run / 'pools' / arm
            print(f'Generating repeat {repeat}/3: {arm}', flush=True)
            ok = s2_forward.run(work=dataset.Work(ROOT / 'data/zh-transfer'),
                                out_dir=out, pool=pool, first=1, last=5,
                                model=model, retries=0, prompt_dir=prompt_dir,
                                story_path=run / 'input/story.md', off_limits=banned)
            if not ok or not check_closed_book(out / 'forward_reads.txt', banned):
                raise SystemExit(f'Failed {repeat}/{arm}; inspect logs before retrying.')
            for name, digest in config['hashes'].items():
                if hashlib.sha256((run / name).read_bytes()).hexdigest() != digest:
                    raise SystemExit(f'Frozen input changed during generation: {name}')
            (out / 'completed.txt').write_text('complete\n')
    print(f'All 6 generation batches complete: {run}', flush=True)


if __name__ == '__main__':
    main()
