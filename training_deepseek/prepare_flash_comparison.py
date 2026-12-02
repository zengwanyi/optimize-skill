"""Stage-one local preparation only. Never calls a model or reads credentials."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import re
import xml.etree.ElementTree as ET
import zipfile

import train_deepseek as engine

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent
EXP = ROOT / 'evaluations' / 'flash_three_libraries_20261130'
FOLDERS = ('00_general_rules', '01_craft_elements', '02_genre_specifics')
WORKS = (
    ('大婚当日', '大婚当日_1-10集_S本_20261127-022937.docx'),
    ('装穷提亲，娶到全家嫌弃的她', '装穷提亲，娶到全家嫌弃的她_1-10集_S本_20261125-140129.docx'),
    ('奶奶有我暖余生', '奶奶有我暖余生_1-10集_S本_20261127-022930.docx'),
    ('进个城，就和大佬闪婚了', '进个城，就和大佬闪婚了_1-10集_S本_20261128-204813.docx'),
)
ARCHIVES = {'emotion': 'memory_emotion.zip', 'nixi': 'nixiskill.zip', 'rural': 'rural_memory.zip'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=2) + '\n'
    path.write_text(text, encoding='utf-8')


def immutable_bytes(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f'Prepared input changed: {path}')
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def normalize_card(data):
    return data.decode('utf-8-sig').replace('\r\r\n', '\n').replace('\r\n', '\n').replace('\r', '\n')


def extract_episodes(path):
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    with zipfile.ZipFile(path) as archive:
        tree = ET.fromstring(archive.read('word/document.xml'))
    structure = {k: len(tree.findall('.//w:' + tag, ns)) for k, tag in (
        ('tables', 'tbl'), ('text_boxes', 'txbxContent'), ('insertions', 'ins'), ('deletions', 'del'))}
    if any(structure.values()):
        raise ValueError(f'Reading-order or revision inspection required: {path.name}: {structure}')
    paragraphs = [''.join(t.text or '' for t in p.findall('.//w:t', ns))
                  for p in tree.findall('.//w:body//w:p', ns)]
    headings = []
    for i, text in enumerate(paragraphs):
        m = re.match(r'^\s*第\s*([\d一二三四五六七八九十百零〇两]+)\s*集', text)
        if m:
            headings.append((i, engine.number(m[1])))
    if [n for _, n in headings] != list(range(1, 11)):
        raise ValueError(f'Episodes must be exactly 1–10: {path.name}: {headings}')
    episodes = []
    for j, (start, n) in enumerate(headings):
        end = headings[j + 1][0] if j + 1 < len(headings) else len(paragraphs)
        text = '\n'.join(paragraphs[start:end]).strip() + '\n'
        flags = []
        if len(text) < 350:
            flags.append('篇幅较短，需核对是否为完整集或短片段；不自动判为错误。')
        if '\ufffd' in text or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', text):
            flags.append('含替换字符或异常控制字符。')
        if re.search(r'听不清|听不明|无法辨认|疑似错|乱码|地点不明|时间不明|内-不明|外-不明', text):
            flags.append('含不确定或转写提示，需要人工复核。')
        episodes.append({'episode': n, 'text': text, 'chars': len(text),
                         'sha256': sha(text.encode('utf-8')), 'paragraph_start': start,
                         'paragraph_end_exclusive': end, 'review_flags': flags})
    return episodes, structure


def archive_cards(path):
    entries = []
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            parts = PurePosixPath(info.filename).parts
            if info.is_dir() or '.git' in parts or '__MACOSX' in parts or any(p.startswith('._') for p in parts):
                continue
            if '..' in parts or info.filename.startswith('/'):
                raise ValueError('Unsafe archive path')
            indexes = [i for i, part in enumerate(parts) if part in FOLDERS]
            if not indexes or not info.filename.endswith('.md'):
                continue
            rel = PurePosixPath(*parts[indexes[0]:]).as_posix()
            if len(PurePosixPath(rel).parts) != 2:
                raise ValueError(f'Unexpected nested card: {info.filename}')
            raw = archive.read(info)
            entries.append({'path': rel, 'archive_member': info.filename, 'raw': raw,
                            'normalized': normalize_card(raw)})
    if len({e['path'] for e in entries}) != len(entries):
        raise ValueError('Duplicate source card paths')
    return entries


def main():
    status_path = EXP/'status.json'
    if status_path.exists() and json.loads(status_path.read_text(encoding='utf-8')).get('stage') != 1:
        raise ValueError('Later-stage workspace already exists; do not reset its status')
    now = datetime.now(timezone(timedelta(hours=8))).isoformat()
    known_hashes = set()
    for folder in (ROOT/'data', ROOT/'evaluations/heldout_ab_20261126/private/data'):
        for f in folder.glob('*/human/ep*.txt'):
            known_hashes.add(sha(re.sub(r'\s+', '', f.read_text(encoding='utf-8')).encode('utf-8')))
    works = []
    for title, filename in WORKS:
        src = SOURCE/filename
        raw = src.read_bytes()
        immutable_bytes(EXP/'private/originals'/filename, raw)
        episodes, structure = extract_episodes(src)
        rows = []
        for item in episodes:
            text = item.pop('text')
            if sha(re.sub(r'\s+', '', text).encode('utf-8')) in known_hashes:
                raise ValueError(f'Test episode overlaps a local earlier corpus: {title} {item["episode"]}')
            immutable_bytes(EXP/'private/data'/title/'human'/f'ep{item["episode"]:03}.txt', text.encode('utf-8'))
            rows.append(item)
        works.append({'title': title, 'source_file': filename, 'source_sha256': sha(raw),
                      'episode_count': len(rows), 'chars': sum(x['chars'] for x in rows),
                      'document_structure': structure, 'episodes': rows})
    sources = []
    for source, name in ARCHIVES.items():
        src = SOURCE/name
        cards = archive_cards(src)
        records = []
        for card in cards:
            raw_dest = EXP/'private/library_sources'/source/'original_cards'/card['path']
            immutable_bytes(raw_dest, card['raw'])
            normalized = card['normalized'].encode('utf-8')
            if source == 'nixi':
                immutable_bytes(EXP/'libraries/nixi_baseline/memory'/card['path'], normalized)
            records.append({'path': card['path'], 'archive_member': card['archive_member'],
                            'raw_sha256': sha(card['raw']), 'normalized_sha256': sha(normalized)})
        sources.append({'source': source, 'archive': name, 'archive_sha256': sha(src.read_bytes()),
                        'card_count': len(cards), 'cards': records})
    family = ROOT/'runs/five_rounds_v2/memory'
    family_records = []
    for f in sorted(family.glob('*/*.md')):
        rel=f.relative_to(family).as_posix()
        immutable_bytes(EXP/'private/library_sources/family/original_cards'/rel, f.read_bytes())
        family_records.append({'path': rel, 'raw_sha256': sha(f.read_bytes())})
    sources.append({'source': 'family', 'from_run': 'five_rounds_v2',
                    'card_count': len(family_records), 'cards': family_records})
    baseline = EXP/'libraries/nixi_baseline/memory'
    lint = engine.memory.lint_layout(baseline)
    for f in engine.memory.entries(baseline):lint.extend(engine.memory.lint_entry(f))
    if lint:raise ValueError('\n'.join(lint))
    save(EXP/'private/inputs.json', {'works': works, 'known_exact_episode_overlap': False,
                                    'external_training_overlap': '用户已确认测试剧本与队友训练资料不重合；未取得队友训练原稿逐集校验。'})
    save(EXP/'来源清单.json', {'libraries': sources,
                              'nixi_baseline_normalization': '只统一UTF-8及CRCRLF/CRLF/CR至LF，不改规则措辞；原始卡片另存并保留哈希。',
                              'upstream_hooks_or_programs_executed': False,
                              'raw_source_card_count': sum(s['card_count'] for s in sources)})
    protocol = {
        'stage_confirmations_required': True,
        'works': [w['title'] for w in works], 'source_episodes': 40,
        'expected_outputs': 12, 'expected_generated_episodes': 120,
        'requested_model': 'deepseek-flash', 'thinking': {'type':'disabled'},
        'provider_model_probe': 'pending; actual returned model must be checked before generation',
        'reference_docs': ['https://api-docs.deepseek.com/zh-cn/quick_start/pricing/',
                           'https://api-docs.deepseek.com/zh-cn/guides/thinking_mode/'],
        'arms': ['empty', 'nixi_baseline', 'combined'],
        'execution_order': ['empty_and_nixi_baseline', 'combined'],
        'same_frozen_outlines': True, 'freeze_all_libraries_before_generation': True,
        'same_writer_system_prompt_and_sampling': True, 'same_output_requirements_and_revision_budget': True,
        'library_updates_during_testing': False,
        'source_original_or_feedback_in_writer_context': False,
        'routing_requirement': 'closed catalog IDs; unknown or unresolved selections reject before writing; exact loaded cards logged',
        'blind_labels': ['A','B','C'], 'randomization': 'independent permutation per work; label stays fixed across its 10 episodes',
        'allocation_identity_in_review_material': False, 'ai_reviewer': 'Codex',
        'review_inputs': 'common frozen outlines and A/B/C scripts; no pool identity, routes, provider request logs or condition-specific token counts',
        'review_timing': 'after all three arms are generated; earlier arm results do not guide library edits',
        'generation_or_routing_by_codex': False, 'deepseek_used_as_ai_judge': False,
        'unblind_only_on_user_request': True, 'lock_scores_and_hashes_before_unblinding': True,
        'scoring_weights': {'fidelity':20,'dialogue':20,'conflict':20,'character':15,'filmability':15,'emotion':10},
        'factual_input_issues': 'report source uncertainty separately; do not invent corrections or score an unintelligible excerpt as a normal complete episode',
    }
    save(EXP/'测试配置_阶段1.json', protocol)
    flags=[{'work':w['title'],'episode':e['episode'],'flags':e['review_flags']} for w in works for e in w['episodes'] if e['review_flags']]
    targeted_notes = [
        {'work':'大婚当日','episodes':[4,9], 'category':'source_time_unspecified',
         'finding':'部分场景头标为“内-不明”；未确定日夜，不视为对白乱码。',
         'handling':'保留未知；大纲及写作不把猜测的日夜用于改变因果或跨日顺序。'},
        {'work':'进个城，就和大佬闪婚了','episodes':[1,5], 'category':'source_time_unspecified',
         'finding':'部分场景头标为“内-不明”；未确定日夜，不视为对白乱码。',
         'handling':'保留未知；仅在其他明确材料支持时补时间。'},
        {'work':'大婚当日','episodes':[9], 'category':'possible_transcription_or_pronoun_error',
         'source_quote':'到时候也自然能证明我的眼光是错的。',
         'finding':'与该段欲证明婚姻选择的语境存在疑点，可能是人称转写问题；未有源视频确认。',
         'handling':'不擅自替换“我/你”；大纲阶段核对语境，仍无法确认时单列不确定性。'},
        {'work':'大婚当日','episodes':[1], 'category':'preview_or_recollection_timeline',
         'finding':'开场含婚礼受欺凌的回顾/预告，随后回到前因。',
         'handling':'大纲明确叙述层次，不能把预告视为当前时间已兑现的事件。'},
        {'work':'装穷提亲，娶到全家嫌弃的她','episodes':[1,10], 'category':'character_aliases',
         'finding':'出场标签使用“顾承川/承川”等简称。',
         'handling':'大纲阶段统一人物表和别名映射；不因标签不同新增人物。'},
    ]
    save(EXP/'阶段1核对.json', {'episode_counts_valid': True, 'no_exact_overlap_with_local_prior_corpora':True,
                              'source_structure_safe_for_extraction':True, 'nixi_baseline_lint_passed':True,
                              'content_quality_review': '结构检查及定向抽查完成；逐集事实与因果核验安排在大纲阶段，不声称所有文本语义已验证',
                              'targeted_review_notes':targeted_notes,
                              'review_flags':flags, 'model_calls':0})
    lines=['# 第1步：测试资料与对照方案核对','','四部输入均拆分为第1–10集，原文件与校验值已保存。结构与重复检查通过不等于语义内容完全正确。','',
           '| 作品 | 集数 | 原稿字符数（含镜头及说明） |','|---|---:|---:|']
    lines += [f'| {w["title"]} | {w["episode_count"]} | {w["chars"]:,} |' for w in works]
    lines += ['', '三组：空库、nixi原版、所有人合并库。预计12份、120集。先跑空库与nixi，再跑合并库；三组库和大纲均在生成前冻结，不根据先跑结果调整后跑版本。', '',
              '模型：deepseek-flash，thinking显式disabled。接入可用性及实际返回型号留待生成前验证；未发起模型调用。', '',
              'Codex负责文件处理、资料核验、库整合、调度、匿名化与最终AI评分；DeepSeek Flash负责大纲提取、技能检索和剧本重构。', '',
              'A/B/C对每部作品独立随机分配，十集保持相同映射。三组生成齐全后由Codex统一盲评，评分材料不含分组身份、检索记录及分组token用量。先锁定评分与哈希；只有用户要求时揭盲。', '',
              f'来源卡片共{sum(s["card_count"] for s in sources)}张；nixi基线24张只统一编码和换行，规则原文保持。合并版尚待第2阶段整理及检索回归检查。', '',
              '内容待核标记：', '']
    lines += [f'- 《{f["work"]}》第{f["episode"]}集：'+ '；'.join(f['flags']) for f in flags] or ['- 自动规则未触发标记；仍需语义抽检。']
    lines += ['', '定向内容抽查记录：', '']
    lines += [f'- 《{note["work"]}》第'+ '/'.join(str(n) for n in note['episodes'])+'集：'+note['finding']+' 处理：'+note['handling'] for note in targeted_notes]
    lines += ['', '阶段顺序：', '',
              '1. 原稿及实验方案核对（当前阶段）。',
              '2. nixi基线冻结、合并库整理、严格检索校验与离线测试。',
              '3. Flash接入核验、大纲提取与事实质量检查，冻结共同大纲。',
              '4. 空库与nixi库生成、检查匿名交付材料，暂不揭盲或评分。',
              '5. 合并库生成，以相同要求检查，完成三组匿名材料。',
              '6. Codex匿名逐集评审、锁定结论，按用户要求揭盲。', '',
              '按用户要求，每阶段完成后等待确认再继续。', '']
    (EXP/'第1步_资料核对.md').write_text('\n'.join(lines),encoding='utf-8')
    save(status_path, {'stage':1,'phase':'stage_1_complete_awaiting_user_confirmation',
                       'prepared_at':now,'source_episodes':40,'expected_generated_episodes':120,
                       'model_calls':0,'ai_reviewer':'Codex','blind_evaluation':True})
    print(json.dumps({'works':[{'title':w['title'],'episodes':w['episode_count'],'chars':w['chars']} for w in works],
                      'library_card_counts':{s['source']:s['card_count'] for s in sources},'review_flags':flags,
                      'nixi_baseline_lint_passed':True,'model_calls':0},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
