"""Held-out paired generation with a private allocation key and public A/B files."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sys
import threading
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

import train_deepseek as engine

ROOT = Path(__file__).resolve().parent
EXP = ROOT / 'evaluations/heldout_ab_20261126'
PRIVATE = EXP / 'private'
PUBLIC = EXP / 'blind_materials'
RUNTIME = PRIVATE / 'runtime'
SOURCE_POOL = ROOT / 'runs/five_rounds_v2/memory'
FROZEN_POOL = PRIVATE / 'frozen_library'
PROTOCOL = EXP / '评测标准_生成前锁定.md'
KEY = PRIVATE / '勿打开_分组映射.json'
SCREENPLAY_DIR = Path(os.environ.get('SKILLTRAIN_SCREENPLAY_DIR', str(ROOT.parent)))
WORKS = (
    ('家的真谛', SCREENPLAY_DIR / '家的真谛_1-10集_S本_20260917-143416.docx'),
    ('东北婆婆，笑护全家', SCREENPLAY_DIR / '东北婆婆，笑护全家_1-10集_S本_20260930-211226.docx'),
)
LOG_LOCK = threading.Lock()


def sha(value):
    return hashlib.sha256(value.encode('utf-8') if isinstance(value, str) else value).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2) + '\n'
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(text, encoding='utf-8')
    temporary.replace(path)


def private_log(message):
    with LOG_LOCK:
        PRIVATE.mkdir(parents=True, exist_ok=True)
        with (PRIVATE / 'operation.log').open('a', encoding='utf-8') as stream:
            stream.write(datetime.now(timezone.utc).isoformat() + ' ' + str(message) + '\n')


def extract_docx(path):
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    with zipfile.ZipFile(path) as archive:
        tree = ET.fromstring(archive.read('word/document.xml'))
    if tree.findall('.//w:txbxContent', ns):
        raise ValueError('Text boxes need explicit reading-order inspection')
    paragraphs = [''.join(t.text or '' for t in p.findall('.//w:t', ns))
                  for p in tree.findall('.//w:body//w:p', ns)]
    headings = []
    for i, text in enumerate(paragraphs):
        m = re.match(r'^\s*第\s*([\d一二三四五六七八九十百零〇两]+)\s*集', text)
        if m:
            headings.append((i, engine.number(m[1])))
    if [n for _, n in headings] != list(range(1, 11)):
        raise ValueError('Each test work must contain exactly episodes 1–10')
    result = []
    for j, (start, n) in enumerate(headings):
        end = headings[j+1][0] if j+1 < len(headings) else len(paragraphs)
        text = '\n'.join(paragraphs[start:end]).strip() + '\n'
        if len(text) < 50:
            raise ValueError('Source episode unexpectedly short')
        result.append((n, text))
    return result


def library_hashes(pool):
    return {p.relative_to(pool).as_posix(): sha(p.read_bytes())
            for folder in engine.FOLDERS for p in sorted((pool / folder).glob('*.md'))}


def commitment(key):
    return sha(json.dumps(key, sort_keys=True, ensure_ascii=False))


def configure_engine():
    engine.ROOT = RUNTIME
    engine.SOURCE = ROOT.parent
    engine.RUN = PRIVATE / 'heldout_ab_20261126'
    engine.DATA = PRIVATE / 'data'
    engine.POOL = FROZEN_POOL
    engine.log = private_log
    engine.ABORT.clear()
    base = os.environ.get('EVAL_API_BASE_URL', '').rstrip('/')
    if base:
        if base != 'https://api.teamorouter.com/v1':
            raise ValueError('This experiment currently accepts only the verified TeamoRouter gateway override')
        credential = os.environ.get('EVAL_API_KEY')
        if not credential:
            raise RuntimeError('EVAL_API_KEY must be supplied to this process')
        os.environ['DEEPSEEK_API_KEY'] = credential
        engine.ENDPOINT = base + '/chat/completions'
        transport = {'provider': 'TeamoRouter', 'base_url': base, 'endpoint': engine.ENDPOINT,
                     'model': engine.MODEL, 'thinking': 'disabled', 'credential_persisted': False}
    else:
        engine.ENDPOINT = 'https://api.deepseek.com/chat/completions'
        transport = {'provider': 'DeepSeek', 'base_url': 'https://api.deepseek.com',
                     'endpoint': engine.ENDPOINT, 'model': engine.MODEL,
                     'thinking': 'disabled', 'credential_persisted': False}
    path = PRIVATE/'transport.json'
    if path.exists() and read(path) != transport and list((RUNTIME/'calls').glob('**/request.json')):
        raise ValueError('Cannot change provider after test generation has started')
    put(path, transport)


def prepare():
    EXP.mkdir(parents=True, exist_ok=True)
    PRIVATE.mkdir(parents=True, exist_ok=True)
    PUBLIC.mkdir(parents=True, exist_ok=True)
    model_head = engine.memory.head(SOURCE_POOL)
    trained = read(ROOT / 'runs/five_rounds_v2/completed.json')
    if model_head != trained['memory_commit'] or not engine.memory.is_clean(SOURCE_POOL):
        raise ValueError('Trained skill library differs from its completed checkpoint')
    training_manifest = read(ROOT / 'manifest.json')
    training_sources = {w['source_sha256'] for w in training_manifest['works']}
    training_episodes = {e['sha256'] for w in training_manifest['works'] for e in w['episodes']}
    frozen = library_hashes(SOURCE_POOL)
    manifest = {'model': engine.MODEL, 'thinking': 'disabled', 'temperature': .7,
                'max_tokens_per_request': 12000, 'batch_size': 3,
                'context_limit_tokens': 200000, 'test_only': True,
                'library_commit': model_head, 'library_hashes': frozen,
                'protocol_sha256': sha(PROTOCOL.read_bytes()), 'works': []}
    for folder in engine.FOLDERS:
        (FROZEN_POOL / folder).mkdir(parents=True, exist_ok=True)
    for relative in frozen:
        target = FROZEN_POOL / relative
        if target.exists() and sha(target.read_bytes()) != frozen[relative]:
            raise ValueError('Frozen library changed')
        shutil.copy2(SOURCE_POOL / relative, target)
    for name in ('outline.txt', 'reconstruct.txt', 'route.txt'):
        target = RUNTIME / 'prompts' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        original = ROOT / 'prompts' / name
        if target.exists() and target.read_bytes() != original.read_bytes():
            raise ValueError('Evaluation prompt snapshot differs from source; use a new experiment')
        shutil.copy2(original, target)
    configure_engine()
    for title, source in WORKS:
        source_hash = sha(source.read_bytes())
        if source_hash in training_sources:
            raise ValueError('Test source appeared in training')
        episodes = extract_docx(source)
        records = []
        for n, text in episodes:
            if sha(text) in training_episodes:
                raise ValueError('Exact test episode appeared in training')
            path = engine.ep_path(title, 'human', n)
            if path.exists() and path.read_text(encoding='utf-8') != text:
                raise ValueError('Test source changed')
            engine.write(path, text)
            records.append({'episode': n, 'sha256': sha(text), 'characters': len(text)})
        manifest['works'].append({'title': title, 'episode_count': 10,
            'source': str(source), 'source_sha256': source_hash, 'episodes': records})
    manifest['prompt_hashes'] = {p.name: sha(p.read_bytes()) for p in sorted((RUNTIME/'prompts').glob('*.txt'))}
    config = PRIVATE / 'config.json'
    if config.exists() and read(config) != manifest:
        raise ValueError('Experiment configuration changed')
    put(config, manifest)
    if not KEY.exists():
        rng = secrets.SystemRandom()
        allocations, jobs, orders = {}, [], {}
        for title, _ in WORKS:
            trained_label = rng.choice(['A', 'B'])
            allocations[title] = {trained_label: 'skills', ('B' if trained_label == 'A' else 'A'): 'empty'}
            order = ['A'] * 5 + ['B'] * 5
            rng.shuffle(order)
            orders[title] = order
            for label, condition in allocations[title].items():
                jobs.append({'id': secrets.token_hex(8), 'title': title, 'condition': condition, 'label': label})
        rng.shuffle(jobs)
        key = {'salt': secrets.token_hex(32), 'allocations': allocations, 'jobs': jobs, 'review_first': orders}
        put(KEY, key)
        put(PUBLIC/'分组承诺.json', {'sha256': commitment(key), 'method': 'salted SHA256; per-work independent randomization'})
    elif read(PUBLIC/'分组承诺.json')['sha256'] != commitment(read(KEY)):
        raise ValueError('Blind allocation commitment mismatch')
    put(EXP/'status.json', {'phase': 'prepared', 'test_works': 2, 'source_episodes': 20,
                          'planned_outputs': 4, 'generated_outputs': 0})
    print('离线准备完成：2部、20集；17张技能卡已冻结；A/B规则及评审标准已锁定。', flush=True)
    return manifest


def balance():
    base = os.environ.get('EVAL_API_BASE_URL', '').rstrip('/')
    if base:
        if base != 'https://api.teamorouter.com/v1':
            raise ValueError('Unverified gateway override')
        credential = os.environ.get('EVAL_API_KEY')
        if not credential:
            raise RuntimeError('EVAL_API_KEY is missing')
        request = urllib.request.Request(base+'/models', headers={'Authorization': 'Bearer '+credential})
        with engine.http_open(request, timeout=20) as response:
            models = json.load(response)
        ids = [row['id'] for row in models.get('data', [])]
        return {'provider': 'TeamoRouter', 'authenticated': True,
                'requested_model_available': engine.MODEL in ids}
    key = os.environ.get('DEEPSEEK_API_KEY') or (ROOT.parent/'20261120.txt').read_text(encoding='utf-8-sig').strip()
    request = urllib.request.Request('https://api.deepseek.com/user/balance', headers={'Authorization': 'Bearer ' + key})
    with engine.http_open(request, timeout=20) as response:
        result = json.load(response)
    return result


def ensure_balance():
    result = balance()
    if result.get('provider') == 'TeamoRouter':
        if not result.get('authenticated') or not result.get('requested_model_available'):
            raise RuntimeError('Verified gateway does not expose the requested model')
        return
    rows = result.get('balance_infos', [])
    if result.get('is_available') is False or not any(float(r['total_balance']) > 0 for r in rows):
        put(EXP/'status.json', {'phase': 'blocked_balance', 'source_episodes': 20,
                              'generated_outputs': 0, 'balance': rows})
        raise RuntimeError('DeepSeek余额不足；已保留离线准备，不发起生成。')


def check_frozen_library():
    config = read(PRIVATE/'config.json')
    if engine.memory.head(SOURCE_POOL) != config['library_commit']:
        raise ValueError('Training library commit changed during evaluation')
    if library_hashes(SOURCE_POOL) != config['library_hashes'] or library_hashes(FROZEN_POOL) != config['library_hashes']:
        raise ValueError('Training or frozen library content changed')


def text_metrics(text):
    turns, maximum, streak, lengths, voices = 0, 0, 0, [], 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        match = re.match(r'^([^：:]{1,30})[：:](.+)$', line) if not line.startswith(('▲', '#')) else None
        if match and not re.match(r'^\d+-\d+', line):
            turns += 1
            streak += 1
            maximum = max(maximum, streak)
            lengths.append(len(re.findall(r'[\u3400-\u9fff]', match[2])))
            voices += bool(re.search(r'V\.?O\.?|旁白', match[1], re.I))
        else:
            streak = 0
    return {'dialogue_turns': turns, 'longest_dialogue_volley': maximum,
            'mean_dialogue_han_characters': round(sum(lengths)/len(lengths), 2) if lengths else None,
            'voice_over_cues': voices, 'total_han_characters': len(re.findall(r'[\u3400-\u9fff]', text))}


def generate():
    manifest = prepare()
    ensure_balance()
    key = read(KEY)
    print('开始DeepSeek大纲提取；两种条件共用同一份冻结大纲。', flush=True)
    engine.run_parallel(engine.outline, [(w['title'], n) for w in manifest['works'] for n in range(1, 11)], workers=8)
    frozen = engine.freeze_outlines(manifest)
    pools = engine.cards(FROZEN_POOL)
    loaded = {}
    for w in manifest['works']:
        title = w['title']
        loaded[title] = engine.route(title, 1, 10, pools, PRIVATE/'routes'/title/'route.json')
        if not loaded[title]:
            raise RuntimeError('技能检索没有载入有效卡片，不能当作技能条件完成测试。')
    print('共同大纲已冻结，开始四份剧本写作；分组身份不输出到控制台。', flush=True)
    def job(item):
        work = next(w for w in manifest['works'] if w['title'] == item['title'])
        skills = loaded[item['title']] if item['condition'] == 'skills' else {}
        out = PRIVATE/'jobs'/item['id']/'heldout_eval'
        engine.forward_work(work, 1, 10, skills, out, frozen)
        return item['id']
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(job, j) for j in key['jobs']]
        for completed, future in enumerate(as_completed(futures), 1):
            future.result()
            print(f'剧本写作完成 {completed}/4。', flush=True)
    check_frozen_library()
    package_materials(manifest, frozen, key)


def package_materials(manifest=None, frozen=None, key=None):
    manifest = manifest or read(PRIVATE/'config.json')
    frozen = frozen or read(engine.RUN/'frozen_input/outlines.json')
    key = key or read(KEY)
    public_hashes, packets, metrics = {}, {}, {}
    for w in manifest['works']:
        title = w['title']
        scripts = {}
        for label in ('A', 'B'):
            item = next(j for j in key['jobs'] if j['title'] == title and j['label'] == label)
            source = PRIVATE/'jobs'/item['id']/'heldout_eval'/title/'scripts'
            scripts[label] = {n: (source/f'ep{n:03}.txt').read_text(encoding='utf-8') for n in range(1, 11)}
            text = title + '\n\n' + '\n\n'.join(scripts[label].values())
            if re.search(r'技能库|空库|训练版|对照组|实验组|loaded_skills|skill library', text, re.I):
                raise ValueError('Output contains explicit condition metadata; cannot release as blind material')
            name = f'{title}_{label}_1-10集.txt'
            engine.write(PUBLIC/name, text)
            uniform_time = datetime(2026, 11, 26, tzinfo=timezone.utc).timestamp()
            os.utime(PUBLIC/name, (uniform_time, uniform_time))
            public_hashes[name] = sha((PUBLIC/name).read_bytes())
            metrics[f'{title}_{label}'] = {str(n): text_metrics(t) for n, t in scripts[label].items()}
        packet = ['# ' + title + '：匿名逐集评审材料', '']
        for n in range(1, 11):
            packet += [f'## 第{n}集共同大纲', frozen[title][n-1]['outline'], '']
            first = key['review_first'][title][n-1]
            for label in (first, 'B' if first == 'A' else 'A'):
                packet += [f'### {label}版', scripts[label][n], '']
        packets[title] = '\n'.join(packet)
        engine.write(EXP/'review_inputs'/(title+'_匿名逐集对照.md'), packets[title])
    put(EXP/'匿名描述性统计.json', metrics)
    put(PUBLIC/'文件校验值.json', public_hashes)
    shutil.copy2(PROTOCOL, PUBLIC/PROTOCOL.name)
    package = EXP/'四份匿名剧本_AB.zip'
    with zipfile.ZipFile(package, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PUBLIC.iterdir()):
            if path.is_file():
                info = zipfile.ZipInfo(path.name, date_time=(2026,11,26,0,0,0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, path.read_bytes())
    with zipfile.ZipFile(package) as archive:
        if archive.testzip() is not None or len([n for n in archive.namelist() if n.endswith('.txt')]) != 4:
            raise ValueError('Blind package verification failed')
    put(EXP/'status.json', {'phase': 'ready_for_codex_blind_review', 'source_episodes':20,
                          'generated_outputs':4, 'generated_episodes':40,
                          'trained_library_unchanged':True, 'allocation_revealed':False})
    print('四份匿名剧本已导出；分组映射未读取到评审输入，技能库保持不变。', flush=True)


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('prepare', 'generate', 'package', 'status', 'balance'))
    args = parser.parse_args()
    if args.command == 'prepare':
        prepare()
    elif args.command == 'generate':
        try:
            generate()
        except RuntimeError as error:
            if '余额不足' in str(error):
                print(str(error), flush=True)
                raise SystemExit(2)
            raise
    elif args.command == 'package':
        configure_engine()
        package_materials()
    elif args.command == 'balance':
        print(json.dumps(balance(), ensure_ascii=False))
    else:
        print(json.dumps(read(EXP/'status.json'), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
