"""Run a frozen empty-vs-trained comparison using the existing forward workflow."""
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


def main():
    if os.environ.get('ANTHROPIC_BASE_URL', '').rstrip('/') != 'https://api.deepseek.com/anthropic':
        raise SystemExit('Set ANTHROPIC_BASE_URL to the DeepSeek Anthropic endpoint first.')
    if not (os.environ.get('ANTHROPIC_AUTH_TOKEN') or os.environ.get('ANTHROPIC_API_KEY')):
        raise SystemExit('Set your DeepSeek authentication in this terminal first.')
    model = 'deepseek-flash[1m]'
    run = ROOT / 'runs/compare-example-deepseek'
    source = ROOT / 'runs/demo-deepseek'
    manifest_path = run / 'config.json'
    if not manifest_path.exists():
        if run.exists():
            raise SystemExit('Incomplete comparison setup exists; inspect it before starting a new run.')
        run.mkdir(parents=True)
        (run / 'input').mkdir()
        shutil.copy2(source / 'input/example.md', run / 'input/story.md')
        for folder in memory.FOLDER_NAMES:
            (run / 'pools/empty' / folder).mkdir(parents=True, exist_ok=True)
        shutil.copytree(source / 'memory', run / 'pools/trained', ignore=shutil.ignore_patterns('.git'))
        prompts.snapshot(run / 'prompts')
        manifest = {'model': model, 'first': 1, 'last': 5,
                    'scope': 'training-material comparison, single generation per arm',
                    'hashes': {str(p.relative_to(run)): hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in run.rglob('*') if p.is_file()}}
        manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
    manifest = json.loads(manifest_path.read_text())
    for name, expected in manifest['hashes'].items():
        if hashlib.sha256((run / name).read_bytes()).hexdigest() != expected:
            raise SystemExit(f'Frozen comparison input changed: {name}')
    # New runs freeze every dependency; old runs retain their original template.
    prompt_dir = run / 'prompts'
    if not prompt_dir.is_dir():
        prompt_dir = run
    work = dataset.load(ROOT / 'data/example')
    for arm in ('empty', 'trained'):
        out = run / arm
        # Allow this arm's outputs and pool, but reject the other arm's material.
        banned = [ROOT / 'data', source, run / ('trained' if arm == 'empty' else 'empty'),
                  run / 'pools' / ('trained' if arm == 'empty' else 'empty')]
        if (out / 'completed.txt').exists() and s2_forward.is_done(out, 1, 5):
            if not s2_forward.check_closed_book(out / 'forward_reads.txt', banned):
                raise SystemExit(f'{arm}: forbidden reads detected')
            print(f'{arm}: already complete', flush=True)
            continue
        ok = s2_forward.run(work=work, out_dir=out, pool=run / 'pools' / arm,
                            first=1, last=5, model=model, retries=0,
                            story_path=run / 'input/story.md', off_limits=banned,
                            prompt_dir=prompt_dir)
        if not ok:
            raise SystemExit(f'{arm}: generation failed; inspect logs before retrying')
        (out / 'completed.txt').write_text('complete\n')
    print(f'Both arms complete: {run}', flush=True)


if __name__ == '__main__':
    main()
