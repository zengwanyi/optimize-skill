"""Bounded, resumable Chinese screenplay Skill Training through DeepSeek HTTP."""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import difflib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent
RUN = ROOT / 'runs' / 'five_rounds_v2'
DATA = ROOT / 'data'
POOL = RUN / 'memory'
MODEL = 'deepseek-v4-pro'
ENDPOINT = 'https://api.deepseek.com/chat/completions'
FOLDERS = ('00_general_rules', '01_craft_elements', '02_genre_specifics')
TITLES = ('拆迁见人心', '寒雪照见亲情', '以爱为家', '中秋过后我们有了家')
LOCK = threading.RLock()
PRINT_LOCK = threading.Lock()
ABORT = threading.Event()
API_LOCAL = threading.local()
spec = importlib.util.spec_from_file_location(
    'upstream_memory', ROOT / 'upstream/skill-training-main/skilltrain/memory.py')
memory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(memory)


def log(msg):
    with PRINT_LOCK:
        line = datetime.now(timezone(timedelta(hours=8))).strftime('%H:%M:%S') + ' ' + msg
        print(line, flush=True)
        RUN.mkdir(parents=True, exist_ok=True)
        with (RUN / 'progress.log').open('a', encoding='utf-8') as stream:
            stream.write(line + '\n')


def digest(data):
    if isinstance(data, str):
        data = data.encode('utf-8')
    return hashlib.sha256(data).hexdigest()


def read_json(p):
    return json.loads(p.read_text(encoding='utf-8'))


