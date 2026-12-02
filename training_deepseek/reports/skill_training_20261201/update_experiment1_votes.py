"""Transcribe the supplied vote table and update descriptive experiment-1 results.

No model calls, new judgments, figures, or inferential tests are performed.
"""
from pathlib import Path
from collections import Counter
import hashlib
import json
import re
import shutil

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
DATA = OUT / 'analysis-output' / 'data'
REPORT = OUT / '实验报告.md'
SOURCE = Path(r'C:\Users\22917\AppData\Local\Temp\codex-clipboard-9f54d67c-80e1-4ad5-9931-96791c84cab0.png')
RATERS = ['曾', '余', '马', '韩']
# Titles remain the exact abbreviations in the screenshot.
TRANSCRIPTION = [
    ('相亲', ['A', 'A', 'A', None], 'A', 'A'),
    ('闪', ['A', 'B', 'A', None], 'A', 'B'),
    ('东', ['A', None, 'A', 'A'], 'A', 'A'),
    ('家', ['B', None, 'A', 'B'], 'B', 'A'),
    ('黄毛', ['B', 'B', None, 'B'], 'B', 'B'),
    ('游戏', ['B', 'A', None, 'B'], 'B', 'B'),
    ('反向', [None, 'A', 'B', 'A'], 'A', 'A'),
    ('退婚', [None, 'B', 'A', 'A'], 'B', 'A'),
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, value):
    content = json.dumps(value, ensure_ascii=False, indent=2) if not isinstance(value, str) else value
    path.write_bytes((content.rstrip() + '\n').encode('utf-8'))


