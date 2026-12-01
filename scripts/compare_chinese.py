"""Frozen Chinese transfer comparison: three independent runs per arm."""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skilltrain import dataset, memory
from skilltrain.agent import run_agent
from skilltrain.workflows.s2_forward import check_closed_book, is_done

INSTRUCTION = '''
本次任务是中文短剧重建。所有剧本正文、对白、动作、旁白使用简体中文。
保留 EP n 首行和 INT./EXT. 场景标题标记。英文技能卡按其适用条件用于中文写作，不把中文写成翻译腔。
保持大纲中的人物关系、关键事件、规则条款、金额、信息揭示顺序和集末未解状态。
允许合理补充对白和可拍摄动作，不新增改变主线的事实，不借用英文示例的人物和剧情。
保留中文灵异短剧的语境与类型风格。不要为模仿电影剧本而删掉大纲规定的旁白或屏幕信息。
各集保持短剧体量，避免无剧情作用的扩写；篇幅不是质量目标。
不要查看任何原稿、评审结果、其他生成版本或其他运行目录，只使用本提示中的大纲和指定技能库。
'''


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
        (run / 'forward_template.md').write_text((ROOT / 'prompts/forward.md').read_text() + '\n' + INSTRUCTION)
        config = {'model': model, 'episodes': [1, 5], 'repeats': 3,
                  'scope': 'English skills to Chinese supernatural short drama; no skill updates',
                  'hashes': {str(p.relative_to(run)): hashlib.sha256(p.read_bytes()).hexdigest()
                             for p in run.rglob('*') if p.is_file()}}
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2))
    config = json.loads(config_path.read_text())
    for name, digest in config['hashes'].items():
        if hashlib.sha256((run / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f'Frozen input changed: {name}')
    template = (run / 'forward_template.md').read_text()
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
            scripts = out / 'scripts'
            scripts.mkdir(parents=True, exist_ok=True)
            wanted = [scripts / f'ep{n:02d}.txt' for n in range(1, 6)]
            for p in wanted:
                p.unlink(missing_ok=True)
            pool = run / 'pools' / arm
            values = dict(episode_range='1-5', episode_count=5, pool_dir=pool,
                                     memory_headers=memory.headers(pool),
                                     output_paths='\n'.join(f'- {p}' for p in wanted),
                                     story_path=run / 'input/story.md',
                                     chapters=dataset.chapters_from(run / 'input/story.md', 1, 5))
            prompt = re.sub(r'\{\{(\w+)\}\}', lambda m: str(values[m.group(1)]), template)
            print(f'Generating repeat {repeat}/3: {arm}', flush=True)
            rc = run_agent(role='forward', prompt=prompt, workdir=out, out_dir=out,
                           model=model, expect=wanted, retries=0)
            if rc != 0 or not all(p.exists() and p.stat().st_size for p in wanted) or not check_closed_book(out / 'forward_reads.txt', banned):
                raise SystemExit(f'Failed {repeat}/{arm}; inspect logs before retrying.')
            for name, digest in config['hashes'].items():
                if hashlib.sha256((run / name).read_bytes()).hexdigest() != digest:
                    raise SystemExit(f'Frozen input changed during generation: {name}')
            (out / 'completed.txt').write_text('complete\n')
    print(f'All 6 generation batches complete: {run}', flush=True)


if __name__ == '__main__':
    main()
