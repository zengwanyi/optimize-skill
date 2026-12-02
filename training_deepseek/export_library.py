"""Export the completed, verified card library without credentials or raw scripts."""
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parent
RUN = ROOT / 'runs/five_rounds_v2'
POOL = RUN / 'memory'


def main():
    verification = json.loads((RUN / 'verification.json').read_text(encoding='utf-8'))
    if not verification['complete']:
        raise RuntimeError('Export requires a completed and verified five-round run')
    groups = ('00_general_rules', '01_craft_elements', '02_genre_specifics')
    cards = [p for folder in groups for p in sorted((POOL / folder).glob('*.md'))]
    checkpoints = [json.loads((RUN / f'round_{i:02}/complete.json').read_text(encoding='utf-8'))
                   for i in range(1, 6)]
    rows = ['# 中文短剧技能库', '',
            '由四部剧共280集、五轮重构训练生成。模型为deepseek-v4-pro，全部请求关闭thinking。', '',
            '压缩包内memory/是技能库目录，使用说明和版本记录位于库外。使用方式：先读卡片的description判断适用性；00_general_rules全部载入，'
            '01_craft_elements和02_genre_specifics按当前故事选择。技能正文是写作建议，证据和训练记录在工作区另存。', '',
            '四部作品全部参与训练；本次未做独立留出验证，也未进行Codex剧本测评。', '',
            '| 轮次 | 更新前卡片 | 更新后卡片 | Git提交 |', '|---|---:|---:|---|']
    for checkpoint in checkpoints:
        rows.append(f'| {checkpoint["round"]} | {checkpoint["cards_before"]} | '
                    f'{checkpoint["cards_after"]} | {checkpoint["head_after"][:12]} |')
    rows += ['', '## 卡片目录', '']
    for p in cards:
        text = p.read_text(encoding='utf-8')
        description = next(line.split(':', 1)[1].strip() for line in text.splitlines() if line.startswith('description:'))
        rows.append(f'- `{p.relative_to(POOL).as_posix()}`：{description}')
    guide = '\n'.join(rows) + '\n'
    (RUN / '技能库使用说明.md').write_text(guide, encoding='utf-8')
    log = subprocess.run(['git', '-C', str(POOL), 'log', '--reverse', '--format=%h %s', '--stat'],
                         check=True, capture_output=True, encoding='utf-8').stdout
    (RUN / '技能库版本历史.txt').write_text(log, encoding='utf-8')
    package = RUN / '中文短剧技能库_五轮.zip'
    with zipfile.ZipFile(package, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('使用说明.md', guide)
        archive.writestr('版本历史.txt', log)
        for folder in groups:
            archive.writestr('memory/' + folder + '/', '')
        for p in cards:
            archive.writestr('memory/' + p.relative_to(POOL).as_posix(), p.read_text(encoding='utf-8'))
    with zipfile.ZipFile(package) as archive:
        if archive.testzip() is not None or len(archive.namelist()) != len(cards) + 5:
            raise RuntimeError('Export archive verification failed')
    print(json.dumps({'package': str(package), 'cards': len(cards), 'bytes': package.stat().st_size}, ensure_ascii=False))


if __name__ == '__main__':
    main()