def main():
    metrics_path = DATA / 'verified_metrics.json'
    metrics = read(metrics_path)
    study2_before = metrics['study2']
    for rel, digest in metrics['provenance'].items():
        assert sha(ROOT / rel) == digest, rel
    source_copy = DATA / 'experiment1_vote_table_source.png'
    if SOURCE.exists():
        shutil.copyfile(SOURCE, source_copy)
    assert source_copy.exists()

    rows = []
    for title, choices, ai, skill in TRANSCRIPTION:
        votes = dict(zip(RATERS, choices))
        cast = [v for v in choices if v is not None]
        assert len(cast) == 3 and len(choices) == 4
        assert all(v in ('A', 'B') for v in cast + [ai, skill])
        human_skill = sum(v == skill for v in cast)
        total_skill = human_skill + int(ai == skill)
        rows.append({
            'work_abbreviation': title, 'human_choices': votes,
            'trainer_not_voting': next(k for k, v in votes.items() if v is None),
            'ai_choice': ai, 'skill_version': skill,
            'human_skill_votes': human_skill, 'ai_skill_vote': int(ai == skill),
            'all_skill_votes': total_skill,
            'human_ai_agreements': sum(v == ai for v in cast),
            'human_majority': 'skill' if human_skill >= 2 else 'empty',
            'mixed_majority': 'skill' if total_skill > 2 else 'empty' if total_skill < 2 else 'tie',
        })
    totals = {
        'human_skill_votes': sum(r['human_skill_votes'] for r in rows),
        'human_votes': 24,
        'ai_skill_votes': sum(r['ai_skill_vote'] for r in rows),
        'ai_votes': 8,
        'all_skill_votes': sum(r['all_skill_votes'] for r in rows),
        'all_votes': 32,
        'human_ai_agreements': sum(r['human_ai_agreements'] for r in rows),
        'human_ai_comparisons': 24,
        'human_majority_skill_works': sum(r['human_majority'] == 'skill' for r in rows),
        'human_unanimous_skill_works': sum(r['human_skill_votes'] == 3 for r in rows),
        'mixed_majority_work_counts': dict(Counter(r['mixed_majority'] for r in rows)),
        'test_works': 8,
    }
    assert (totals['human_skill_votes'], totals['ai_skill_votes'], totals['all_skill_votes'],
            totals['human_ai_agreements']) == (17, 5, 22, 18)
    assert totals['mixed_majority_work_counts'] == {'skill': 5, 'empty': 2, 'tie': 1}
    rates = {
        'human_skill_preference': 17 / 24, 'ai_skill_preference': 5 / 8,
        'mixed_skill_preference': 22 / 32, 'human_ai_agreement': 18 / 24,
        'human_majority_skill_works': 6 / 8,
        'mixed_majority_skill_works': 5 / 8,
    }
    per_rater = {}
    for name in RATERS:
        subset = [r for r in rows if r['human_choices'][name] is not None]
        assert len(subset) == 6
        per_rater[name] = {
            'works_evaluated': 6,
            'skill_votes': sum(r['human_choices'][name] == r['skill_version'] for r in subset),
            'agreements_with_ai': sum(r['human_choices'][name] == r['ai_choice'] for r in subset),
        }
    raw_path = DATA / 'experiment1_votes_from_image.json'
    write(raw_path, {
        'source': 'user-supplied screenshot, manually transcribed and visually checked',
        'source_image': source_copy.name, 'source_image_sha256': sha(source_copy),
        'blank_cell_meaning': 'trainer excluded from evaluating own test work, not a missing vote',
        'ab_labels_scope': 'per work; skill_version is a reveal label, not an extra vote',
        'rows': rows, 'totals': totals, 'rates': rates, 'per_human_rater': per_rater,
        'inference': 'descriptive only; repeated raters and clustered work votes',
    })

    study1 = metrics['study1']
    assert study1['skill_votes'] == totals['all_skill_votes']
    assert study1['agreement_human_ai'] == totals['human_ai_agreements']
    study1.update({
        'source': 'user-confirmed aggregate, checked against subsequently supplied vote-table image',
        'raw_votes_and_per_work_results_available': True,
        'vote_table': 'analysis-output/data/experiment1_votes_from_image.json',
        'human_skill_votes': 17, 'ai_skill_votes': 5,
        'human_preference_rate': 17 / 24, 'ai_preference_rate': 5 / 8,
        'human_majority_skill_works': 6,
        'mixed_majority_work_counts': totals['mixed_majority_work_counts'],
    })
    for field in ['possible_ai_skill_votes_from_aggregates', 'possible_human_skill_votes_from_aggregates']:
        if field in study1:
            study1.setdefault('historical_aggregate_only_ranges_superseded', {})[field] = study1.pop(field)
    for file in [raw_path, source_copy]:
        metrics['provenance'][file.relative_to(ROOT).as_posix()] = sha(file)
    assert metrics['study2'] == study2_before
    write(metrics_path, metrics)

    raw_table_rows = []
    for r in rows:
        cells = [r['work_abbreviation']] + [r['human_choices'][name] or '—' for name in RATERS]
        cells += [r['ai_choice'], r['skill_version'], f"{r['all_skill_votes']}/4"]
        raw_table_rows.append('| ' + ' | '.join(cells) + ' |')
    new_section = '''### 4.1 实验一：评委更偏向有技能库的版本

四名成员分别负责一个题材，每题材4部训练、2部测试，共16部训练、8部测试。每部测试比较有库与空库版本，由另外3名成员和1个AI各选一次。逐票记录如下，剧名沿用原表简称。

| 测试作品 | 曾 | 余 | 马 | 韩 | AI选择 | 有库版本 | 有库票数（含AI） |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
''' + '\n'.join(raw_table_rows) + '''

“—”表示该成员是本剧训练者，回避评价，不计入票数。A/B仅是各作品内的匿名编号，不能把所有A或所有B视为同一条件；“有库版本”是揭盲标记，也不计票。

| 统计口径 | 结果 | 如何理解 |
| --- | --- | --- |
| 人工与AI合计偏好有库 | 22/32，68.75% | 32次选择中，22次选有库、10次选空库 |
| 仅人工偏好有库 | 17/24，70.83% | 剔除AI票后，人工仍更偏向有库 |
| 仅AI偏好有库 | 5/8，62.50% | AI在8部中选了5部有库版本 |
| 人机判断一致 | 18/24，75.00% | 将每个人工选择与同剧AI选择逐一比较 |
| 按人工多数判断，有库胜出 | 6/8，75.00% | 每部3名人工中，至少2人选有库的作品数 |

**有库版本获得更多支持，合计支持比为22∶10，即2.2∶1；这一方向在仅看人工时仍成立。** 但作品之间有差异：《闪》《家》的人工多数选择空库。

若把AI也计入每部的多数票，结果为**有库5胜、空库2胜、1部平票**；《退婚》为2∶2，不能强行判胜。逐票偏好率68.75%与按作品计算的胜场是不同口径；人机一致率75%也不等于AI测评准确率。

'''
    original = REPORT.read_text(encoding='utf-8')
    before, rest = original.split('### 4.1 ', 1)
    _, after = rest.split('### 4.2 ', 1)
    updated = before + new_section + '### 4.2 ' + after
    updated = updated.replace(
        '实验一缺逐票记录，且同一AI选择参与3次人机比较。',
        '实验一已补齐逐票记录，但仅8部作品，同一AI选择参与3次人机比较，人工评委也跨作品重复出现。')
    updated = updated.replace(
        '[实验一确认数据](analysis-output/data/user_confirmed_experiment1.json)',
        '[实验一逐票与统计](analysis-output/data/experiment1_votes_from_image.json)')
    assert '$' not in new_section and '![' not in new_section
    assert updated.split('### 4.2 ', 1)[1].split('## 5.', 1)[0] == original.split('### 4.2 ', 1)[1].split('## 5.', 1)[0]
    write(REPORT, updated)

    analysis_path = OUT / 'analysis-output/analysis-report.md'
    analysis = analysis_path.read_text(encoding='utf-8')
    analysis = analysis.replace('实验一依据用户最终确认的汇总；', '实验一依据用户汇总及新提供的逐票截图核算；')
    analysis = analysis.replace('缺少逐票明细、生成重复与独立外部评委。', '逐票明细已补齐；仍缺生成重复与独立外部评委。')
    marker = '\n## 逐票表补充核算\n'
    analysis = analysis.split(marker, 1)[0] + marker + '''
人工17/24（70.83%），AI 5/8（62.50%），合计22/32（68.75%），人机一致18/24（75%），均与原汇总相符。人工多数有库胜6/8；四票混合多数有库胜5、空库胜2、平1。《退婚》四票2:2，保留真实平票。人工单独偏好仍为正向，但并非每部作品有效。原始编号和空格按截图逐项保留，null表示训练者回避，不是漏评。
'''
    write(analysis_path, analysis)

    stats_path = OUT / 'analysis-output/stats-appendix.md'
    stats = stats_path.read_text(encoding='utf-8')
    start = stats.index('在同批严格二选一假设下')
    end = stats.index('实验二的主要评价单位', start)
    stats = stats[:start] + '''新增截图已给出全部逐票记录：人工支持有库17/24，AI支持有库5/8，两者合计22/32；人工与同剧AI一致18/24。此前仅凭汇总得到的AI支持4—7票、人工支持15—18票是历史代数范围，现已由实际5票与17票替代，不是置信区间。

按作品聚合：人工多数有库胜6/8、空库胜2/8；人机混合四票有库5胜、空库2胜、平1。人工全体一致支持有库的作品3/8。A/B含义随作品改变，有库标记不作为额外评委。未据简称猜测完整剧名或题材映射，因而不生成未经确认的逐题材排名。

各人工评委都评价6部：曾有库4/6、与AI一致6/6；余有库4/6、与AI一致4/6；马有库4/6、与AI一致3/6；韩有库5/6、与AI一致5/6。各人回避的作品不同，不能据此评定谁更准确或更专业。上述均为描述性计数，不构成独立的评委重复实验；本报告不增加kappa、置信区间或显著性检验。

''' + stats[end:]
    write(stats_path, stats)

    catalog_path = OUT / 'analysis-output/figure-catalog.md'
    catalog = catalog_path.read_text(encoding='utf-8')
    catalog = catalog.replace('图2 cs-fig02-votes-and-agreement：实验一22/32偏好率与18/24一致率。',
                              '图2 cs-fig02-votes-and-agreement：实验一22/32偏好率与18/24一致率，已用新增逐票截图核实。')
    catalog = catalog.replace('学术版正文只使用cs-fig前缀的五幅图。',
                              '当前正文仅保留流程图；实验结果按用户要求使用Markdown表格。其余图保留为历史分析附件。')
    write(catalog_path, catalog)

    write(OUT / '交付索引.md', '''# 实验报告与统计附件

主报告：[中文短剧双实验报告](实验报告.md)。本次只更新Markdown及统计证据，正文结果用表格呈现。

实验一已补齐[逐票记录与计算结果](analysis-output/data/experiment1_votes_from_image.json)，来源为用户提供的截图，原图副本保存在同目录。原[确认汇总](analysis-output/data/user_confirmed_experiment1.json)保留为历史记录；最新指标见[核验指标](analysis-output/data/verified_metrics.json)。

五幅图的PNG及PDF矢量源保留在analysis-output，正文仅引用流程图。此前整篇PDF和旧压缩包为历史版本，不代表本次Markdown修订；未增加训练、生成或质量评审。
''')

    qa_path = OUT / '报告验收.json'
    qa = read(qa_path)
    local_links = [x for x in re.findall(r'\]\(([^)]+)\)', updated) if not x.startswith(('https:', 'http:'))]
    assert all((OUT / x).exists() for x in local_links)
    qa.update({
        'current_report': REPORT.name,
        'latest_revision_scope': 'add experiment-1 vote table, recompute summaries, refresh evidence limitations',
        'latest_revision_other_sections_unchanged': False,
        'sections_outside_4_unchanged': False,
        'experiment1_vote_level_records_supplied': True,
        'experiment1_human_preference': '17/24 = 70.83%',
        'experiment1_ai_preference': '5/8 = 62.50%',
        'experiment1_human_majority': '6/8 = 75%',
        'experiment1_mixed_work_outcomes': 'skill 5, empty 2, tied 1',
        'experiment1_preference': '22/32 = 68.75%',
        'experiment1_agreement': '18/24 = 75%',
        'raw_table_and_reveal_labels_visually_checked': True,
        'experiment2_scores_and_prose_unchanged': True,
        'original_aggregate_results_confirmed': True,
        'results_tables': 4,
        'local_markdown_links_checked': len(local_links),
        'current_chinese_characters': len(re.findall(r'[\u4e00-\u9fff]', updated)),
        'latest_revision_other_sections_unchanged_reason': 'limitations and evidence links updated with newly available votes',
    })
    write(qa_path, qa)
    manifest_path = OUT / '交付文件校验值.json'
    manifest = read(manifest_path)
    stale = 'reports/skill_training_20261201/2026-12-01--skill-training--r01--failure-analysis.md'
    if not (ROOT / stale).exists():
        manifest.pop(stale, None)
    changed = [REPORT, raw_path, source_copy, metrics_path, analysis_path, stats_path,
               catalog_path, OUT / '交付索引.md', qa_path, Path(__file__)]
    for file in changed:
        manifest[file.relative_to(ROOT).as_posix()] = sha(file)
    write(manifest_path, manifest)
    print(json.dumps({'report': str(REPORT), 'totals': totals, 'rates': rates,
                      'per_rater': per_rater, 'checks_passed': True}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
