"""Aggregate already locked Codex judgments; never read the allocation key.

No model calls and no algorithmic quality scoring. All arithmetic derives from
the 120 evidence-backed ratings supplied by Codex before this program runs.
"""
from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import io
import itertools
import json
from pathlib import Path
import re
import statistics as st
import zipfile

import codex_blind_review as review
import run_flash_three_arm_test as writer

EXP = review.EXP
OUT = EXP / 'analysis-output'
TITLES = ['大婚当日', '装穷提亲，娶到全家嫌弃的她', '奶奶有我暖余生', '进个城，就和大佬闪婚了']
METRICS = review.METRICS
ZH = ['提纲忠实度', '对白', '冲突', '人物', '可拍性', '情感']
WEIGHTS = review.WEIGHTS


def read(p):
    return json.loads(p.read_text(encoding='utf-8'))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def text(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes((value.rstrip() + '\n').encode('utf-8'))


def save(p, value):
    text(p, json.dumps(value, ensure_ascii=False, indent=2))


def fmt(x, digits=2):
    return str(Decimal(str(x)).quantize(Decimal(10) ** -digits, rounding=ROUND_HALF_UP))


def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat()


def link(label, p):
    return f'[{label}]({p.as_posix()})'


def validate():
    review.check_lock()
    writer.verify_frozen()  # Reads only frozen shared inputs, pools and hashes.
    frozen = read(EXP / '生成参数_三组共用_生成前锁定.json')
    assert frozen['thinking'] == {'type': 'disabled'}
    assert sha(Path(writer.__file__)) == frozen['runner_sha256']
    lock = read(EXP / '评分锁定.json')
    assert lock['allocation_revealed'] is False
    assert sha(EXP / '匿名材料_评审前锁定.json') == lock['anonymous_material_lock_sha256']
    for rel, digest in lock['score_files'].items():
        assert sha(EXP / 'blind_reviews' / rel) == digest
    for rel, digest in lock['audited_amendments'].items():
        assert sha(EXP / 'blind_reviews' / rel) == digest
    scores = {}
    seen = set()
    for title in TITLES:
        d = read(EXP / 'blind_reviews' / (title + '.json'))
        packet = review.packet(title)
        assert d['metrics'] == METRICS and d['weights'] == WEIGHTS
        assert len(d['rows']) == 30
        for row in d['rows']:
            n, label = row['episode'], row['label']
            assert (title, n, label) not in seen
            seen.add((title, n, label))
            body = packet['episodes'][n-1]['versions'][label]
            assert row['source_script_sha256'] == hashlib.sha256(body.encode()).hexdigest()
            assert re.sub(r'\s+', '', row['quote']) in re.sub(r'\s+', '', body)
            assert len(row['scores']) == 6
            assert all(0 <= x <= 10 and x*2 == round(x*2) for x in row['scores'])
            assert round(sum(x*w/10 for x, w in zip(row['scores'], WEIGHTS)), 2) == row['total']
        scores[title] = d['rows']
    assert len(seen) == 120
    with zipfile.ZipFile(EXP / '十二份匿名剧本_ABC_四部测试.zip') as z:
        assert z.testzip() is None
        names = z.namelist()
        assert len([n for n in names if n.endswith('.txt')]) == 12
        material = read(EXP / '匿名材料_评审前锁定.json')
        for name, digest in material['scripts'].items():
            assert hashlib.sha256(z.read(name)).hexdigest() == digest
        assert not any('密钥' in n or 'private' in n for n in names)
    return scores, lock


def summarize(scores):
    summary = {'primary_metric': '生成前锁定的六维加权100分总分',
               'direction': 'higher_is_better', 'generation_replicates_per_work_arm': 1,
               'judges': 1, 'episodes_are_independent_replicates': False,
               'labels_independent_per_work': True, 'allocation_revealed': False,
               'confidence_intervals': None, 'p_values': None,
               'inferential_blocker': 'No repeated generation or independent judge replication; serial episodes are correlated.',
               'works': {}}
    for title, rows in scores.items():
        variants = {}
        by_label = {l: sorted([r for r in rows if r['label'] == l], key=lambda r: r['episode']) for l in 'ABC'}
        for l, rs in by_label.items():
            values = [r['total'] for r in rs]
            variants[l] = {'n_episodes': 10, 'mean': st.mean(values), 'sd_ddof_1': st.stdev(values),
                           'median': st.median(values), 'minimum': min(values), 'maximum': max(values),
                           'dimension_means_0_to_10': dict(zip(METRICS, [st.mean(r['scores'][j] for r in rs) for j in range(6)])),
                           'episode_scores': values}
        pairs = {}
        for a, b in itertools.combinations('ABC', 2):
            ds = [x['total']-y['total'] for x, y in zip(by_label[a], by_label[b])]
            pairs[f'{a}-{b}'] = {'mean_raw_difference_points': st.mean(ds),
                                 'a_higher_episode_count': sum(x > 0 for x in ds),
                                 'tie_episode_count': sum(x == 0 for x in ds),
                                 'b_higher_episode_count': sum(x < 0 for x in ds)}
        ranking = sorted('ABC', key=lambda l: variants[l]['mean'], reverse=True)
        top_eps = {'A': 0, 'B': 0, 'C': 0, 'tied_episode_count': 0}
        for n in range(10):
            best = max(by_label[l][n]['total'] for l in 'ABC')
            winners = [l for l in 'ABC' if by_label[l][n]['total'] == best]
            if len(winners) > 1:
                top_eps['tied_episode_count'] += 1
            for l in winners:
                top_eps[l] += 1
        summary['works'][title] = {'variants': variants, 'ranking_by_mean': ranking,
                                   'top_minus_second_points': variants[ranking[0]]['mean']-variants[ranking[1]]['mean'],
                                   'pairwise_descriptive_comparisons': pairs,
                                   'episodes_at_top_including_ties': top_eps}
    return summary


def export_rows(scores, summary):
    data = OUT / 'data'
    data.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO(newline='')
    w = csv.writer(buf)
    w.writerow(['work', 'episode', 'label', *METRICS, 'weighted_total_100', 'quote', 'note', 'source_script_sha256'])
    for title in TITLES:
        lines = [f'# {title}：Codex匿名逐集评分', '',
                 '每维0–10分；总分100。每集均先读A/B/C，再对照共同大纲。字母身份尚未揭晓。', '',
                 '| 集 | 版 | 忠实度 | 对白 | 冲突 | 人物 | 可拍性 | 情感 | 总分 |',
                 '|---:|:---:|---:|---:|---:|---:|---:|---:|---:|']
        for row in scores[title]:
            w.writerow([title, row['episode'], row['label'], *row['scores'], row['total'], row['quote'], row['note'], row['source_script_sha256']])
            lines.append('| ' + ' | '.join(map(str, [row['episode'], row['label'], *row['scores'], row['total']])) + ' |')
        lines.extend(['', '## 原文证据与理由', ''])
        for row in scores[title]:
            lines.extend([f"### 第{row['episode']}集 · {row['label']}版 · {fmt(row['total'])}分", '',
                          '> ' + row['quote'], '', row['note'], ''])
        text(OUT / '逐集证据' / f'{title}_ABC评分.md', '\n'.join(lines))
    (data / 'anonymous_episode_scores.csv').write_bytes(('\ufeff' + buf.getvalue()).encode('utf-8'))
    save(data / 'anonymous_summary.json', summary)


def usage_and_stage5():
    current = read(EXP / '测试生成_API用量.json')
    before = read(EXP / '第5步_开始前用量快照.json')
    delta = {k: current[k]-before[k] for k in ['successful_responses', 'prompt_tokens', 'completion_tokens']}
    delta['by_stage'] = {k: current['by_stage'].get(k, 0)-before['by_stage'].get(k, 0) for k in set(current['by_stage']) | set(before['by_stage'])}
    delta.update(requested_model=current['requested_model'], thinking={'type': 'disabled'},
                 all_requests_thinking_disabled=current['all_requests_thinking_disabled'],
                 accepted_writer_batches=16, writer_format_retries=1,
                 retry_reason='首个三集批次集号序列未通过校验；相同提示与预算内重试，不做内容优选。',
                 billing_note='中转商账单为准；这里只记录返回的token用量。')
    assert delta['successful_responses'] == 21 and delta['by_stage']['reconstruct'] == 17
    save(EXP / '第5步_API用量.json', delta)
    prior = read(EXP / '阶段3API用量.json')
    formal = read(EXP / '阶段3_原代码提取_API用量.json')
    all_success = prior['total_successful_responses_including_initial_probe']+formal['successful_responses']+current['successful_responses']
    all_input = prior['total_prompt_tokens_including_initial_probe']+formal['prompt_tokens']+current['prompt_tokens']
    all_output = prior['total_completion_tokens_including_initial_probe']+formal['completion_tokens']+current['completion_tokens']
    usage = {'all_successful_responses_including_superseded_attempts': all_success,
             'all_prompt_tokens': all_input, 'all_completion_tokens': all_output,
             'formal_upstream_outline_responses': formal['successful_responses'],
             'formal_upstream_outline_prompt_tokens': formal['prompt_tokens'],
             'formal_upstream_outline_completion_tokens': formal['completion_tokens'],
             'writing_and_routing_including_probe': current,
             'earlier_superseded_responses': prior['total_successful_responses_including_initial_probe'],
             'interrupted_request_without_response': prior['interrupted_request_without_response'],
             'unreturned_request_billing': prior['unreturned_request_billing'],
             'thinking': {'type': 'disabled'},
             'codex_review_external_api_calls': 0,
             'billing_note': '只合计DeepSeek接入方已返回用量，未包含Codex会话本身的额度；不据此计算人民币账单。'}
    save(EXP / '最终_API用量汇总.json', usage)
    chars = sum(len(re.findall(r'[\u4e00-\u9fff]', e['versions'][l]))
                for title in TITLES for e in review.packet(title)['episodes'] for l in 'ABC')
    stage4chars = read(EXP / '第4步_描述性统计.json')['total_han_characters']
    description = {'total_versions': 12, 'total_episode_versions': 120,
                   'total_han_characters_in_episode_bodies': chars,
                   'stage5_versions': 4, 'stage5_episode_versions': 40,
                   'stage5_han_characters_in_episode_bodies': chars-stage4chars,
                   'word_count_is_quality_metric': False}
    save(EXP / '第5步_描述性统计.json', description)
    text(EXP / '第5步_三组全部生成完成.md', f'''# 三组全部生成完成

四部作品三组共12版、120集已完成。第5步新增4版40集，16个写作批次均通过验收。全部生成稿按预先规则直接纳入评审，未因内容优劣重新生成或挑选。

本步21次成功响应：4次卡片路由、17次写作响应，其中1次因集号序列不正确而按同一格式重试预算重试，最终接受16个批次。新增输入{delta['prompt_tokens']:,}、输出{delta['completion_tokens']:,} token。写作与路由累计58次响应，所有请求关闭thinking，所有返回思考字段为空。

共同大纲、姓名表、技能库快照、写作提示和参数在生成期保持冻结。内容上下文仅有共同输入、所选卡片和本版之前生成的内容。完整上下文核对见第5步_验收.json。字符数只作产物体量说明，不参与质量评分。

同作品A/B/C固定，不同作品独立随机；匿名材料已导出，不公开分配密钥。最终采用Codex盲评。
''')
    return usage, description


def make_figures(summary):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.font_manager import FontProperties
    import numpy as np
    font = FontProperties(fname=r'C:\Windows\Fonts\msyh.ttc')
    plt.rcParams.update({'font.family': font.get_name(), 'axes.unicode_minus': False,
                         'pdf.fonttype': 42, 'font.size': 10})
    dest = OUT / 'figures'
    dest.mkdir(parents=True, exist_ok=True)
    short = ['大婚当日', '装穷提亲，娶到全家嫌弃的她', '奶奶有我暖余生', '进个城，就和大佬闪婚了']
    colors = ['#277C8E', '#BD671B', '#7352A0']
    fig, axs = plt.subplots(2, 2, figsize=(12, 8), constrained_layout=True)
    fig.suptitle('四部剧的匿名版本评分：圆点为分集，菱形为10集均分', fontsize=14)
    for ax, title, display in zip(axs.flat, TITLES, short):
        for i, label in enumerate('ABC'):
            v = summary['works'][title]['variants'][label]
            jitter = np.linspace(-.11, .11, 10)
            ax.scatter(i+jitter, v['episode_scores'], color=colors[i], alpha=.6, s=29)
            ax.scatter(i, v['mean'], color='black', marker='D', s=47, zorder=4)
            ax.annotate(fmt(v['mean']), (i, max(v['episode_scores'])+3), ha='center', fontsize=10)
        ax.set_title(display, fontsize=11)
        ax.set_xticks(range(3), list('ABC'))
        ax.set_xlim(-.5, 2.5)
        ax.set_ylim(0, 100)
        ax.set_ylabel('锁定权重总分 / 100')
        ax.grid(axis='y', alpha=.2)
        ax.spines[['right', 'top']].set_visible(False)
    for ext in ['png', 'pdf']:
        fig.savefig(dest / f'figure-01-anonymous-comparison.{ext}', dpi=190)
    plt.close(fig)
    fig, axs = plt.subplots(2, 2, figsize=(14, 7.7), constrained_layout=True)
    fig.suptitle('六维均分分解（每维0–10分；字母仅在本剧内有效）', fontsize=14)
    for ax, title, display in zip(axs.flat, TITLES, short):
        matrix = np.array([[summary['works'][title]['variants'][l]['dimension_means_0_to_10'][m] for m in METRICS] for l in 'ABC'])
        im = ax.imshow(matrix, vmin=0, vmax=10, cmap='YlGnBu', aspect='auto')
        for y in range(3):
            for x in range(6):
                ax.text(x, y, fmt(matrix[y, x]), ha='center', va='center', color='white' if matrix[y, x] >= 6.7 else 'black', fontsize=10)
        ax.set_xticks(range(6), ZH, rotation=18, ha='right')
        ax.set_yticks(range(3), list('ABC'))
        ax.set_title(display, fontsize=11)
    fig.colorbar(im, ax=list(axs.flat), shrink=.76, label='分项均分 / 10')
    for ext in ['png', 'pdf']:
        fig.savefig(dest / f'figure-02-dimension-breakdown.{ext}', dpi=190)
    plt.close(fig)


def write_reports(summary, usage):
    table = ['| 剧本 | A均分 ± SD | B均分 ± SD | C均分 ± SD | 本次均分最高 | 与第二名差值 |',
             '|---|---:|---:|---:|:---:|---:|']
    for title, info in summary['works'].items():
        vals = [f"{fmt(info['variants'][l]['mean'])} ± {fmt(info['variants'][l]['sd_ddof_1'])}" for l in 'ABC']
        table.append('| ' + ' | '.join([title, *vals, info['ranking_by_mean'][0], fmt(info['top_minus_second_points'])]) + ' |')
    main_table = '\n'.join(table)
    text(OUT / 'data' / 'exact_summary_table.md', main_table)
    quality = '''## 四部剧的文本发现

### 大婚当日

本次均分C 78.20、B 77.10、A 75.90，C比B高1.10分。C保留第2集通话未结束的状态，第5集用听到玉镯价值后“目光不自觉往地上碎片扫了一眼”承接柳如烟心虚。A第3集已让霍云亭喝止、全厅回应，第5集又明确看见秦岚，却仍等待母亲和事后辨认声音，连续性受损。A第10集的选择停顿与六年未归信息较充分，本集得分反而最高，不能说C每集都更好。三个版本都较依赖直接身份声明和反派狠话，人物层次没有形成悬殊差距。

### 装穷提亲，娶到全家嫌弃的她

本次均分B 82.20、A 81.90、C 80.48。B与A仅差0.30分，属于很弱的偏好。B第5集“舍得是舍不得。可东西哪有活人要紧”保留遗物价值与救人的冲突；A第3集“原来我也可以说一句不愿意”配合追到门口，更清楚保留本人选择和姐妹顺序。B也持续把雪晴写成年长姐姐，第3集因此落后A。A第1集把两千万元股份换成“两成股份”，C第3集同时出现姐姐和妹妹，都是事实问题。第9集三版同分，感情落点相近。未因未指定汉字的Fengda音译扣分，纠正记录已归档。

### 奶奶有我暖余生

本次均分B 85.33、C 84.35、A 81.03，B比C高0.98分、比A高4.30分。A第3集把警局登记、流言及电视惊吓提前复制进来，漏掉逼签产权协议和三年养老金账本，第4集又重复同段事件；这是本次最明显的整段连续性缺口。B第8集让孩子实际说出“别打我奶奶！”，再让群众惊讶其开口；A/C只写群众说会说话，未给男孩任何可听台词。后一点的起点是共同大纲隐含开口却未写原话，属于B完成了必要剧本化，而非把其他版本说成编错了原句。C第5集递糖后再推回握手、第7集请孩子点头支持重拾手艺，情绪动作有具体优点。

### 进个城，就和大佬闪婚了

本次均分B 83.75、A 83.30、C 82.75，B与A差0.45分。B第6集的来回问答与第7集改名内心段落较完整，第9集“腰背不自觉地挺直了些”使自信恢复可拍。B并非始终更稳：第1集新增拿走保安手机，第2集却仍称没有手机；第5集身份把柄施压方向也混乱。A第4集白布包被带走、男主却仍留格子布，道具来历不连贯。C第10集保留“一张卡或凭证”，未给拍摄确定道具；第9集未说完赌咒就被眼神压住，下一集反悔的铺垫较弱。三版第10集同样有十倍出售的反转，差距主要在细节执行。
'''
    original = Path(writer.ROOT) / 'upstream/skill-training-main/prompts/loss.md'
    flow = Path(writer.ROOT) / 'upstream/skill-training-main/skilltrain/workflows/s3_loss.py'
    notes_links = '\n'.join('- ' + link(t + '逐集评分与证据', OUT / '逐集证据' / f'{t}_ABC评分.md') for t in TITLES)
    report = f'''# 四部测试剧本：三组匿名盲评

12版、120集均已生成并由Codex逐集评审；120项评分、原文引句和文件校验值已锁定。方案身份未揭晓。本报告只比较匿名文本，不把字母对应到任何技能库。

## 本次比较与数字结果

每部剧比较空库、nixi原库、四人合并库各一次生成，独立随机映射A/B/C；同一剧内字母固定。问题是同一冻结大纲下，哪些匿名稿执行得更好。主指标为生成前已锁定的六维加权总分，10集等权取均值，越高越好。

{main_table}

SD是同一版10集分数的样本标准差，用于描述集间起伏；不是均分的标准误或置信区间。四部剧字母各自打乱，禁止把跨剧所有B或C当作同一种方案。三部剧前两名分差不足1分，另一部差1.10分；本次可以给出文本偏好，尚不能认定某技能库稳定优于其他方案。

![分集与均分对比](figures/figure-01-anonymous-comparison.png)

图中圆点是10个相关剧集的分数，黑色菱形是均分；不画推断误差线。应注意多数点接近，奶奶A的第3—4集出现明显下落。这个图提醒我们区分局部连续性失误和普遍文风优势。

## Codex采用的标准

提纲忠实度20、对白20、冲突20、人物15、可拍性15、情感10。每维0—10分，允许0.5分步进，总分为各维分数乘权重再除10。忠实度看因果、关系、物件和揭晓时点；对白看口语、目的和潜台词；冲突看行动是否改变条件；人物看选择与行为连续性；可拍性看动作、空间和道具执行；情感看处境与关系累积。长度和场次数量不直接变成质量分。

大纲未确定的内容不借原稿记忆自行补成唯一正确答案。比如Liuhe和Fengda只给英文时，不因中文音译不同扣分；创作台词允许补足大纲隐含的行动。评审先对同集三版阅读，按匿名材料逐项给分，每项至少一处原句与说明，程序仅校验引文和算术。

![六维均分](figures/figure-02-dimension-breakdown.png)

分项图展示忠实度与其他写作维度的区别。奶奶A的低分包含整集错位，不能自动解释成语言能力更差；其他作品的对白和冲突分数更接近。后续方案判断应检查各维及原文依据，不能只盯最高均分。

{quality}

## 原代码的比较标准

原仓库 {link('prompts/loss.md', original)} 与 {link('s3_loss.py', flow)} 把人类原稿和重构稿交给模型作定性差异分析。重点是口语特征、每句承载的信息与潜台词、动作具体程度、信息释放及离场节奏、物件和环境的运用，并允许其他实质发现。要求先描述双方实际写法，再判断此处效果；双方原句举证；不预设人类一定更好或模型一定更啰嗦；忽略排版。

它没有固定百分制、这六项权重或三组匿名胜率。模板假设两稿覆盖相同事件，明确要求忽略剧情差异，输出是供技能更新使用的英语报告。本次保留其文本证据思路，并采用预先锁定的六维评分和剧情连续性检查，防止新增或漏写剧情被误认成写作技法改善。这里没有把本次分数伪称为论文原指标，也没有重新跑训练loss来替代匿名判断。

## 每一步由谁完成

| 环节 | 执行者 | 本次处理 |
|---|---|---|
| 原稿读取、拆集、冻结与哈希 | Codex调度本地程序 | 40集共同输入，三组共用 |
| 重度大纲提取 | DeepSeek Flash 1017 | 原代码及原heavy提示；全部请求关闭thinking |
| 大纲事实核对 | Codex | 23集63处显式勘误，原始模型稿另存，修订后的共同副本冻结 |
| 依description选技巧/题材卡 | DeepSeek Flash 1017 | 通用卡程序全量加载；稳定ID校验；关闭thinking |
| 三组连续重构 | DeepSeek Flash 1017 | 同一提示/参数，仅读大纲、选卡及本版上下文；关闭thinking |
| 完整性审计、打乱与匿名导出 | Codex调度本地程序 | 核对集号、上下文和快照；不按内容优劣挑稿 |
| 匿名写作质量测评 | Codex | 当前会话实际阅读并给分；未再调用DeepSeek评委 |
| 算分、统计、作图、封存 | Codex调度本地程序 | 不从长度或程序规则生成主观分数 |

DeepSeek请求模型名为deepseek-flash-1017；服务返回过deepseek-v4-1-flash-261017与deepseek-v4.1-flash-1017两种标识。请求参数相同不等于已独立验证服务端模型权重完全相同。本次生成后没有调整技能库或按评审重写稿件。

## 统计边界与下一步证据

每作品每方案只有1次生成、只有1名Codex评委，10集处于同一故事与连续上下文，不能当成10次独立试验。不给p值、置信区间或“显著提升”结论。当前会话之前参与过原稿和大纲核对；匿名的是方案身份，并非完全未接触参考文本的新评委。已通过英译专名纠正记录约束这类记忆干扰，但仍是限制。

大纲经事实核对仍可能有隐含动作或语义空缺；三组共享同一输入，结果同时反映补全缺口和写作执行。生成顺序为前两组后合并组，没有平衡时间顺序。卡片数和实际载入长度不同也是技能方案本身的组成部分，现结果不能分离选卡、卡片内容与提示长度的独立贡献。

本次允许的结论是某剧某匿名稿在本次锁定标准下均分较高，并有具体可定位的原因。若要判断nixi或合并库是否稳定有效，应在本次评分锁定后经用户要求揭盲，再按真实方案汇总4部作品；需要额外多次独立生成与独立评审来判断稳定性。本报告不重新生成数据、不揭示身份。

## 可采用的结论候选

| 候选 | 证据 | 允许表述 | 禁止更强表述 | 不确定性与后续检查 | 决定 |
|---|---|---|---|---|---|
| 本次匿名偏好 | 锁定120项评分与上表 | 大婚C、其他三剧B的本次均分最高 | 某技能库普遍优胜；跨剧B同一方法 | 身份独立随机；揭盲前不作方案效果归因 | 保留为描述 |
| 奶奶A存在明显错集 | 第3集逐集证据及第4集重复 | 本次A的连续性失误拉低均分 | 所属方案必然不擅长亲情剧 | 单次输出；需独立复现 | 保留局部发现 |
| 奶奶B落实开口转折 | 第8集别打我奶奶与群众反应 | 本次B把大纲隐含动作写成可听台词 | B的整个技巧体系已验证更好 | 共同大纲自身有缺口；人工复评该转折 | 保留局部发现 |
| 方案稳定提升 | 当前仅1次生成/单评委 | 当前证据不足以判断 | 合并库显著优于空库或nixi | 揭盲、增加生成重复和独立评委 | 暂缓 |

## 用量与交付

当前三组写作/路由及探针共58次成功响应，输入869,315、输出96,852 token。第5步有1次集号格式重试，未按内容质量挑稿。正式原代码大纲另40次响应，输入61,237、输出29,138 token。包括弃用的大纲尝试，本次累计{usage['all_successful_responses_including_superseded_attempts']}次已返回响应，输入{usage['all_prompt_tokens']:,}、输出{usage['all_completion_tokens']:,} token；另有1次中断无响应的早期请求，是否计费须查接入方账单。Codex会话额度不包含在这些DeepSeek用量中。

- {link('12份匿名剧本ZIP', EXP / '十二份匿名剧本_ABC_四部测试.zip')}
- {link('四部共同大纲ZIP', EXP / '四部测试剧本_共同大纲_原代码提取核对版.zip')}
- {link('120项评分CSV', OUT / 'data/anonymous_episode_scores.csv')}
- {link('全部原始评分JSON与锁定记录', EXP / '评分锁定.json')}
- {link('统计附录', OUT / 'stats-appendix.md')}
- {link('API用量汇总', EXP / '最终_API用量汇总.json')}

{notes_links}
'''
    text(OUT / 'analysis-report.md', report)
    pairs = ['| 作品 | 差值方向 | 均分差/100 | 前者较高集数 | 同分集数 | 后者较高集数 |',
             '|---|:---:|---:|---:|---:|---:|']
    for t, info in summary['works'].items():
        for pair, v in info['pairwise_descriptive_comparisons'].items():
            pairs.append('| ' + ' | '.join(map(str, [t, pair, fmt(v['mean_raw_difference_points']), v['a_higher_episode_count'], v['tie_episode_count'], v['b_higher_episode_count']])) + ' |')
    text(OUT / 'stats-appendix.md', f'''# 统计附录：匿名描述性比较

问题：相同冻结大纲和姓名表下，同作品三个匿名稿的本次质量得分有何差异。主指标、权重和评分锚点均在生成前冻结。分析单位为作品内的一次完整10集生成；逐集分数是相关的组成部分。

作品4部，真实条件3个，每作品每条件生成重复数1，评委数1；12版共120项分集评分，无缺失，无重复，全部有原文引句。分数越高越好。每版的10集总分作算术均值，SD使用ddof=1，极值/中位数和分项原值保存在data/anonymous_summary.json。尺度为预先定义的主观评分，不等于客观收益或受众效果。

{main_table}

## 成对原始差值与逐集描述

以下计数不作为独立试验胜率或二项检验样本；只描述同故事的对应集数。差值均为表中前者减后者，单位是总分百分点。

{chr(10).join(pairs)}

## 为什么不作显著性推断

没有生成重复，不能估计模型随机生成导致的方案方差；一名评委也不能估计评委间一致性。连续剧情共享人物、前文和写作上下文，独立性不成立。故不做逐集t检验、Wilcoxon、二项检验或把120行bootstrap为独立样本；不计算p值、95%CI、标准化d或Hedges g。正态性检验不能修复独立性缺失，因此不以通过正态性检验作为推断授权。SD仅代表本版集间变化，不是均分置信区间。报告原始分差作为描述性量级，不宣称因果效应。

没有进行假设检验，所以多重比较校正不适用；所有12个作品内成对描述均完整列出，未只筛选有利项。未计算跨作品A/B/C总均值，因为字母独立随机，不代表同一方法。当前无方案身份汇总，亦无稳定方法优胜结论。

## 公平性与来源

共同大纲、姓名表、库快照、提示及参数均校验；每组只接收自己的此前稿件。服务端返回过两种允许的Flash1017标识，未独立核验底层权重。同一预算允许格式失败重试，第5步发生一次集号格式失败，最终16个批次全收；未进行主观质量重抽。生成顺序未平衡。库内容、路由和上下文长度形成一个整体方案，无法单独归因到某张卡。

当前Codex会话做过事实核对，因此盲法仅屏蔽条件身份。所有主观判断在读取方案分配前锁定；程序验证字面引句、六维范围与总分算术，没有根据字符数生成质量分。一次Fengda音译扣分被撤销并单独保存before/after，已纳入锁定哈希；中文专名未确定时不强行对照原稿记忆。

## 解读边界

本次均分排序可以作为这12份稿件的描述性偏好。三部前两名分差小于1分，不足以宣称稳定胜出。奶奶A的错集可具体定位，但仍然只是一次输出。要作真实方案归因，须在评分封存后按用户要求揭盲；要作可重复的提升判断，还需独立生成重复、独立评委和预先约定的聚合单位。当前不追加调用，不因结果挑选新稿。
''')
    text(OUT / 'figure-catalog.md', '''# 图表说明与解释检查

## figure-01-anonymous-comparison.png / .pdf

用途：呈现每剧三版的总分位置与集间分散，避免只展示最高均分。数据为data/anonymous_episode_scores.csv的120项锁定评分和summary中的均值。横轴是本剧A/B/C，纵轴是0—100分；圆点为集，黑色菱形为10集均分。横向轻微平移仅防重叠，没有统计意义。没有误差条、CI或显著性标注。

应注意：多数分数相近，奶奶A第3—4集明显低于自身其他集。本图让后续核查聚焦于具体连续性缺陷，而非从均分武断归因文风。阅读时确认各面板字母身份独立、低点回到逐集引文核验、不把10点当独立生成重复。限制：单次生成/单一评委，不支持总体方法优胜。

## figure-02-dimension-breakdown.png / .pdf

用途：区分故事执行与语言、冲突、人物、可拍性及情感等维度，防止总分遮盖原因。每格为本剧本版10集的对应维度均值，0—10分，统一色阶并给精确数字；不是加权后的贡献。数据为data/anonymous_summary.json。

应注意：奶奶A的连续性缺失影响忠实度；其他维度较接近。这个分解约束结论：低总分不能直接解释成所有写作能力更差。阅读时用锁定权重还原总分，结合引文判断哪项差异有实际意义，不把小数差或颜色深浅当显著性。限制：维度不是相互独立变量，单评委标尺有主观性，跨剧字母不可当同一条件。

## 导出与数值

PNG为屏幕阅读版，PDF为可导出的矢量图。坐标尺度统一；无推断误差条。精确总分汇总见data/exact_summary_table.md，完整机器数值见data/anonymous_summary.json。两个图都只汇总预先锁定的Codex评分，不生成新的质量判断。
''')


def finalize_status(summary, usage, description):
    # Keep the user's requested pause checkpoint as history rather than erase it.
    checkpoint = EXP / '当前进程断点.json'
    previous = read(checkpoint) if checkpoint.exists() else None
    if previous and not previous.get('completed'):
        history = EXP / '进程记录/20261130_暂停时断点.json'
        if not history.exists():
            history.parent.mkdir(parents=True, exist_ok=True)
            history.write_bytes(checkpoint.read_bytes())
    save(checkpoint, {'saved_at': now(), 'completed': True, 'reason': '恢复后完成三组匿名评审与报告',
                      'generated_scripts': 12, 'generated_episodes': 120, 'generation_complete': True,
                      'blind_scored_episode_versions': 120, 'scores_locked': True,
                      'allocation_revealed': False, 'active_api_processes': 0,
                      'credentials_cleared': True, 'report': 'analysis-output/analysis-report.md',
                      'pending_generation_or_scoring': None, 'future_unblinding': '仅用户明确要求后执行'})
    status = read(EXP / 'status.json')
    status.pop('pause_reason', None)
    status.update(stage=6, phase='anonymous_review_and_reports_complete', completed_at=now(),
                  generation_completed_at=read(EXP/'第5步_验收.json')['completed_at'],
                  blind_reviewed_episode_versions=120, ai_review_started=True, ai_review_completed=True,
                  scores_locked=True, allocation_revealed=False, stage_confirmations_required=False,
                  total_generated_outputs=12, total_generated_episodes=120,
                  total_successful_responses_since_stage3=usage['all_successful_responses_including_superseded_attempts'],
                  total_deepseek_successful_responses_this_experiment=usage['all_successful_responses_including_superseded_attempts'],
                  model_calls=usage['all_successful_responses_including_superseded_attempts'],
                  report='analysis-output/analysis-report.md')
    save(EXP / 'status.json', status)
    qa = {'validated_at': now(), 'passed': True, 'score_rows': 120, 'unique_work_episode_label_keys': 120,
          'all_score_quotes_verified': True, 'weighted_arithmetic_verified': True,
          'original_score_files_match_pre_report_lock': True, 'anonymous_scripts_match_pre_review_lock': True,
          'common_inputs_libraries_writer_and_config_unchanged': True, 'archive_crc_and_twelve_versions_verified': True,
          'thinking_disabled_per_generation_audits': True, 'allocation_read_for_analysis': False,
          'quality_scoring_by_algorithm': False, 'inferential_statistics_or_significance_claims': False,
          'user_pause_checkpoint_preserved': True, **description}
    save(EXP / '第6步_最终验收.json', qa)
    # Archive reports and public evidence only, with an explicit allow list.
    included = list(OUT.rglob('*'))
    included += [EXP/'评分锁定.json', EXP/'匿名材料_评审前锁定.json', EXP/'盲评标准_沿用生成前权重.md',
                 EXP/'最终_API用量汇总.json', EXP/'第6步_最终验收.json']
    included += [EXP/'blind_reviews'/f'{t}.json' for t in TITLES]
    included += list((EXP/'blind_reviews/amendments').glob('*.json'))
    archive = EXP / '匿名盲评报告与逐集评分.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        for path in sorted(included):
            if path.is_file():
                relative = path.relative_to(EXP).as_posix()
                assert 'private/' not in relative and '密钥' not in relative
                z.write(path, relative)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
    hashes = {p.relative_to(EXP).as_posix(): sha(p) for p in [archive, EXP/'十二份匿名剧本_ABC_四部测试.zip', EXP/'评分锁定.json', *OUT.rglob('*')] if p.is_file()}
    save(EXP/'最终交付文件校验值.json', hashes)


def main():
    scores, _ = validate()
    summary = summarize(scores)
    export_rows(scores, summary)
    usage, description = usage_and_stage5()
    make_figures(summary)
    write_reports(summary, usage)
    # Recheck all immutable scoring evidence after building the derived artifacts.
    validate()
    finalize_status(summary, usage, description)
    print('匿名评分120/120、报告、两幅PNG/PDF及两个交付ZIP均完成；没有读取分配身份。')
    print(json.dumps({t: {l: fmt(v['variants'][l]['mean']) for l in 'ABC'} for t, v in summary['works'].items()}, ensure_ascii=False))


if __name__ == '__main__':
    main()
