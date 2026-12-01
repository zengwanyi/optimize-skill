"""Freeze held-out DOCX episodes; optionally generate cached Chinese outlines."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skilltrain import dataset, prompts
from skilltrain.workflows import s1_diffuse

BASE = ROOT / 'data/rural/test_sets'
NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
W = '{' + NS['w'] + '}'
HEADING = re.compile(r'^第\s*([0-9零〇一二两三四五六七八九十百]+)\s*集(?:\s|【|$)')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def number(text):
    if text.isdigit():
        return int(text)
    digits = dict(zip('零〇一二两三四五六七八九', [0, 0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9]))
    if '十' in text:
        a, b = text.split('十')
        return (digits[a] if a else 1) * 10 + (digits[b] if b else 0)
    return digits[text]


def extract(path):
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read('word/document.xml'))
    # These need an explicit extraction policy; never silently drop their text.
    for tag in ('tbl', 'txbxContent', 'del', 'ins', 'altChunk'):
        if root.findall('.//w:' + tag, NS):
            raise SystemExit(f'{path.name}: unsupported DOCX element {tag}')
    paragraphs = []
    for p in root.findall('./w:body/w:p', NS):
        paragraphs.append(''.join(
            (n.text or '') if n.tag == W + 't' else
            '\t' if n.tag == W + 'tab' else
            '\n' if n.tag in (W + 'br', W + 'cr') else ''
            for n in p.iter()))
    text = '\n'.join(paragraphs) + '\n'
    starts = []
    offset = 0
    for p in paragraphs:
        match = HEADING.match(p.strip())
        if match:
            starts.append((number(match[1]), offset))
        offset += len(p) + 1
    ids = [n for n, _ in starts]
    if not ids or ids != list(range(1, len(ids) + 1)):
        raise SystemExit(f'{path.name}: missing, duplicate or unordered episode headings: {ids}')
    episodes = []
    for i, (n, start) in enumerate(starts):
        end = starts[i + 1][1] if i + 1 < len(starts) else len(text)
        episodes.append((n, start, end, text[start:end]))
    assert ''.join(x[3] for x in episodes) == text[starts[0][1]:]
    return text, episodes


def frozen_write(path, data):
    if path.exists() and path.read_bytes() != data:
        raise SystemExit(f'Frozen input changed: {path}; inspect before continuing.')
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--outlines', action='store_true', help='生成缺失大纲，需要 OPENAI_API_KEY')
    args = parser.parse_args()
    training = json.loads((ROOT / 'data/rural/manifest.json').read_text())
    known = {x['title'] for x in training}
    paths = sorted(p for p in (ROOT / 'data/rural/raw').glob('*.docx') if p.stem not in known)
    if len(paths) != 2:
        raise SystemExit(f'Expected exactly two held-out DOCX files; found {len(paths)}')
    launch = json.loads((ROOT / 'data/rural/training_config_gpt.json').read_text())
    template = (ROOT / 'data/rural/prompts/diffuse_heavy.md').read_text()
    old = '这是一个训练集合，可能从原剧某集的中间开始或结束，也可能跨越自然分集。\n只总结当前集合提供的内容，不补齐前后剧情，不自行消除原文的悬念与歧义。'
    assert old in template
    template = template.replace(old, '这是一个按原稿自然分集保留的测试剧集。\n只总结当前剧集提供的内容，不补齐前后剧情，不自行消除原文的悬念与歧义。')
    outputs = {BASE / 'prompts/diffuse_heavy.md': template.encode()}
    manifest = []
    seen = set()
    # Plan and validate everything before writing any frozen inputs.
    for path in paths:
        sha = digest(path.read_bytes())
        if sha in {x['sha256'] for x in training}:
            raise SystemExit(f'Test source duplicates training: {path}')
        text, episodes = extract(path)
        work = BASE / path.stem
        outputs[work / 'source.txt'] = text.encode()
        records = []
        for n, start, end, body in episodes:
            content = f'EP {n}\n' + body
            body_hash = digest(body.encode())
            if body_hash in seen:
                raise SystemExit('Duplicate test episode detected')
            seen.add(body_hash)
            target = work / 'human' / f'ep{n:02d}.txt'
            outputs[target] = content.encode()
            records.append({'episode': n, 'source_start': start, 'source_end': end,
                            'characters': len(body), 'sha256': digest(content.encode())})
        entry = {'title': path.stem, 'source': str(path.relative_to(ROOT)), 'sha256': sha,
                 'episodes': len(episodes), 'source_text_sha256': digest(text.encode()),
                 'characters': len(text), 'preamble': text[:episodes[0][1]],
                 'split_method': 'original episode headings; no regrouping',
                 'verified_full_episode_coverage': True, 'episode_map': records}
        outputs[work / 'split_manifest.json'] = (json.dumps(entry, ensure_ascii=False, indent=2) + '\n').encode()
        manifest.append(entry)
    config = {'role': 'held_out_test_only', 'works': [str((BASE / p.stem).relative_to(ROOT)) for p in paths],
              'backend': launch['backend'], 'base_url': launch['base_url'], 'model': launch['model'],
              'noise': 'heavy', 'workers': 4, 'natural_episodes_per_work': 10,
              'prompt_sha256': digest(template.encode()),
              'training_run': launch['run_id'], 'skill_updates_allowed': False}
    if any(x['episodes'] != 10 for x in manifest):
        raise SystemExit('Expected 10 natural episodes per test work')
    outputs[BASE / 'manifest.json'] = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode()
    outputs[BASE / 'config.json'] = (json.dumps(config, ensure_ascii=False, indent=2) + '\n').encode()
    for path, data in outputs.items():
        if path.exists() and path.read_bytes() != data:
            raise SystemExit(f'Frozen input changed: {path}')
    for path, data in outputs.items():
        frozen_write(path, data)
    for entry in manifest:
        print(f"{entry['title']}: {entry['episodes']} episodes; source and coverage verified", flush=True)
    if not args.outlines:
        print('Local preparation complete. Outlines pending; rerun with --outlines and OPENAI_API_KEY.')
        return
    if not os.environ.get('OPENAI_API_KEY'):
        raise SystemExit('Set OPENAI_API_KEY in your terminal; do not save it in project files.')
    os.environ['SKILLTRAIN_BACKEND'] = 'openai'
    os.environ['OPENAI_BASE_URL'] = config['base_url']
    prompts.PROMPT_DIR = BASE / 'prompts'
    for path in config['works']:
        s1_diffuse.run(dataset.load(ROOT / path), model=config['model'], workers=config['workers'])
        dataset.load(ROOT / path).chapters(1, 10)
    hashes = {str(p.relative_to(BASE)): digest(p.read_bytes()) for p in sorted(BASE.glob('*/story.md'))}
    frozen_write(BASE / 'outline_hashes.json', (json.dumps(hashes, ensure_ascii=False, indent=2) + '\n').encode())
    print('All 20 test outlines ready. No generation, judging or skill updates have been run.')


if __name__ == '__main__':
    main()