def write(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    tmp.replace(p)


def write_json(p, obj):
    write(p, json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def prompt_dir():
    """Use the shared set in this repo, or local copies in a standalone export."""
    shared = ROOT.parent / 'prompts/short_drama/api'
    return shared if shared.is_dir() else ROOT / 'prompts'


def prompt(name):
    folder = prompt_dir()
    text = (folder / (name + '.txt')).read_text(encoding='utf-8')
    context = folder / 'writer_context.txt'
    if name == 'reconstruct' and context.is_file():
        text += '\n\n' + context.read_text(encoding='utf-8')
    return text


def http_open(request, timeout):
    # Only DeepSeek requests bypass the local system proxy; no OS setting changes.
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout)


def number(text):
    if text.isdigit():
        return int(text)
    values = dict(zip('零〇一二三四五六七八九两', (0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 2)))
    total, current = 0, 0
    for c in text:
        if c in '十百':
            total += (current or 1) * (10 if c == '十' else 100)
            current = 0
        else:
            current = values[c]
    return total + current


def ranges(count):
    q, remainder = divmod(count, 5)
    first, result = 1, []
    for i in range(5):
        last = first + q + (i < remainder) - 1
        result.append([first, last])
        first = last + 1
    return result


def prepare():
    DATA.mkdir(parents=True, exist_ok=True)
    manifest = {'model': MODEL, 'thinking': {'type': 'disabled'}, 'rounds': 5,
                'epochs': 1, 'schedule': 'four works, one frozen pool per round',
                'works': []}
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    for title in TITLES:
        matches = list(SOURCE.glob(title + '_*.docx'))
        if len(matches) != 1:
            raise ValueError(f'{title}: expected one DOCX, got {len(matches)}')
        file = matches[0]
        with zipfile.ZipFile(file) as z:
            tree = ET.fromstring(z.read('word/document.xml'))
        if tree.findall('.//w:txbxContent', ns):
            raise ValueError('Text boxes require separate ordering inspection')
        paras = [''.join(t.text or '' for t in p.findall('.//w:t', ns))
                 for p in tree.findall('.//w:body//w:p', ns)]
        headings = []
        for i, text in enumerate(paras):
            match = re.match(r'^\s*第\s*([\d一二三四五六七八九十百零〇两]+)\s*集', text)
            if match:
                headings.append((i, number(match[1])))
        ids = [n for _, n in headings]
        if ids != list(range(1, len(ids) + 1)):
            raise ValueError(f'Noncontiguous/duplicate episode headings in {title}: {ids}')
        episodes = []
        for j, (start, n) in enumerate(headings):
            end = headings[j + 1][0] if j + 1 < len(headings) else len(paras)
            text = '\n'.join(paras[start:end]).strip() + '\n'
            if len(text) < 100:
                raise ValueError(f'Unexpected short source: {title} {n}')
            dest = DATA / title / 'human' / f'ep{n:03}.txt'
            if dest.exists() and dest.read_text(encoding='utf-8') != text:
                raise ValueError(f'Source changed: {dest}')
            write(dest, text)
            episodes.append({'episode': n, 'chars': len(text), 'sha256': digest(text),
                             'source_paragraph_start': start,
                             'source_paragraph_end_exclusive': end})
        work = {'title': title, 'source': file.name, 'source_sha256': digest(file.read_bytes()),
                'episode_count': len(ids), 'ranges': ranges(len(ids)), 'episodes': episodes}
        manifest['works'].append(work)
        write_json(DATA / title / 'manifest.json', work)
        log(f'prepared {title}: {len(ids)} episodes, {work["ranges"]}')
    config = {**manifest, 'prompt_hashes': {p.name: digest(p.read_bytes())
              for p in sorted(prompt_dir().glob('*.txt'))},
              'upstream_zip_sha256': digest((SOURCE / 'skill-training-main.zip').read_bytes()),
              'pipeline_version': 2, 'outline_workers': 8, 'work_workers': 4,
              'reconstruction_batch_size': 3, 'update_limit_cards': None,
              'held_out': False, 'codex_evaluation': False,
              'order': 'prepare,diffuse_all,freeze,(forward,loss,reduce,backward)x5'}
    config_path = RUN / 'config.json'
    if config_path.exists() and read_json(config_path) != config:
        raise ValueError('Configuration changed; use a new run instead of resuming')
    write_json(config_path, config)
    write_json(ROOT / 'manifest.json', manifest)
    return manifest


def api(stage, label, system, user, *, max_tokens=4000, json_mode=False, history=None):
    """Cache exactly matched requests; keep auth out of all disk artifacts."""
    body = {'model': MODEL, 'thinking': {'type': 'disabled'}, 'temperature': 0.7
            if stage == 'reconstruct' else 0.2,
            'messages': (history if history is not None else [{'role': 'system', 'content': system}])
                        + [{'role': 'user', 'content': user}],
            'max_tokens': max_tokens, 'stream': False}
    if json_mode:
        body['response_format'] = {'type': 'json_object'}
    encoded = json.dumps(body, ensure_ascii=False).encode('utf-8')
    request_hash = digest(encoded)
    call_dir = ROOT / 'calls' / stage / label / request_hash[:16]
    API_LOCAL.last = {'stage': stage, 'label': label, 'request_sha256': request_hash,
                      'call_dir': str(call_dir.relative_to(ROOT))}
    write_json(RUN / 'call_refs' / (request_hash + '.json'), API_LOCAL.last)
    result_path = call_dir / 'result.json'
    if result_path.exists():
        saved = read_json(result_path)
        if saved['request_sha256'] != request_hash:
            raise ValueError('Cache hash collision')
        return saved['text']
    write_json(call_dir / 'request.json', body)
    key = os.environ.get('DEEPSEEK_API_KEY')
    if not key:
        key = (SOURCE / '20261120.txt').read_text(encoding='utf-8-sig').strip()
    if not key or '\n' in key:
        raise ValueError('Missing or malformed API credential')
    for attempt in range(3):
        if ABORT.is_set():
            raise RuntimeError('Run stopped after another request failed; completed outputs retained')
        started = time.time()
        request = urllib.request.Request(ENDPOINT, data=encoded, method='POST',
                    headers={'Authorization': 'Bearer ' + key,
                             'Content-Type': 'application/json'})
        try:
            with http_open(request, timeout=600) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            write_json(call_dir / f'error_{attempt}.json', {'type': 'HTTPError',
                       'http_status': exc.code, 'elapsed': round(time.time() - started, 2)})
            if exc.code in (400, 401, 402, 403, 404) or attempt == 2:
                ABORT.set()
                raise RuntimeError(f'DeepSeek HTTP {exc.code} at {stage}/{label}') from None
            time.sleep(3 * (attempt + 1))
            continue
        except (TimeoutError, OSError, ValueError) as exc:
            write_json(call_dir / f'error_{attempt}.json', {'type': type(exc).__name__,
                       'reason': str(getattr(exc, 'reason', exc))[:350],
                       'elapsed': round(time.time() - started, 2)})
            if attempt == 2:
                ABORT.set()
                raise RuntimeError(f'Connection failure at {stage}/{label}: {type(exc).__name__}') from None
            time.sleep(3 * (attempt + 1))
            continue
        write_json(call_dir / f'response_{attempt}.json', data)
        message = data['choices'][0]['message']
        text = (message.get('content') or '').strip()
        usage = data.get('usage', {})
        meta = {'stage': stage, 'label': label, 'attempt': attempt,
                'run_id': RUN.name,
                'transport': 'direct_https_no_system_proxy',
                'request_sha256': request_hash, 'model': data.get('model'),
                'id': data.get('id'), 'usage': usage,
                'thinking_disabled_requested': True,
                'reasoning_content_empty': not bool(message.get('reasoning_content')),
                'elapsed_seconds': round(time.time() - started, 2),
                'finish_reason': data['choices'][0].get('finish_reason'),
                'utc': datetime.now(timezone.utc).isoformat()}
        write_json(call_dir / f'meta_{attempt}.json', meta)
        if not meta['reasoning_content_empty']:
            raise RuntimeError('Thinking output received despite disabled flag')
        if not text or meta['finish_reason'] not in ('stop',):
            raise RuntimeError(f'Incomplete output: {stage}/{label}, reason={meta["finish_reason"]}')
        if json_mode:
            json.loads(text)
        write_json(result_path, {'request_sha256': request_hash, 'text': text})
        log(f'{stage} {label}: {len(text)} chars, {meta["elapsed_seconds"]}s')
        return text
    raise RuntimeError('Unreachable request state')


def smoke():
    result = api('smoke', 'connection', '请按用户要求直接回答。',
                 '只输出OK，不要其他内容。', max_tokens=16)
    if result.strip().upper() != 'OK':
        raise ValueError('Unexpected smoke reply')
    log('Smoke passed: deepseek-v4-pro, thinking explicitly disabled, no reasoning output')


def ep_path(title, kind, n):
    return DATA / title / kind / f'ep{n:03}.txt'


def dialogue_quotes(text, source=None):
    """Quoted factual labels survive corruption; quoted spoken lines do not."""
    found = []
    dialogue_lines = []
    if source:
        for line in source.splitlines():
            if re.match(r'^[\w\u4e00-\u9fff]{1,15}(?:[（(][^）)]*[）)])?[：:]', line) and not line.startswith(
                ('镜头语言', '出场人物', '场景段', '动作段', '对话段', '蒙太奇段', '过渡段')):
                dialogue_lines.append(line)
    for match in re.finditer(r'[“「『"]([^”」』"\n]+)[”」』"]', text):
        prefix = text[max(0, match.start() - 16):match.start()]
        suffix = text[match.end():match.end() + 8]
        factual_label = (len(match[1]) <= 30 and re.search(
            r'(显示|备注|标注|标为|标有|印有|刻有|刻着|写着|名为|名叫|称为|称作|叫作|绰号|字样|标签|称号|标识|来电名称|名称|编号|代号|题为|标题)[^。！？；]{0,6}$', prefix))
        if source and match[1] in source and not any(match[1] in line for line in dialogue_lines):
            factual_label = True
        if len(match[1]) <= 12 and re.match(r'(称呼|一词|字样|这个称呼|的称呼|的字样|标记)', suffix):
            factual_label = True
        if len(match[1]) == 1 and suffix.startswith('字') and re.search(
                r'名字|取名|定名|起名|姓名|字辈', text[max(0, match.start()-35):match.end()+12]):
            factual_label = True
        if not factual_label:
            found.append(match[1])
    return found


def paraphrase_dialogue_spans(text, source, title, n):
    for attempt in range(2):
        invalid = list(dict.fromkeys(dialogue_quotes(text, source)))
        if not invalid:
            return text
        system = ('你负责剧本加噪大纲的局部修复。把指定的原句对白改为间接叙述的意图或事实，'
                  '去掉原句的口语、金句和回击措辞，保留剧情意义。不要只删引号，不添加新事实。'
                  '即使台词本身是剧情焦点，也必须描述其含义而不能照抄台词。'
                  '只返回JSON：{"replacements":[{"original":"指定原句","paraphrase":"不带引号的间接叙述短语"}]}。'
                  '每个original必须逐字对应输入，paraphrase不能包含原句，不得带引号。')
        raw = api('outline_span_repair', f'{title}/ep{n:03}/candidate_{attempt}', system,
                  json.dumps({'outline': text, 'quoted_dialogue_to_remove': invalid}, ensure_ascii=False),
                  max_tokens=2000, json_mode=True)
        replacements = json.loads(raw)['replacements']
        if {r['original'] for r in replacements} != set(invalid):
            continue
        for row in replacements:
            old, new = row['original'], row['paraphrase'].strip()
            if not new or old in new or re.search('[“”「」『』"]', new):
                continue
            text = re.sub(r'[“「『"]' + re.escape(old) + r'[”」』"]', lambda m: new, text)
    if dialogue_quotes(text, source):
        raise ValueError(f'Outline dialogue span repair failed: {title} {n}')
    return text


def cached_outline_matches(title, n, text):
    for stage in ('outline', 'outline_repair'):
        base = ROOT / 'calls' / stage / title / f'ep{n:03}'
        for result in base.glob('**/result.json'):
            if read_json(result)['text'].strip() != text.strip():
                continue
            request = read_json(result.parent / 'request.json')
            if request.get('model') == MODEL and request['messages'][0]['content'] == prompt('outline'):
                ref = {'stage': stage, 'label': f'{title}/ep{n:03}',
                       'request_sha256': read_json(result)['request_sha256'],
                       'call_dir': str(result.parent.relative_to(ROOT))}
                write_json(RUN / 'call_refs' / (ref['request_sha256'] + '.json'), ref)
                return True
    return False


def outline(title, n):
    path = ep_path(title, 'outline', n)
    original = ep_path(title, 'human', n).read_text(encoding='utf-8')
    target_min = max(80, min(360, round(len(original) * .18)))
    target_max = max(target_min + 80, min(650, round(len(original) * .35)))
    template = prompt('outline')
    if '{{screenplay}}' in template:
        values = {'episode_number': n, 'screenplay': original}
        missing = set(re.findall(r'\{\{(\w+)\}\}', template)) - set(values)
        if missing:
            raise ValueError(f'Unknown outline inputs: {sorted(missing)}')
        user = re.sub(r'\{\{(\w+)\}\}', lambda match: str(values[match[1]]), template)
        raw = api('outline', f'{title}/ep{n:03}', '按用户给定的提示词处理原稿。', user, max_tokens=8192)
        heading = re.match(r'^# Chapter (\d+)\s*:[^\n]*\n+', raw.strip())
        if not heading or int(heading[1]) != n:
            raise ValueError(f'Outline has incorrect chapter heading: {title} {n}')
        text = raw.strip()[heading.end():].strip()
    else:
        text = api('outline', f'{title}/ep{n:03}', template,
                   f'作品：{title}\n集号：{n}\n本集大纲目标约{target_min}至{target_max}汉字，优先保全必要事件。\n\n待处理原稿：\n{original}', max_tokens=1800)
    if path.exists():
        existing = path.read_text(encoding='utf-8').strip()
        meta_path = DATA / title / 'outline_meta' / f'ep{n:03}.json'
        meta = read_json(meta_path) if meta_path.exists() else {}
        metadata_matches = (meta.get('source_sha256') == digest(original)
                            and meta.get('outline_sha256') == digest(existing + '\n')
                            and meta.get('prompt_sha256') == digest(prompt('outline'))
                            and meta.get('model') == MODEL)
        if metadata_matches or cached_outline_matches(title, n, existing):
            text = existing
    # The facts-first outline prompt may preserve essential source quotations.
    # Do not rewrite them out of context or reject an otherwise valid outline.
    if len(text) < max(25, min(50, len(original) // 10)) or len(text) > 1100:
        raise ValueError(f'Outline length requires inspection: {title} {n}: {len(text)}')
    if re.search(r'^(?:镜头语言|出场人物|▲|\d+-\d+\s)', text, re.M):
        raise ValueError(f'Outline retained screenplay formatting: {title} {n}')
    write(path, text + '\n')
    write_json(DATA / title / 'outline_meta' / f'ep{n:03}.json', {
        'model': MODEL, 'source_sha256': digest(original),
        'prompt_sha256': digest(prompt('outline')), 'outline_sha256': digest(text + '\n'),
        'thinking': 'disabled', 'quoted_dialogue_check': 'not_applied_facts_first'})
    return text


def freeze_outlines(manifest):
    all_outlines = {}
    for work in manifest['works']:
        title = work['title']
        all_outlines[title] = []
        for n in range(1, work['episode_count'] + 1):
            path = ep_path(title, 'outline', n)
            text = path.read_text(encoding='utf-8')
            meta = read_json(DATA / title / 'outline_meta' / f'ep{n:03}.json')
            if meta['outline_sha256'] != digest(text) or meta['source_sha256'] != digest(ep_path(title, 'human', n).read_text(encoding='utf-8')):
                raise ValueError(f'Outline provenance mismatch: {title} {n}')
            all_outlines[title].append({'episode': n, 'outline': text.strip()})
        story = '# ' + title + '\n\n' + '\n\n'.join(
            f'## 第{e["episode"]}集\n\n{e["outline"]}' for e in all_outlines[title]) + '\n'
        path = RUN / 'frozen_input' / (title + '.md')
        if path.exists() and path.read_text(encoding='utf-8') != story:
            raise ValueError('Frozen story changed; use a new run')
        write(path, story)
        write(DATA / title / 'story.md', story)
    destination = RUN / 'frozen_input/outlines.json'
    if destination.exists() and read_json(destination) != all_outlines:
        raise ValueError('Frozen outlines changed; use a new run')
    write_json(destination, all_outlines)
    write_json(RUN / 'frozen_input/hashes.json', {t: digest(json.dumps(v, ensure_ascii=False))
                                               for t, v in all_outlines.items()})
    return all_outlines


def diffuse_all(manifest):
    if (RUN / 'frozen_input/outlines.json').exists():
        return freeze_outlines(manifest)
    log('diffuse: complete all 280 outlines before any reconstruction; concurrency=8')
    tasks = [(w['title'], n) for w in manifest['works'] for n in range(1, w['episode_count'] + 1)]
    run_parallel(outline, tasks, workers=8)
    result = freeze_outlines(manifest)
    log('diffuse COMPLETE: all 280 outlines frozen')
    return result


def cards(pool):
    return {p.relative_to(pool).as_posix(): p.read_text(encoding='utf-8')
            for folder in FOLDERS for p in sorted((pool / folder).glob('*.md'))}


def snapshot(target):
    for folder in FOLDERS:
        (target / folder).mkdir(parents=True, exist_ok=True)
    current = cards(POOL)
    if cards(target) and cards(target) != current:
        raise ValueError(f'Snapshot mismatch: {target}')
    for path, content in current.items():
        write(target / path, content)
    write_json(target.parent / (target.name + '_hashes.json'),
               {name: digest(text) for name, text in current.items()})
    return current


def route(title, first, last, available, out):
    from skill_routing import make_catalog, resolve_selection
    catalog = make_catalog(available, memory.parse_entry)
    if not available:
        loaded, trace = resolve_selection({'selected_ids': [], 'reason': '空技能库，不检索。'}, available, catalog)
        write_json(out, trace)
        return loaded
    summaries = '\n\n'.join(f'第{n}集：{ep_path(title,"outline",n).read_text(encoding="utf-8")}'
                              for n in range(first, last + 1))
    base_user = {'work': title, 'catalog': catalog, 'outlines': summaries}
    failures = []
    for attempt in range(3):
        user = dict(base_user)
        if failures:
            user['previous_selection_error'] = failures[-1]['error']
        text = api('route_ids_v3', f'{out.parent.parent.name}/{title}/candidate_{attempt}', prompt('route_ids_v3'),
                   json.dumps(user, ensure_ascii=False), max_tokens=4000, json_mode=True)
        try:
            loaded, trace = resolve_selection(json.loads(text), available, catalog)
        except (ValueError, KeyError, TypeError) as exc:
            failures.append({'attempt': attempt, 'error': str(exc)})
            write_json(out.with_name(out.stem + '_validation_attempts.json'), failures)
            continue
        trace['successful_attempt'] = attempt
        trace['prior_validation_failures'] = failures
        write_json(out, trace)
        return loaded
    raise ValueError(f'Routing failed after three validated attempts: {title}: {failures[-1]["error"]}')


def validate_scripts(value, expected):
    rows = value['episodes']
    if not isinstance(rows, list):
        raise ValueError('episodes must be an array')
    normalized = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Each episode must be an object')
        if 'number' in row or 'text' in row:
            n, text = row['number'], row['text']
            if 'episode' in row or 'script' in row:
                raise ValueError('Do not mix writer response schemas')
        else:
            n, text = row['episode'], row['script']
        if type(n) is not int or not isinstance(text, str):
            raise ValueError('Episode number must be integer and text must be string')
        normalized.append({'episode': n, 'script': text})
    rows = normalized
    if [r['episode'] for r in rows] != expected:
        raise ValueError(f'Expected episodes in order: {expected}')
    for row in rows:
        text = row['script'].strip()
        if not re.match(rf'^第\s*0*{row["episode"]}\s*集', text) or len(text) < 80:
            raise ValueError(f'Incomplete or incorrectly numbered script: {row["episode"]}')
    return rows


def forward_work(work, first, last, loaded, out, frozen):
    title = work['title']
    initial = {'work': title, 'round': out.name, 'episode_range': [first, last],
               'frozen_story_outlines': frozen[title],
               'loaded_skills': [{'path': p, 'content': t} for p, t in loaded.items()]}
    history = [{'role': 'system', 'content': prompt('reconstruct')},
               {'role': 'user', 'content': json.dumps(initial, ensure_ascii=False)}]
    prior_ids = []
    for start in range(first, last + 1, 3):
        expected = list(range(start, min(last, start + 2) + 1))
        batch_path = out / title / 'writer_batches' / f'ep{start:03}-{expected[-1]:03}.json'
        base_user = {'episodes': expected, 'instruction': '按集号顺序重构这些集，episodes中每集只用number和text字段。text为完整纯文本剧本，以第X集开头，不合并、不挪用其他集情节。'}
        error = ''
        if batch_path.exists():
            saved = read_json(batch_path)
            user_text, raw, request_ref = saved['user_text'], saved['raw_reply'], saved['request']
            history_sha = digest(json.dumps(history, ensure_ascii=False))
            if saved['history_sha256'] != history_sha:
                raise ValueError(f'Writer history changed: {batch_path}')
            rows = validate_scripts(json.loads(raw), expected)
        else:
            for attempt in range(3):
                user = dict(base_user)
                if error:
                    user['previous_validation_error'] = error
                user_text = json.dumps(user, ensure_ascii=False)
                raw = api('reconstruct', f'{RUN.name}/{out.name}/{title}/ep{start:03}-{expected[-1]:03}/candidate_{attempt}',
                          prompt('reconstruct'), user_text, max_tokens=12000,
                          json_mode=True, history=history)
                request_ref = dict(API_LOCAL.last)
                try:
                    rows = validate_scripts(json.loads(raw), expected)
                    break
                except (ValueError, KeyError, TypeError) as exc:
                    error = str(exc)
            else:
                raise ValueError(f'Writer validation failed: {title} {expected}: {error}')
            history_sha = digest(json.dumps(history, ensure_ascii=False))
            write_json(batch_path, {'episodes': expected, 'history_sha256': history_sha,
                'user_text': user_text, 'raw_reply': raw, 'request': request_ref})
        for row in rows:
            n, text = row['episode'], row['script'].strip() + '\n'
            path = out / title / 'scripts' / f'ep{n:03}.txt'
            if path.exists() and path.read_text(encoding='utf-8') != text:
                raise ValueError(f'Completed script was modified: {path}')
            write(path, text)
            write_json(out / title / 'reads' / f'ep{n:03}.json', {
                'episode': n, 'loaded_skills': [{'path': p, 'sha256': digest(t)} for p, t in loaded.items()],
                'original_in_writer_input': False, 'loss_in_writer_input': False,
                'writer_has_file_tools': False, 'request': request_ref,
                'prior_reconstructed_episodes_in_context': list(prior_ids),
                'history_sha256': history_sha, 'script_sha256': digest(text)})
        history.extend([{'role': 'user', 'content': user_text}, {'role': 'assistant', 'content': raw}])
        prior_ids.extend(expected)
        log(f'forward {out.name}/{title}: episodes {start}-{expected[-1]} ready ({len(prior_ids)}/{last-first+1})')
    write_json(out / title / 'forward_complete.json', {'first': first, 'last': last,
        'episodes': prior_ids, 'context_policy': 'frozen outlines, selected skills, current-round own scripts only'})
    return title


def compact(text):
    return re.sub(r'\s+', '', text)


def validate_comparison(value, expected, references, generated):
    rows = value['episodes']
    if [r['episode'] for r in rows] != expected:
        raise ValueError(f'Comparison must cover every episode in order: {expected}')
    errors = []
    for row in rows:
        n = row['episode']
        findings = row.get('findings', [])
        if not (findings or row.get('constraint_issues') or row.get('positives')):
            errors.append(f'No substantive feedback for episode {n}')
        for finding in findings:
            if not finding.get('analysis') or not finding.get('boundary'):
                errors.append(f'Finding lacks analysis/boundary: episode {n}')
            if not (finding.get('human_quote') or finding.get('model_quote')):
                errors.append(f'Finding has no quoted evidence: episode {n}')
            for field, source in [('human_quote', references[n]), ('model_quote', generated[n])]:
                quote = finding.get(field, '')
                if quote and compact(quote) not in compact(source):
                    errors.append(f'Episode {n}: {field} not found verbatim: {quote[:80]}')
    if errors:
        raise ValueError('\n'.join(errors))
    return rows


def quote_choices(quote, source, limit=6):
    """Retrieve literal source spans; the critic selects evidence, not invented text."""
    lines = [line for line in source.splitlines() if line.strip()]
    def normalized(text):
        return compact(re.sub(r'[（(][^）)]*[）)]', '', text)).lstrip('▲')
    query = normalized(quote)
    scored, seen = [], set()
    for start in range(len(lines)):
        for width in (1, 2, 3):
            text = '\n'.join(lines[start:start + width])
            if not text or text in seen or len(text) > 1000:
                continue
            seen.add(text)
            score = difflib.SequenceMatcher(None, query, normalized(text), autojunk=False).ratio()
            scored.append((score, -len(text), text))
    scored.sort(reverse=True)
    return [{'id': i, 'text': row[2]} for i, row in enumerate(scored[:limit])]


def repair_comparison_quotes(value, expected, references, generated, title, out):
    value = json.loads(json.dumps(value, ensure_ascii=False))
    for attempt in range(2):
        jobs, locations = [], {}
        for row_index, row in enumerate(value['episodes']):
            n = row['episode']
            for finding_index, finding in enumerate(row.get('findings', [])):
                choices = {}
                for field, source in [('human_quote', references[n]), ('model_quote', generated[n])]:
                    quote = finding.get(field, '')
                    if quote and compact(quote) not in compact(source):
                        choices[field] = quote_choices(quote, source)
                if choices:
                    job_id = f'ep{n}-finding{finding_index}'
                    jobs.append({'job_id': job_id, 'episode': n, 'finding': finding,
                                 'choices': choices})
                    locations[job_id] = (row_index, finding_index, choices)
        if not jobs:
            validate_comparison(value, expected, references, generated)
            return value
        system = ('你负责核对Skill Training差异报告的证据。报告中的部分引文不是逐字原文，'
                  '常见原因包括省略人物括注、合并台词分行、改写措辞或错认发言者。'
                  '每个job提供原分析和可用的原文片段。你必须检查片段是否支持分析，再从choices中选择原文片段ID；'
                  '不能自己写新引文。selections必须为choices中的每一个字段分别给出一个整数ID；不存在的字段不要加入。'
                  '如果现有片段只支持更窄结论，应同步修正analysis和boundary。'
                  '没有片段支持该观察时，drop=true并说明原因，不要勉强选择。'
                  '不能把版式、括注差别本身当写作技巧。只输出JSON：'
                  '{"repairs":[{"job_id":"ep1-finding0","selections":{"human_quote":0,"model_quote":2},'
                  '"analysis":"核对后的完整分析","boundary":"适用条件与例外",'
                  '"drop":false,"reason":"为什么所选原文支持结论"}]}。每个job都须有且只有一个结果。')
        raw = api('quote_repair', f'{RUN.name}/{out.name}/{title}/candidate_{attempt}',
                  system, json.dumps({'work': title, 'jobs': jobs}, ensure_ascii=False),
                  max_tokens=14000, json_mode=True)
        answer = json.loads(raw)
        replies = answer.get('repairs', [])
        if {r.get('job_id') for r in replies} != set(locations) or len(replies) != len(locations):
            write_json(out / title / 'quote_repairs' / f'candidate_{attempt}.json',
                       {'jobs': jobs, 'response': answer, 'accepted': False})
            continue
        drops, applied = {}, []
        for reply in replies:
            row_index, finding_index, choices = locations[reply['job_id']]
            if reply.get('drop') is True and reply.get('reason'):
                drops.setdefault(row_index, set()).add(finding_index)
                applied.append({'job_id': reply['job_id'], 'dropped': True, 'reason': reply['reason']})
                continue
            selected = {}
            for field, options in choices.items():
                choice = reply.get('selections', {}).get(field)
                if type(choice) is not int or not 0 <= choice < len(options):
                    continue
                selected[field] = options[choice]['text']
            if selected and reply.get('analysis') and reply.get('boundary'):
                finding = value['episodes'][row_index]['findings'][finding_index]
                finding.update(selected)
                finding['analysis'], finding['boundary'] = reply['analysis'], reply['boundary']
                applied.append({'job_id': reply['job_id'], 'selected': selected, 'reason': reply.get('reason', '')})
        for row_index, removed in drops.items():
            row = value['episodes'][row_index]
            row['findings'] = [f for i, f in enumerate(row['findings']) if i not in removed]
            if not (row['findings'] or row.get('constraint_issues') or row.get('positives')):
                row['constraint_issues'] = ['原差异观察缺乏可靠引文，已剔除，不作为技能更新依据。']
        write_json(out / title / 'quote_repairs' / f'candidate_{attempt}.json',
                   {'jobs': jobs, 'response': answer, 'applied': applied})
        log(f'loss {out.name}/{title}: {len(applied)} evidence selections checked against source spans')
    validate_comparison(value, expected, references, generated)
    return value


def compare_work(work, first, last, loaded, out, frozen):
    title = work['title']
    expected = list(range(first, last + 1))
    if not (out / title / 'forward_complete.json').exists():
        raise ValueError('Comparison attempted before work reconstruction completed')
    references = {n: ep_path(title, 'human', n).read_text(encoding='utf-8') for n in expected}
    generated = {n: (out / title / 'scripts' / f'ep{n:03}.txt').read_text(encoding='utf-8') for n in expected}
    path = out / title / 'loss_batch.json'
    if path.exists():
        value = read_json(path)
        rows = validate_comparison(value, expected, references, generated)
    else:
        source = {'work': title, 'episodes': [{'episode': n,
                    'outline': frozen[title][n-1]['outline'], 'human_reference': references[n],
                    'reconstruction': generated[n]} for n in expected],
                  'loaded_skills': [{'path': p, 'content': t} for p, t in loaded.items()]}
        base_user = json.dumps(source, ensure_ascii=False)
        raw = api('compare_batch', f'{RUN.name}/{out.name}/{title}/candidate_0',
                  prompt('compare_batch'), base_user, max_tokens=18000, json_mode=True)
        value = json.loads(raw)
        try:
            rows = validate_comparison(value, expected, references, generated)
        except ValueError:
            value = repair_comparison_quotes(value, expected, references, generated, title, out)
            rows = validate_comparison(value, expected, references, generated)
        write_json(path, value)
    for row in rows:
        n = row['episode']
        lines = [f'# {title} 第{n}集差异反馈', '']
        for finding in row.get('findings', []):
            lines += ['## ' + finding.get('aspect', '写作差异'), '',
                      '原稿：' + (finding.get('human_quote') or '无对应句'), '',
                      '重构：' + (finding.get('model_quote') or '无对应句'), '',
                      finding['analysis'], '', '适用边界：' + finding['boundary'], '']
        lines += ['## 重构约束或大纲问题', '', *['- ' + s for s in row.get('constraint_issues', [])], '',
                  '## 有效写法', '', *['- ' + s for s in row.get('positives', [])], '']
        write(out / title / 'loss' / f'ep{n:03}.md', '\n'.join(lines))
    write_json(out / title / 'loss_complete.json', {'first': first, 'last': last,
        'episodes': expected, 'quoted_evidence_checked': True})
    log(f'loss {out.name}/{title}: all {len(expected)} episodes compared; quotations checked')
    return title


def episode(title, n, loaded, out, total):
    scripts = out / title / 'scripts'
    reports = out / title / 'loss'
    script = scripts / f'ep{n:03}.txt'
    report = reports / f'ep{n:03}.md'
    current_outline = ep_path(title, 'outline', n).read_text(encoding='utf-8')
    if not script.exists():
        context = []
        for k in range(max(1, n - 2), min(total, n + 1) + 1):
            path = ep_path(title, 'outline', k)
            if k != n and path.exists():
                context.append({'episode': k, 'outline': path.read_text(encoding='utf-8')})
        writer_input = {'work': title, 'episode': n, 'outline': current_outline,
                        'continuity_outlines_only': context,
                        'loaded_skills': [{'path': p, 'content': t} for p, t in loaded.items()]}
        raw = api('reconstruct', f'{out.name}/{title}/ep{n:03}', prompt('reconstruct'),
                  json.dumps(writer_input, ensure_ascii=False), max_tokens=5000, json_mode=True)
        text = validate_scripts(json.loads(raw), [n])[0]['script']
        write(script, text + '\n')
        write_json(out / title / 'reads' / f'ep{n:03}.json',
                   {'episode': n, 'loaded_skills': [{'path': p, 'sha256': digest(t)}
                    for p, t in loaded.items()],
                    'original_in_writer_input': False, 'loss_in_writer_input': False,
                    'writer_has_file_tools': False,
                    'writer_input_sha256': digest(json.dumps(writer_input, ensure_ascii=False))})
    if not report.exists():
        reference = ep_path(title, 'human', n).read_text(encoding='utf-8')
        text = api('compare', f'{out.name}/{title}/ep{n:03}', prompt('compare'),
                   json.dumps({'work': title, 'episode': n, 'outline': current_outline,
                       'human_reference': reference,
                       'reconstruction': script.read_text(encoding='utf-8'),
                       'loaded_skills': [{'path': p, 'content': t} for p, t in loaded.items()]},
                       ensure_ascii=False), max_tokens=3200)
        if len(text) < 300:
            raise ValueError('Difference report too short')
        write(report, f'# {title} 第{n}集差异反馈\n\n' + text + '\n')
    return title, n


def pool_init():
    RUN.mkdir(parents=True, exist_ok=True)
    memory.init(POOL, RUN / 'lint_report.txt')
    # Git for Windows accepts forward-slash paths in its Bash hook.
    hook = POOL / '.git/hooks/pre-commit'
    write(hook, '#!/usr/bin/env bash\nset -euo pipefail\n'
          f'"{Path(sys.executable).as_posix()}" "{Path(memory.__file__).as_posix()}" '
          f'--pool "$(git rev-parse --show-toplevel)" --report "{(RUN / "lint_report.txt").as_posix()}"\n')
    memory.require_own_repo(POOL)
    if not memory.is_clean(POOL):
        raise ValueError('Existing memory has uncommitted changes; inspect before resume')


def run_parallel(fn, args, workers=4):
    with cf.ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(fn, *arg) for arg in args]
        results = []
        try:
            for future in cf.as_completed(futures):
                results.append(future.result())
        except BaseException:
            ABORT.set()
            for future in futures:
                future.cancel()
            raise
    return results


def pilot(manifest):
    pool_init()
    title = manifest['works'][0]['title']
    outline(title, 1)
    outline(title, 2)
    # The accepted pilot becomes the same empty-pool sample in round one.
    episode(title, 1, {}, RUN / 'round_01', manifest['works'][0]['episode_count'])
    log('Pilot ready for inspection: first episode outline, reconstruction and loss')


def decode_change(raw):
    """Unpack a JSON-mode envelope without changing any generated rule text."""
    value = json.loads(raw)
    for _ in range(2):
        if (isinstance(value, dict) and set(value) == {'type', 'content'}
                and value['type'] == 'json_object' and isinstance(value['content'], str)):
            value = json.loads(value['content'])
        else:
            break
    if not isinstance(value, dict) or not isinstance(value.get('upserts'), list):
        raise ValueError('Return a JSON object with top-level upserts array; deletes, if present, must also be an array')
    if not isinstance(value.get('deletes', []), list):
        raise ValueError('deletes must be an array')
    return value


def validate_change(change, existing, evidence_ranges, candidate):
    if not isinstance(change, dict) or not isinstance(change.get('upserts'), list):
        raise ValueError('Change must be an object with an upserts array')
    updated = dict(existing)
    touched = set()
    evidence_errors = []
    for entry in change['upserts']:
        if not isinstance(entry, dict) or not isinstance(entry.get('path'), str) or not isinstance(entry.get('content'), str):
            raise ValueError('Every upsert needs string path and content fields')
        p, content = entry['path'], entry['content']
        if not re.fullmatch(r'(00_general_rules|01_craft_elements|02_genre_specifics)/[a-z0-9][a-z0-9_-]*\.md', p):
            raise ValueError(f'Invalid card path: {p}; use one approved folder and an ASCII .md filename without nested directories')
        if p in touched:
            raise ValueError('Duplicate card edit')
        touched.add(p)
        evidence = entry.get('evidence', [])
        works = set()
        for e in evidence:
            title = e['work']
            if title not in evidence_ranges or not e.get('episodes') or not e.get('finding'):
                raise ValueError('Missing or unknown update evidence')
            first, last = evidence_ranges[title]
            if not all(type(n) is int and first <= n <= last for n in e['episodes']):
                raise ValueError('Update cited episodes outside this round')
            works.add(title)
        required_works = 1 if p.startswith('02_genre_specifics/') else 2
        if len(works) < required_works:
            evidence_errors.append(
                f'{p}: Insufficient cross-work evidence for card; requires findings from '
                f'at least {required_works} distinct works in this batch, got {len(works)}. '
                'Omit this upsert if the batch does not support changing the card.')
        if any(title in content for title in TITLES) or re.search(r'第[\d一二三四五六七八九十百]+集', content):
            raise ValueError('Story or episode references inside rule card')
        updated[p] = content.strip() + '\n'
    if evidence_errors:
        raise ValueError('\n'.join(evidence_errors))
    for entry in change.get('deletes', []):
        p = entry['path']
        if p not in existing or p in touched or not entry.get('reason'):
            raise ValueError('Invalid deletion')
        touched.add(p)
        del updated[p]
    for folder in FOLDERS:
        (candidate / folder).mkdir(parents=True, exist_ok=True)
    for p, content in updated.items():
        write(candidate / p, content)
    errors = memory.lint_layout(candidate)
    for file in memory.entries(candidate):
        errors.extend(memory.lint_entry(file))
    for i, (name, content) in enumerate(updated.items()):
        for other, value in list(updated.items())[i + 1:]:
            if difflib.SequenceMatcher(None, content, value).ratio() > .9:
                errors.append(f'Near-duplicate cards: {name}, {other}')
    if errors:
        raise ValueError('\n'.join(errors))
    return updated


def repair_card_capacity(change, round_dir, attempt, error):
    """Ask the same optimizer to rewrite only oversized cards, retaining evidence."""
    oversized = []
    for entry in change['upserts']:
        content = entry['content']
        fields, body = memory.parse_entry(content)
        if (len(content.strip().splitlines()) > memory.MAX_LINES
                or len(body) > memory.MAX_BODY_CHARS
                or len(fields.get('description', '')) > memory.MAX_DESCRIPTION_CHARS):
            oversized.append(entry)
    if not oversized:
        raise ValueError(error)
    request = {
        'task': '只修复下列超容量卡片。重新组织、合并同类规则并精简例句，保留适用边界和有效技法。'
                '正文重组为6至12个要点，每个要点可以写几句，但整项只占一个物理行；不要逐句换行。'
                '整个文件建议控制在30行以内，给50行硬上限留出计数余量。'
                '必须实质修改超长正文，不要原样返回。只返回这些路径的upserts，deletes为空。'
                '每个文件连同frontmatter、标题和空行合计不超过50行，正文不超过4800字符，'
                'description不超过800字符且仅一行。不要补写新故事或新证据；evidence原样保留。',
        'validation_error': error,
        'cards_to_rewrite': oversized,
        'measured_sizes': [{'path': e['path'], 'lines': len(e['content'].strip().splitlines()),
                            'body_chars': len(memory.parse_entry(e['content'])[1])} for e in oversized],
    }
    raw = api('update_repair', f'{RUN.name}/{round_dir.name}/candidate_{attempt}/capacity',
              prompt('update'), json.dumps(request, ensure_ascii=False), max_tokens=16000, json_mode=True)
    repair = decode_change(raw)
    replacements = {e['path']: e['content'] for e in repair['upserts']
                    if isinstance(e, dict) and isinstance(e.get('path'), str)
                    and isinstance(e.get('content'), str)}
    expected = {e['path'] for e in oversized}
    if (set(replacements) != expected or len(repair['upserts']) != len(expected)
            or repair.get('deletes')):
        raise ValueError('Capacity repair must return each requested path exactly once and no deletions')
    result = dict(change)
    result['upserts'] = [dict(e, content=replacements.get(e['path'], e['content']))
                         for e in change['upserts']]
    write_json(round_dir/'backward'/f'capacity_repair_{attempt}.json', {
        'original_change': change, 'repair': repair,
        'policy': 'Only model-generated content is replaced; original evidence and other edits are retained.'})
    return result


def update_pool(round_dir, available, summaries, routes, limits):
    before_head = memory.head(POOL)
    global_summary_path = round_dir / 'batch_summary.md'
    if not global_summary_path.exists():
        text = api('reduce_batch', f'{RUN.name}/{round_dir.name}', prompt('reduce_batch'),
                   '\n\n'.join(f'# {title}\n\n{text}' for title, text in summaries.items()),
                   max_tokens=9500)
        write(global_summary_path, text + '\n')
    evidence = {'round': round_dir.name, 'current_cards': available,
                'per_work_reports': summaries,
                'cross_work_report': global_summary_path.read_text(encoding='utf-8'),
                'loaded_skills_per_work': routes,
                'episode_ranges': limits}
    base_user = json.dumps(evidence, ensure_ascii=False)
    previous_raw = None
    for attempt in range(6):
        user = base_user
        retry_history = None
        if attempt:
            retry_history = [{'role':'system','content':prompt('update')},
                             {'role':'user','content':base_user},
                             {'role':'assistant','content':previous_raw}]
            user = (
                f'这是第{attempt}次校验后修正。上一份候选未通过校验，不能原样重复提交。'
                '请针对下列错误修改上一份方案，返回完整修改JSON。'
                '50行上限统计整个Markdown文件，包括元信息、标题和空行；超长时合并重复规则、'
                '精简措辞或冗余空行，不能只声称已压缩。若一项修改无法满足容量或证据要求，'
                '可以省略该项upsert，保留正式库已有卡片；不得伪造证据。错误：\n' + error)
        raw = api('update', f'{RUN.name}/{round_dir.name}/candidate_{attempt}', prompt('update'), user,
                  max_tokens=20000, json_mode=True, history=retry_history)
        previous_raw = raw
        candidate = round_dir / 'backward' / f'candidate_{attempt}'
        change = None
        try:
            change = decode_change(raw)
            write_json(round_dir / 'backward' / f'change_{attempt}.json', change)
            updated = validate_change(change, available, limits, candidate)
        except (ValueError, KeyError, TypeError) as exc:
            error = str(exc)
            if change is not None and re.search(r'lines, limit is|body is \d+ chars|description is \d+ chars', error):
                try:
                    change = repair_card_capacity(change, round_dir, attempt, error)
                    previous_raw = json.dumps(change, ensure_ascii=False)
                    write_json(round_dir / 'backward' / f'change_{attempt}.json', change)
                    updated = validate_change(change, available, limits, candidate)
                    break
                except (ValueError, KeyError, TypeError) as repair_exc:
                    error = str(repair_exc)
            write(round_dir / 'backward' / f'validation_{attempt}.txt', error)
            log(f'{round_dir.name}: candidate {attempt} rejected by validator: {error[:180]}')
            continue
        break
    else:
        raise RuntimeError('Update failed validation after six candidates')
    if cards(POOL) != available or memory.head(POOL) != before_head:
        raise ValueError('Pool changed during frozen round')
    # Save validated candidate and evidence before mutating the isolated pool.
    patch = []
    for name in sorted(set(available) | set(updated)):
        patch.extend(difflib.unified_diff(available.get(name, '').splitlines(True),
                     updated.get(name, '').splitlines(True),
                     fromfile='a/' + name, tofile='b/' + name))
    write(round_dir / 'backward' / 'memory.patch', ''.join(patch))
    write_json(round_dir / 'backward' / 'accepted_change.json', change)
    for name in available.keys() - updated.keys():
        (POOL / name).unlink()
    for name, content in updated.items():
        write(POOL / name, content)
    if memory.lint(POOL, round_dir / 'backward' / 'lint_report.txt'):
        raise ValueError('Unexpected pool lint failure')
    memory.git(POOL, 'add', '--', *FOLDERS)
    result = memory.git(POOL, 'commit', '--allow-empty', '-m',
                        f'{round_dir.name}: learn from {len(summaries)} Chinese screenplays', capture=True)
    if result.returncode:
        raise RuntimeError('Memory commit failed: ' + result.stderr[:500])
    if not memory.is_clean(POOL):
        raise RuntimeError('Memory repository not clean after commit')
    snapshot(round_dir / 'memory_after')
    write_json(round_dir / 'complete.json', {'round': round_dir.name,
        'head_before': before_head, 'head_after': memory.head(POOL),
        'cards_before': len(available), 'cards_after': len(updated),
        'ranges': limits, 'model': MODEL, 'thinking': 'disabled',
        'utc': datetime.now(timezone.utc).isoformat()})
    log(f'{round_dir.name} COMPLETE: {len(available)} -> {len(updated)} cards, commit {memory.head(POOL)[:10]}')


def train(manifest, stop_after=5):
    pool_init()
    frozen = diffuse_all(manifest)
    usage_report()
    for i in range(stop_after):
        out = RUN / f'round_{i+1:02}'
        if (out / 'complete.json').exists():
            log(f'{out.name}: already complete')
            continue
        log(f'{out.name}: starting four-work synchronized round')
        available = snapshot(out / 'memory_before')
        routes, loaded_per_work = {}, {}
        for work in manifest['works']:
            title = work['title']
            first, last = work['ranges'][i]
            loaded = route(title, first, last, available, out / title / 'route.json')
            routes[title] = read_json(out / title / 'route.json')
            loaded_per_work[title] = loaded
        tasks = [(w, *w['ranges'][i], loaded_per_work[w['title']], out, frozen)
                 for w in manifest['works']]
        log(f'{out.name}: forward, four works in parallel, episodes in sequence')
        run_parallel(forward_work, tasks, workers=4)
        log(f'{out.name}: forward complete for all four works; start loss')
        run_parallel(compare_work, tasks, workers=4)
        def summarize(work):
            title = work['title']
            first, last = work['ranges'][i]
            summary_path = out / title / 'summary.md'
            if not summary_path.exists():
                reports = '\n\n'.join((out / title / 'loss' / f'ep{n:03}.md').read_text(encoding='utf-8')
                                      for n in range(first, last + 1))
                text = api('reduce_work', f'{RUN.name}/{out.name}/{title}', prompt('reduce_work'),
                            reports, max_tokens=7500)
                write(summary_path, text + '\n')
            return title, summary_path.read_text(encoding='utf-8')
        summaries = dict(run_parallel(summarize, [(w,) for w in manifest['works']], workers=4))
        limits = {w['title']: w['ranges'][i] for w in manifest['works']}
        update_pool(out, available, summaries, routes, limits)
        assemble(manifest)
        usage_report()
    assemble(manifest)
    usage_report()


def assemble(manifest):
    for w in manifest['works']:
        title = w['title']
        outlines, reconstructed = [], []
        for n in range(1, w['episode_count'] + 1):
            path = ep_path(title, 'outline', n)
            if path.exists():
                outlines.append(f'## 第{n}集\n\n' + path.read_text(encoding='utf-8'))
            path = next(iter(sorted(RUN.glob(f'round_*/{title}/scripts/ep{n:03}.txt'))), None)
            if path:
                reconstructed.append(path.read_text(encoding='utf-8'))
        write(DATA / title / 'story.md', f'# {title} 全剧分集大纲\n\n' + '\n\n'.join(outlines))
        write(RUN / 'deliverables' / (title + '_重构剧本.txt'), '\n\n'.join(reconstructed))
        write(RUN / 'deliverables' / (title + '_分集大纲.md'),
              f'# {title} 全剧分集大纲\n\n' + '\n\n'.join(outlines))


def usage_report():
    metas = [read_json(p) for p in (ROOT / 'calls').glob('**/meta_*.json')]
    stages = {}
    for meta in metas:
        stage = stages.setdefault(meta['stage'], {'calls': 0, 'prompt_tokens': 0,
             'completion_tokens': 0, 'prompt_cache_hit_tokens': 0,
             'prompt_cache_miss_tokens': 0, 'elapsed_seconds_sum': 0})
        stage['calls'] += 1
        for key in ('prompt_tokens', 'completion_tokens', 'prompt_cache_hit_tokens', 'prompt_cache_miss_tokens'):
            stage[key] += meta['usage'].get(key, 0)
        stage['elapsed_seconds_sum'] += meta['elapsed_seconds']
    result = {'stages': stages, 'calls': len(metas),
              'prompt_tokens': sum(m['usage'].get('prompt_tokens', 0) for m in metas),
              'completion_tokens': sum(m['usage'].get('completion_tokens', 0) for m in metas),
              'all_thinking_disabled': all(m['thinking_disabled_requested'] and m['reasoning_content_empty'] for m in metas),
              'actual_model_ids': sorted(set(m['model'] for m in metas)),
              'current_run_calls': sum(m.get('run_id') == RUN.name for m in metas),
              'current_run_prompt_tokens': sum(m['usage'].get('prompt_tokens', 0) for m in metas if m.get('run_id') == RUN.name),
              'current_run_completion_tokens': sum(m['usage'].get('completion_tokens', 0) for m in metas if m.get('run_id') == RUN.name),
              'pricing_note': 'Total includes pilot calls. current_run_* counts new paid responses from this run; reused cache is excluded. Actual charges follow provider billing.'}
    write_json(ROOT / 'usage.json', result)
    write_json(RUN / 'usage.json', result)
    return result


def verify(manifest):
    issues, counts = [], {}
    for w in manifest['works']:
        title = w['title']
        counts[title] = {'expected': w['episode_count'], 'outlines': 0, 'scripts': 0, 'reports': 0, 'reads': 0}
        for i, (first, last) in enumerate(w['ranges']):
            out = RUN / f'round_{i+1:02}'
            route_path = out / title / 'route.json'
            expected_loaded = read_json(route_path)['loaded'] if route_path.exists() else None
            for n in range(first, last + 1):
                for kind, path in [('outlines', ep_path(title, 'outline', n)),
                    ('scripts', out / title / 'scripts' / f'ep{n:03}.txt'),
                    ('reports', out / title / 'loss' / f'ep{n:03}.md'),
                    ('reads', out / title / 'reads' / f'ep{n:03}.json')]:
                    if path.exists():
                        counts[title][kind] += 1
                    else:
                        issues.append('Missing ' + str(path.relative_to(ROOT)))
                read_path = out / title / 'reads' / f'ep{n:03}.json'
                if read_path.exists():
                    trace = read_json(read_path)
                    if trace['loaded_skills'] != expected_loaded:
                        issues.append(f'Card trace mismatch: {title} {n}')
                    if any(trace[k] for k in ('original_in_writer_input', 'loss_in_writer_input', 'writer_has_file_tools')):
                        issues.append(f'Writer isolation failed: {title} {n}')
    previous_after = {}
    for i in range(1, 6):
        out = RUN / f'round_{i:02}'
        if not (out / 'complete.json').exists():
            issues.append(f'Incomplete {out.name}')
            continue
        before = cards(out / 'memory_before')
        if before != previous_after:
            issues.append(f'Snapshot chain broken: {out.name}')
        previous_after = cards(out / 'memory_after')
    if cards(POOL) != previous_after:
        issues.append('Final pool differs from final snapshot')
    for file in memory.entries(POOL):
        issues.extend(memory.lint_entry(file))
    issues.extend(memory.lint_layout(POOL))
    if not memory.is_clean(POOL):
        issues.append('Memory git repository is not clean')
    usage = usage_report()
    if not usage['all_thinking_disabled']:
        issues.append('Thinking toggle/output check failed')
    # Audit actual persisted writer requests, not only bookkeeping flags.
    writer_requests = list((ROOT / 'calls/reconstruct' / RUN.name).glob('**/request.json'))
    frozen_path = RUN / 'frozen_input/outlines.json'
    frozen = read_json(frozen_path) if frozen_path.exists() else {}
    for path in writer_requests:
        request = read_json(path)
        value = json.loads(request['messages'][1]['content'])
        if set(value) != {'work', 'round', 'episode_range', 'frozen_story_outlines', 'loaded_skills'}:
            issues.append(f'Unexpected writer input fields: {path}')
        if value['frozen_story_outlines'] != frozen.get(value['work']):
            issues.append(f'Writer did not receive frozen outlines: {path}')
        snapshot_cards = cards(RUN / value['round'] / 'memory_before')
        for item in value['loaded_skills']:
            if snapshot_cards.get(item['path']) != item['content']:
                issues.append(f'Writer card differs from frozen snapshot: {path}')
        expected_next = value['episode_range'][0]
        previous_user = None
        for message in request['messages'][2:]:
            payload = json.loads(message['content'])
            if message['role'] == 'user':
                if not set(payload).issubset({'episodes', 'instruction', 'previous_validation_error'}):
                    issues.append(f'Unexpected writer request payload: {path}')
                if payload['episodes'] != list(range(expected_next, expected_next + len(payload['episodes']))):
                    issues.append(f'Writer episode order changed: {path}')
                previous_user = payload
            elif message['role'] == 'assistant':
                try:
                    validate_scripts(payload, previous_user['episodes'])
                except (ValueError, KeyError, TypeError):
                    issues.append(f'Invalid saved writer history: {path}')
                expected_next += len(payload['episodes'])
            else:
                issues.append(f'Unexpected writer role: {path}')
        if 'tools' in request or request.get('thinking') != {'type': 'disabled'}:
            issues.append(f'Unexpected writer API capabilities: {path}')
    assemble(manifest)
    result = {'complete': not issues, 'issues': issues, 'counts': counts,
              'cards': len(cards(POOL)), 'memory_commit': memory.head(POOL),
              'writer_requests_audited': len(writer_requests), 'usage': usage}
    write_json(RUN / 'verification.json', result)
    rows = ['# 五轮训练结果', '', f'模型：`{MODEL}`；所有请求 thinking=disabled。', '',
            '| 作品 | 原稿集数 | 大纲 | 重构 | 差异报告 |', '|---|---:|---:|---:|---:|']
    for title, c in counts.items():
        rows.append(f'| {title} | {c["expected"]} | {c["outlines"]} | {c["scripts"]} | {c["reports"]} |')
    rows.extend(['', f'最终技能卡：{result["cards"]} 张。',
        f'API成功调用记录：{usage["calls"]} 次；输入 {usage["prompt_tokens"]:,} tokens，输出 {usage["completion_tokens"]:,} tokens。',
        f'完整性检查：{"通过" if not issues else "未通过"}；审计 {len(writer_requests)} 个重构请求的输入字段及工具权限。',
        '', '四部剧全部参与了训练，未做独立留出评测，也未进行Codex剧本测评。技能规则的泛化效果尚待后续检验。',
        '', '## 最终技能卡', ''])
    for name, content in cards(POOL).items():
        rows.append(f'- `{name}`：{memory.parse_entry(content)[0]["description"]}')
    if issues:
        rows.extend(['', '## 待处理', '', *['- ' + s for s in issues]])
    write(RUN / '训练结果.md', '\n'.join(rows) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return not issues


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['prepare', 'smoke', 'diffuse', 'train', 'verify', 'status'])
    parser.add_argument('--stop-after', type=int, choices=range(1, 6), default=5)
    args = parser.parse_args()
    if args.command == 'status':
        print(json.dumps(usage_report(), ensure_ascii=False, indent=2))
        for i in range(1, 6):
            out = RUN / f'round_{i:02}'
            print(out.name, 'complete' if (out / 'complete.json').exists() else 'pending',
                  'scripts', len(list(out.glob('*/scripts/*.txt'))),
                  'reports', len(list(out.glob('*/loss/*.md'))))
        return
    manifest = prepare()
    if args.command == 'smoke':
        smoke()
    elif args.command == 'diffuse':
        diffuse_all(manifest)
    elif args.command == 'train':
        try:
            train(manifest, args.stop_after)
            if args.stop_after == 5 and not verify(manifest):
                raise RuntimeError('Final verification failed; inspect verification.json')
        except BaseException as exc:
            ABORT.set()
            usage_report()
            assemble(manifest)
            write_json(RUN / 'failure.json', {'type': type(exc).__name__, 'message': str(exc),
                       'utc': datetime.now(timezone.utc).isoformat(), 'resumable': True})
            log(f'STOPPED: {type(exc).__name__}: {exc}')
            raise
    elif args.command == 'verify':
        if not verify(manifest):
            sys.exit(1)


if __name__ == '__main__':
    main()
