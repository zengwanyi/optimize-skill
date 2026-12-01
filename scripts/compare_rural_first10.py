"""Generate episodes 1–10 once per arm for two held-out rural dramas (40 scripts)."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skilltrain import dataset, memory
from skilltrain.agent import run_agent

RUN = ROOT / 'runs/compare-rural-first10-gpt-6.2-sol'
SOURCE = ROOT / 'runs/rural-gpt-6.2-sol'
TEST = ROOT / 'data/rural/test_sets'
ARMS = ('empty', 'trained')
BATCHES = ((1, 5), (6, 10))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temp.replace(path)


def input_hashes():
    return {str(p.relative_to(RUN)): sha(p)
            for folder in ('input', 'pools', 'prompts')
            for p in sorted((RUN / folder).rglob('*')) if p.is_file()}


def verify(config):
    if (config['first_episode'], config['last_episode'], config['repeats']) != (1, 10, 1):
        raise ValueError('Only episodes 1–10, one generation per arm, are supported')
    if len(config['works']) != 2 or len(set(config['works'])) != 2:
        raise ValueError('Expected exactly two different test works')
    if input_hashes() != config['hashes']:
        raise ValueError('Frozen test outlines, pool or prompt changed; refusing to resume')


def prepare(args):
    path = RUN / 'config.json'
    if path.exists():
        config = json.loads(path.read_text())
        verify(config)
        return config
    if any(p.name != '.lock' for p in RUN.iterdir()):
        raise ValueError('Incomplete setup exists; inspect before continuing')
    launch = json.loads((SOURCE / 'launch_config.json').read_text())
    for epoch in range(launch['epochs']):
        for step in range(launch['steps']):
            if not (SOURCE / f'epoch_{epoch:02d}/step_{step:02d}/backward/g01/commit.txt').exists():
                raise ValueError('Main training is incomplete')
    repairs = json.loads((SOURCE / 'supplemental_plan.json').read_text())
    for step in range(len(repairs)):
        if not (SOURCE / f"epoch_{launch['epochs']:02d}/step_{step:02d}/backward/g01/commit.txt").exists():
            raise ValueError('Supplemental training is incomplete')
    def git(*args):
        return subprocess.check_output(['git', '-C', str(SOURCE / 'memory'), *args], text=True).strip()
    if git('status', '--porcelain'):
        raise ValueError('Training pool has uncommitted changes')
    source_commit = git('rev-parse', 'HEAD')
    frozen = json.loads((TEST / 'outline_hashes.json').read_text())
    stories = {}
    for name, expected in sorted(frozen.items()):
        source = TEST / name
        if sha(source) != expected:
            raise ValueError(f'Test outline changed: {source}')
        work = dataset.load(source.parent)
        split = json.loads((work.root / 'split_manifest.json').read_text())
        references = {r['episode']: r for r in split['episode_map']}
        for n in range(1, 11):
            if sha(work.human_dir / f'ep{n:02d}.txt') != references[n]['sha256']:
                raise ValueError(f'Test reference changed: {work.name} ep{n}')
        # Freeze only the first ten chapters, even if a source later contains more.
        stories[work.name] = work.chapters(1, 10) + '\n'
    if len(stories) != 2:
        raise ValueError('Expected two test works')
    template = (ROOT / 'prompts/forward.md').read_text()
    english = '- Write everything in English. This holds wherever the story takes place, and\n  whatever language appears in the chapters below.'
    if english not in template:
        raise ValueError('Forward template changed; review the Chinese adaptation')
    template = template.replace(english, '- 所有剧本正文、对白、动作和旁白使用自然的简体中文。')
    template += '\n' + (ROOT / 'data/rural/training_policy.txt').read_text().split('每个 EP 对应')[0]
    template += '''
本次是测试剧本重建，不更新技能库。每个 Chapter 对应原稿的自然一集。
只生成本次指定的集号，整个测试范围为第1至10集；不得输出第11集或续集。
保留人物、年代、关系、金额、事实与信息揭示顺序，不凭空补写关键设定。
保留旁白、内心独白和字幕的剧情功能；不要把技能卡中的例子搬进本剧。
只用 Read 读取指定大纲、当前技能库和自身输出，用 Write 写指定剧本文件。
禁止查看原稿、其他版本和评审资料，不使用 Bash 或其他工具。
'''
    for name, story in stories.items():
        target = RUN / 'input' / f'{name}.md'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(story)
    shutil.copytree(SOURCE / 'memory', RUN / 'pools/trained', ignore=shutil.ignore_patterns('.git'))
    for folder in memory.FOLDER_NAMES:
        (RUN / 'pools/empty' / folder).mkdir(parents=True, exist_ok=True)
    (RUN / 'prompts').mkdir()
    (RUN / 'prompts/forward.md').write_text(template)
    config = {'model': (args.model or launch['model']).removesuffix('[1m]'),
              'base_url': args.base_url or launch.get('base_url'),
              'thinking': launch.get('thinking'),
              'works': list(stories), 'first_episode': 1, 'last_episode': 10, 'repeats': 1,
              'workers': 2, 'timeout': 2400, 'source_commit': source_commit,
              'skill_updates_allowed': False, 'blind_seed': 20261127, 'hashes': input_hashes()}
    if not config['base_url']:
        raise SystemExit(f'{SOURCE}/launch_config.json has no base_url; pass --base-url')
    verify(config)
    save(path, config)
    return config


def generate(config, name, arm, first, last):
    if (first, last) not in BATCHES or name not in config['works'] or arm not in ARMS:
        raise ValueError('Invalid test task; only episodes 1–5 and 6–10 are allowed')
    verify(config)
    base = RUN / 'generated' / name / arm
    out = base / f'ep{first:02d}-{last:02d}'
    marker = out / 'completed.json'
    if marker.exists():
        files = json.loads(marker.read_text())
        if not all((out / p).is_file() and sha(out / p) == h for p, h in files.items()):
            raise ValueError(f'Completed output changed: {out}')
        print(f'[skip] {name} {arm} ep{first}-{last}', flush=True)
        return
    wanted = [out / 'scripts' / f'ep{n:02d}.txt' for n in range(first, last + 1)]
    for p in wanted:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.unlink(missing_ok=True)
    pool = RUN / 'pools' / arm
    story = RUN / 'input' / f'{name}.md'
    values = dict(episode_range=f'{first}-{last}', episode_count=last-first+1, pool_dir=pool,
                  memory_headers=memory.headers(pool), story_path=story,
                  output_paths='\n'.join(f'- {p}' for p in wanted),
                  chapters=dataset.chapters_from(story, first, last))
    prompt = re.sub(r'\{\{(\w+)\}\}', lambda m: str(values[m[1]]),
                    (RUN / 'prompts/forward.md').read_text())
    print(f'[generate] {name} {arm} ep{first}-{last}', flush=True)
    rc = run_agent(role='forward', prompt=prompt, workdir=out, out_dir=out,
                   model=config['model'], timeout=config['timeout'], expect=wanted, retries=0,
                   read_roots=[pool, story, base], write_paths=wanted)
    verify(config)
    if rc != 0 or not all(p.is_file() and p.stat().st_size for p in wanted):
        raise RuntimeError(f'Generation failed; rerun to resume: {out}')
    for n, p in zip(range(first, last + 1), wanted):
        if not re.match(rf'^EP\s+0*{n}\b', p.read_text().lstrip()):
            raise ValueError(f'Invalid episode heading: {p}')
    files = wanted + [out / 'forward_reads.txt']
    save(marker, {str(p.relative_to(out)): sha(p) for p in files})
    print(f'[complete] {name} {arm} ep{first}-{last}', flush=True)


def export_blind(config):
    # Balance which arm is displayed first across all 20 pairs.
    orders = [ARMS, tuple(reversed(ARMS))] * 10
    random.Random(config['blind_seed']).shuffle(orders)
    key = {}
    for name in config['works']:
        for n in range(1, 11):
            arms = orders[len(key)]
            pair = Path(name) / f'ep{n:02d}'
            key[str(pair)] = dict(zip(('A', 'B'), arms))
            first, last = BATCHES[0 if n <= 5 else 1]
            for label, arm in zip(('A', 'B'), arms):
                source = RUN / 'generated' / name / arm / f'ep{first:02d}-{last:02d}/scripts/ep{n:02d}.txt'
                out = RUN / 'blind-review' / pair / f'{label}.txt'
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(source.read_bytes())
    save(RUN / 'blind-review-key.json', key)
    print('DONE: 40 generated episodes; 20 blind pairs exported. Scoring has not run.', flush=True)


def main():
    global RUN, SOURCE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', default='runs/rural-gpt-6.2-sol',
                        help='训练完成、待测试的 run 目录')
    parser.add_argument('--run', default='runs/compare-rural-first10-gpt-6.2-sol',
                        help='本次测试的输出目录')
    parser.add_argument('--model', default=None,
                        help='覆盖生成模型（默认取 source 的 launch 配置）')
    parser.add_argument('--base-url', default=None,
                        help='覆盖 API base URL（默认取 source 的 launch 或 resume 状态）')
    parser.add_argument('--prepare-only', action='store_true', help='冻结配置，不调用 API')
    args = parser.parse_args()
    SOURCE = ROOT / args.source
    RUN = ROOT / args.run
    RUN.mkdir(parents=True, exist_ok=True)
    with (RUN / '.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('This test is already running') from None
        config = prepare(args)
        print('Plan: 2 works × episodes 1–10 × 2 arms × once = 40 episodes (8 batches)', flush=True)
        if args.prepare_only:
            return
        if not os.environ.get('OPENAI_API_KEY'):
            raise SystemExit('Set OPENAI_API_KEY in this terminal first')
        os.environ['SKILLTRAIN_BACKEND'] = 'openai'
        os.environ['OPENAI_BASE_URL'] = config['base_url']
        os.environ['SKILLTRAIN_THINKING'] = config.get('thinking') or ''
        for first, last in BATCHES:
            with ThreadPoolExecutor(max_workers=config['workers']) as executor:
                futures = [executor.submit(generate, config, name, arm, first, last)
                           for name in config['works'] for arm in ARMS]
                failures = []
                for future in futures:
                    try:
                        future.result()
                    except Exception as error:
                        failures.append(str(error))
                if failures:
                    raise SystemExit('\n'.join(failures))
        verify(config)
        export_blind(config)


if __name__ == '__main__':
    main()
