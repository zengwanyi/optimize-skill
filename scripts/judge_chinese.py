"""Create independent blind labels per repeat and judge Chinese transfer outputs."""
from pathlib import Path
import json
import os
import random
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not os.environ.get('SKILLTRAIN_JUDGE_API_KEY'):
        raise SystemExit('Set SKILLTRAIN_JUDGE_API_KEY first.')
    run = ROOT / 'runs/compare-zh-transfer-deepseek'
    extra = '''本次是中文灵异短剧，评价自然中文，不能偏爱翻译腔或以电影写法否定短剧旁白。
特别核对大纲的金额、结算条件、守则条款、人物知情时点；日薪不等于日结。
合理具体化与新增关键事实要区分；若候选两处设定互相冲突，也需指出。
有实际呈现的手机文字信息时可评medium；语音消息可以保留语音，不强制所有屏幕信息匿名。
不要偏爱更长或更短版本，要判断是否有无效扩写、冲突升级及集末悬念。'''
    for i in range(1, 4):
        repeat = run / f'repeat_{i:02d}'
        for arm in ('empty', 'trained'):
            if not (repeat / arm / 'completed.txt').exists():
                raise SystemExit(f'Incomplete generation: {repeat / arm}')
        key_path = repeat / 'blind-review-key.json'
        if not key_path.exists():
            if (repeat / 'blind-review').exists():
                raise SystemExit('Partial blind setup exists; inspect before retrying.')
            key = {}
            for n in range(1, 6):
                folder = repeat / 'blind-review' / f'ep{n:02d}'
                folder.mkdir(parents=True)
                arms = ['empty', 'trained']
                random.SystemRandom().shuffle(arms)
                key[f'ep{n:02d}'] = {}
                for label, arm in zip(('A', 'B'), arms):
                    shutil.copy2(repeat / arm / 'scripts' / f'ep{n:02d}.txt', folder / f'{label}.txt')
                    key[f'ep{n:02d}'][label] = {'arm': arm}
            key_path.write_text(json.dumps(key, indent=2))
        (repeat / 'input').mkdir(exist_ok=True)
        target = repeat / 'input/story.md'
        source = run / 'input/story.md'
        if target.exists() and target.read_bytes() != source.read_bytes():
            raise SystemExit('Frozen judge outline differs.')
        shutil.copy2(source, target)
        env = os.environ.copy()
        env['SKILLTRAIN_JUDGE_RUN'] = str(repeat)
        env['SKILLTRAIN_JUDGE_EXTRA'] = extra
        print(f'Judging Chinese repeat {i}/3', flush=True)
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/judge_example.py')], env=env)
        if result.returncode:
            raise SystemExit('Judge stopped; see the message above. Completed judgments are preserved.')
    print('All 30 Chinese judgments complete.', flush=True)


if __name__ == '__main__':
    main()
