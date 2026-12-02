"""Reveal only after explicit user instruction, preserving all blind scores."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import statistics

import codex_blind_review as review

EXP = review.EXP
NAMES = {'empty': '空库', 'nixi_baseline': 'nixi库', 'combined': '合并库'}
ORDER = ['大婚当日', '装穷提亲，娶到全家嫌弃的她', '奶奶有我暖余生', '进个城，就和大佬闪婚了']


def read(p): return json.loads(p.read_text(encoding='utf-8'))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes((json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode())
def fmt(v): return str(Decimal(str(v)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))


def main():
    review.check_lock()
    scorelock = read(EXP/'评分锁定.json')
    for name, digest in scorelock['score_files'].items():
        assert sha(EXP/'blind_reviews'/name) == digest
    for name, digest in scorelock['audited_amendments'].items():
        assert sha(EXP/'blind_reviews'/name) == digest
    key = read(EXP/'private/three_arm_writer_v1/勿打开_三组分配密钥.json')
    commit = read(EXP/'三组盲评_分组承诺.json')
    assert hashlib.sha256(json.dumps(key, sort_keys=True, ensure_ascii=False).encode()).hexdigest() == commit['sha256']
    assert len(key['jobs']) == 12
    for job in key['jobs']:
        title, label = job['work'], job['label']
        assert key['allocations'][title][label] == job['condition']
        rows = [(EXP/'private/three_arm_writer_v1/jobs'/job['id']/'scripts'/f'ep{n:03}.txt').read_text(encoding='utf-8').strip() for n in range(1,11)]
        published = EXP/'blind_materials'/f'{title}_{label}_1-10集.txt'
        assert published.read_text(encoding='utf-8') == title+' · '+label+'版\n\n'+'\n\n'.join(rows)+'\n'
    summary = read(EXP/'analysis-output/data/anonymous_summary.json')
    by_work = {t: {c: summary['works'][t]['variants'][l]['mean'] for l,c in key['allocations'][t].items()} for t in ORDER}
    overall = {c: statistics.mean(v[c] for v in by_work.values()) for c in NAMES}
    path = EXP/'揭盲记录.json'
    stamp = datetime.now(timezone(timedelta(hours=8))).isoformat()
    record = {'revealed_at': stamp, 'authorization': '用户明确要求：揭露一下答案',
              'score_lock_sha256': sha(EXP/'评分锁定.json'), 'scores_locked_at': scorelock['locked_at'],
              'score_files_unchanged': True, 'allocation_commitment_verified': True,
              'published_scripts_match_private_jobs': True, 'commitment_sha256': commit['sha256'],
              'allocations': key['allocations'], 'condition_names': NAMES, 'original_six_dimension_by_work': by_work,
              'original_six_dimension_equal_work_means': overall, 'new_quality_scores_generated_here': False}
    if path.exists():
        previous = read(path)
        assert previous['allocations'] == record['allocations']
        record['revealed_at'] = previous['revealed_at']
    write(path, record)
    table = ['| 剧本 | A | B | C |', '|---|---|---|---|']
    results = ['| 剧本 | 空库 | nixi库 | 合并库 |', '|---|---:|---:|---:|']
    for title in ORDER:
        table.append('| '+' | '.join([title]+[NAMES[key['allocations'][title][l]] for l in 'ABC'])+' |')
        results.append('| '+' | '.join([title]+[fmt(by_work[title][c]) for c in NAMES])+' |')
    results.append('| 四部等权均分 | '+' | '.join(fmt(overall[c]) for c in NAMES)+' |')
    report = '# 三组测试揭盲\n\n评分在揭盲前锁定。分组承诺、评分哈希及全部12份公开匿名稿与实际生成任务均核验通过；原始盲评分数未改。\n\n'
    report += '\n'.join(table)+'\n\n## 原六维盲评按真实方案汇总\n\n'+'\n'.join(results)
    report += '\n\nnixi库在大婚当日、奶奶有我暖余生得分较高；合并库在装穷提亲、进个城得分较高，各两部。相对空库，四部等权均分nixi高'+fmt(overall['nixi_baseline']-overall['empty'])+'分，合并库高'+fmt(overall['combined']-overall['empty'])+'分；合并比nixi低'+fmt(overall['nixi_baseline']-overall['combined'])+'分。这里仍是原来六维、满分100分的结果，不是用户随后指定的五项各5分评分。\n\n每作品每方案仅一次生成、单一评委。分差是本次描述，不给显著性或稳定提升结论。原匿名报告与锁定文件保持原样，作为揭盲前历史记录。新五项标准将另存并注明揭盲后复评，避免混淆。\n'
    (EXP/'揭盲结果.md').write_bytes(report.encode())
    for name in ['status.json', '当前进程断点.json']:
        state = read(EXP/name)
        state.update(allocation_revealed=True, allocation_revealed_at=record['revealed_at'], reveal_record='揭盲记录.json')
        if 'future_unblinding' in state: state['future_unblinding']='已按用户要求完成'
        write(EXP/name, state)
    write(EXP/'揭盲文件校验值.json', {n: sha(EXP/n) for n in ['揭盲记录.json','揭盲结果.md']})
    print('分组及原评分核验通过；揭盲记录已保存，原始评分未修改。')


if __name__ == '__main__': main()
