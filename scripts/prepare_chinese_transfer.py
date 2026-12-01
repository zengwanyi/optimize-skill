"""Freeze Chinese test episodes and generate cached Chinese story outlines."""
from pathlib import Path
import sys
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skilltrain.agent import run_text


def main():
    source = ROOT / 'data/my-work/human'
    work = ROOT / 'data/zh-transfer'
    human = work / 'human'
    human.mkdir(parents=True, exist_ok=True)
    # Check all frozen files before making any model calls.
    for n in range(1, 6):
        original = source / f'ep{n:02d}.txt'
        target = human / original.name
        if target.exists() and target.read_bytes() != original.read_bytes():
            raise SystemExit(f'Frozen input differs: {target}; do not overwrite an existing experiment.')
    for n in range(1, 6):
        target = human / f'ep{n:02d}.txt'
        if not target.exists():
            target.write_bytes((source / target.name).read_bytes())
    cache = work / '.cache/zh-heavy-v1'
    cache.mkdir(parents=True, exist_ok=True)
    chapters = []
    for n in range(1, 6):
        path = cache / f'ch{n:02d}.md'
        if not path.exists():
            prompt = f'''请把以下中文剧本压缩为简体中文故事大纲。
第一行必须是 # Chapter {n}: 中文标题。
只保留人物、关系、关键事件、因果、时间地点、已揭示的信息及本集结尾的未解状态。
保留规则条款、金额等影响剧情的事实；明确区分观众知道什么、人物知道什么。
删除具体对白措辞、动作编排、镜头设计、修辞和表演细节，以中性叙述概括。
保留闪回和交叉发生事件的关系，不补写动机、不提前揭示谜底、不修正原剧情。
保留手机交流的媒介事实，但不要复制对白。不要输出INT.、EXT.、V.O.等剧本标记。
不要读写文件或调用工具，直接返回大纲，不加解释或代码围栏。
原稿：\n{(human / f'ep{n:02d}.txt').read_text()}'''
            print(f'Generating Chinese outline {n}/5', flush=True)
            raw = cache / f'ch{n:02d}_raw.txt'
            if raw.exists():
                answer = raw.read_text()
            else:
                answer = run_text(prompt, model='deepseek-flash[1m]', retries=0)
                raw.write_text(answer)
            answer = answer.strip().lstrip('\ufeff').strip()
            if answer.startswith('```') and answer.endswith('```'):
                answer = '\n'.join(answer.splitlines()[1:-1]).strip()
            # Normalize harmless heading variations, never a wrong chapter ID.
            match = re.match(r'^#{1,6}\s*Chapter\s+(\d+)\s*[:：]\s*([^\n]+)', answer, re.I)
            if not match or int(match.group(1)) != n:
                raise SystemExit(f'Unexpected heading for chapter {n}; response saved at {raw}. Inspect before retrying.')
            answer = f'# Chapter {n}: {match.group(2)}' + answer[match.end():]
            path.write_text(answer.strip() + '\n')
        chapters.append(path.read_text().strip())
    (work / 'story.md').write_text('\n\n'.join(chapters) + '\n')
    print(f'Ready for outline review: {work / "story.md"}')


if __name__ == '__main__':
    main()
