"""Record Codex's completed, identity-blind reading; no model calls or key access."""
from pathlib import Path
from datetime import datetime, timezone, timedelta
import hashlib
import json
import re
import zipfile

ROOT = Path(__file__).resolve().parent
EXP = ROOT / 'evaluations' / 'heldout_ab_20261126'
DIMS = [
    ('fidelity', '剧情忠实与信息时序', 20),
    ('dialogue', '对白与潜台词', 20),
    ('conflict', '冲突、节奏与悬念', 20),
    ('character', '人物与关系一致性', 15),
    ('filmability', '可拍性与动作道具', 15),
    ('emotion', '情绪与题材适配', 10),
]


def row(n, a, b, qa, qb, reason, issue, confidence='中'):
    return dict(episode=n, A=a, B=b, quote_A=qa, quote_B=qb,
                comparison=reason, limitations=issue, confidence=confidence)


# Ratings are the reviewing Codex's judgments after reading the anonymous paired
# packets. The program only validates quotations and applies the locked formula.
DATA = {
    '家的真谛': [
        row(1, [2,3,3,2,3,2], [3,3,3,3,3,3],
            '翻出银行短信，余额七十二万。',
            '苏倩转出三十万。又一条：转出二十万。再一条：转出二十二万。',
            'B用三笔转账把72万元变成可拍证据。A同集旁白说钱已被转回娘家，画面却仍给72万元余额，证据互相打架。',
            'B也有道具衔接问题：苏倩已拆出两个乳胶枕，却又让陈铮去买两个，没有说明另买原因。'),
        row(2, [3,2,2,3,3,2], [3,2,2,3,3,2],
            '老人都是自愿的，所以活该。',
            '就是告诉苏倩，这个家以后的开销，我不再兜底了。',
            '两版都完成断供宣告，也都反复解释反讽。A较紧凑，B把新的经济规则说得更清楚，优势相抵。',
            '“自愿”的重复削弱潜台词；B还提前引入后面集中清算的工资信息。'),
        row(3, [3,3,3,3,3,3], [3,2,3,2,3,2],
            '我上班。你自己做。',
            '做顿饭能花你多少时间？',
            'A拒做饭、只买自己用品和不接电话的行动链较利落。B面对“做顿饭能花你多少时间”回答“不能”，应答不合句意。',
            'B“我做了五年饭？不都是你妈——”可被理解为自曝，却写得拗口；两版都主要靠拒绝推动。'),
        row(4, [4,3,3,3,3,3], [4,3,3,3,3,3],
            '苏父用脚踢了踢脚边的果皮。',
            '道歉，然后把地扫了。',
            'A踢果皮把使唤人的姿态落在动作上，B的道歉命令逐级加压。两版都兑现“不扫就别过日子”的停顿。',
            '冲突推进有效，但人物语气仍偏同质，尚无足够差距分胜负。'),
        row(5, [4,2,3,3,3,2], [4,3,3,3,3,3],
            '我说了，算账。不是要钱，是让你明白，你把他们赶走时，到底亏欠了多少。',
            '这不是鸡毛蒜皮。这是五年，一千八百多天。',
            'B把抽象亏欠落到时间和祖辈没能好好告别孩子的损失上，回应“鸡毛蒜皮”也更有针对性。A说明主题的比例更高。',
            '两版都有较长的往事说明，需要表演和停顿支撑，不能只凭台词数量判断情绪。'),
        row(6, [1,2,3,3,3,2], [2,3,3,3,3,3],
            '月月奶粉，每个月两千。菜钱，每个月三千。水电物业，每个月一千五。',
            '合计六十五万。苏倩，这笔账，你结一下吧。',
            'B完成了本集向苏倩结清65万元的要求，A停在列账和质问。A新增每月6500元开销，五年39万元，与自己报的生活费15万元冲突。',
            'B也算错：每月8000元乘60个月为48万元，不能无说明地称50万元。原大纲此处让已离开的陈父陈母在场，却未写返场过程，属于共有输入问题。'),
        row(7, [3,3,3,3,3,3], [1,2,3,3,3,2],
            '这五年，你每个月给你爸妈各转五千，一共六十万。',
            '你每月给你爸妈五千，五年六十万。',
            'A保住父母每人5000元的口径。B先说“各转五千”，后两次压成每月总共5000元，却仍报60万元，破坏本集核心证据。',
            'B把账本推进争执的动作有用，但金额口径必须先修复；A也有道德质问偏直白的问题。'),
        row(8, [4,3,3,3,3,3], [4,3,2,3,3,2],
            '没错。谁弄的谁扫。',
            '那就这么定了。',
            '两版都完成补款或AA的选择。A让同一句规则回压岳父母，未解决的压力仍在；B用“定了”把场面过早收平。',
            '这只是本集收尾的相对差别，两版条款说明仍可压缩。'),
        row(9, [2,3,2,1,3,2], [2,3,2,3,3,3],
            '奶奶，爸爸剥的虾可好吃了。',
            '刘桂芬：陈铮，这虾看着不错。给我和你爸也剥两块尝尝。',
            'B维持岳母身份。A在苏母发话后的直接应答让月月称她“奶奶”，关系称谓错位。',
            '两版都提前在第9集兑现付钱吃虾；冻结大纲此集应止于索要虾肉，收费属于第10集，因而两版一起扣信息时序分。'),
        row(10, [3,3,2,3,3,2], [4,3,3,3,4,3],
            '跑出来就吃这个？',
            '她盯着照片看了几秒，把照片扣在桌上。',
            'B保留离家后嫌饭钱贵的因果，并以苏倩扣下家庭合照结束，把裂痕落实成道具动作。A把外食抱怨偏成菜品不满意，工作收尾也较泛。',
            '两版的虾和清洁费价格都是补写，不能只因未逐字出现在大纲而判错。B此前第7集的金额错误仍影响整剧。'),
    ],
    '东北婆婆，笑护全家': [
        row(1, [1,2,3,2,2,2], [1,3,3,1,3,2],
            '我儿子有个女儿，患选择性缄默症，不爱说话。',
            '你是来相亲的，还是来给我们家派任务的？',
            'B在相亲群像的应答和单一餐厅调度上略顺。A从“餐厅”切到“餐厅外-内”存在场景标注冲突。两版都在亲缘揭晓前随意补写孩子归属，均非合格开局。',
            'B还先称“我女儿许一一”，再称“我儿子带来的孩子”，后又由许望舒称“我女儿”，关系更乱。共同大纲的“女儿”主语不明也诱发了错误，不能把问题全算作写作差异。'),
        row(2, [4,3,2,3,3,3], [2,2,2,3,3,3],
            '一一，妈妈在。',
            '一一，来，跟妈妈一起说。',
            'A保留两句短语、孩子短暂入画再移开的简洁形式。B扩为四句，并新增要求跟说及孩子动嘴的训练情境，超出这份极简共同大纲。',
            '本集大纲没有交代原句或完整场景，且异常短，无法判断原本情绪用途；此偏好可信度较低，不据此断言哪版更接近原作。', '低'),
        row(3, [4,3,3,3,3,3], [3,2,2,2,2,2],
            '这些年，她只有我。',
            '许望舒中药后与一个戴眼镜的年轻男子发生关系，天亮即离开。',
            'A用鉴定报告、年长女性欲言又止和“她只有我”完成见面时的诉求交换。B把八年前的因果塞成一句概括回忆，缺少能直接执行的镜头与行为，后半段较像大纲复述。',
            'A也有集中介绍病情的说明对白；不因B篇幅更短本身扣分，而因其未把关键信息转成场面。'),
        row(4, [3,3,3,3,3,3], [4,2,2,2,3,2],
            '那也不成。打坏了还得赔。',
            '那也不成。',
            'A在母亲威胁动手后补出儿子顾虑赔偿，使母子拌嘴更有喜剧节奏。茶桌上的犹疑也通过问答展开，B较平地依次交付资料。',
            'A把原本向母亲确认的问题改成向许望舒问，并误说“你们许氏”；B在情节忠实上更好。末尾“给谁带的”指代不清来自共同大纲，两版都未有效澄清。'),
        row(5, [3,3,3,3,3,3], [4,2,2,2,3,2],
            '小心点，那黄桃罐头别磕了。',
            '司翊川：确实。',
            'A让母亲在豪宅门口仍惦记罐头，前面的照料心意与后面的道具动作相连；儿子被催唱、求饶的往复也比B更有人物互动。B的豪宅反应和演唱段主要按大纲交付。',
            'A本集未再点明身挂蒜头辣椒；“留着下崽啊”有粗俗标签化风险，不能把所有土味都视为有效喜剧。'),
        row(6, [2,3,3,3,3,3], [4,2,2,2,3,2],
            '这身上还带着土味呢。',
            '司先生，麻烦您换双鞋。',
            'A通过吃奶冻、以“为你好”拉拢孩子、试探女主后直接命令来客，逐级呈现王妈的越位。B完成相同事实，但侮辱与假客气之间的转换较简略。',
            'A把大纲要求的孩子口头认同改成点头，也漏掉离席，因此忠实分更低；这里偏好A是场面处理的相对优势，并非认定其完全守纲。'),
        row(7, [4,3,3,2,3,2], [3,2,3,2,2,2],
            '手机屏幕：不想要，也不喜欢。',
            '许一一：不想要，也不喜欢这个平安锁。',
            'A用屏幕字明确孩子的表达媒介。B虽然前一动作写了打字，却把内容标成角色对白，拍摄和朗读时容易误认开口；还先说听王妈、再说听老太太，交权重复而含混。',
            'A“我自己的孙女，我能不知道”“你这孩子”略显不耐，两版奶奶都未经询问就挂锁；并未把A视为理想照护示范。'),
        row(8, [4,3,2,3,3,3], [4,3,2,3,3,3],
            '奶奶教你拍照，好不好？',
            '奶奶的手机，给你玩。',
            'A给手机增加一起拍照的交流目的，B礼物归属更清楚。两版均完整递进到接下手机、道谢和母亲惊讶，尚无明显综合差距。',
            '拒绝礼物和母亲的解说重复，情绪转折仍偏直接；孩子开口道谢来自共同大纲，不能单独归咎某版违反病情设定。'),
        row(9, [3,3,3,3,3,3], [4,2,3,3,3,3],
            '王妈：我尝尝咸淡。',
            '王妈继续剥虾，没有抬头。',
            'A以“尝咸淡”给王妈增加推诿，B用继续剥虾的不回应维持对峙，各有效果。B还保留许望舒对司翊川的担心，A漏写，综合平局。',
            '电话由许望舒接、紧急项目却由司翊川说明，以及许氏高层分工不清，均来自共有大纲；粉色猪耳鼻装饰也由大纲给定，不按个人口味扣某一版。'),
        row(10, [4,2,3,3,3,2], [4,3,3,3,4,3],
            '你不吃，怎么知道孩子挑食不对？',
            '王妈抬手挡开，身子往后缩。',
            'B把反制收在送生菜、挡开和后缩的持续动作上，讽刺已经可见。A末句把“反对挑食”的标准偷换为“怎么知道”，逻辑拗口，且把观众已看懂的意思再说一遍。',
            '两版开头都未说明夹的具体菜，却让孩子内心认定奶奶知道她不爱海鲜；这一信息缺口已在共同大纲中存在。'),
    ],
}

SHARED = {
    '家的真谛': [
        '第6集共同大纲直接让此前已被赶走的陈父陈母在场，缺少返场交代。',
        '第9集大纲止于岳母索要虾肉，但两版都提前写收费。这是共同的生成时序问题，不是大纲要求。',
        '第6—7集的金额推导是本剧冲突证据，任何一版都需逐项核算，不能只看台词气势。',
    ],
    '东北婆婆，笑护全家': [
        '第1集“女儿”归属主语含混，与第3集亲缘揭晓衔接不足，两版又各自补出了冲突关系。',
        '第2集只有两句短语和局部入镜信息，无法支撑高可信度的整集艺术评价。',
        '同一角色在大纲里交替叫灰衣老妇、年长女性、摊主、母亲、奶奶；已入宅后又写带礼物上门。',
        '第7集手机打字描述重复；第9集电话与紧急工作归属含混；第10集缺少看出海鲜偏好的可见触发。',
        '选择性缄默并不自动等于任何场合不能说话；第6、8集开口是大纲明示，不将其机械判为某一版的错误。',
    ],
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def episode_versions(title, n):
    text = (EXP/'review_inputs'/(title+'_匿名逐集对照.md')).read_text(encoding='utf-8')
    match = re.search(rf'^## 第{n}集共同大纲\n.*?(?=^## 第\d+集共同大纲|\Z)', text, re.M|re.S)
    assert match, (title, n)
    return {m.group(1):m.group(2) for m in re.finditer(r'^### ([AB])版\n(.*?)(?=^### [AB]版|\Z)', match.group(), re.M|re.S)}


def weighted(ratings):
    assert len(ratings)==6 and all(type(x) is int and 0<=x<=4 for x in ratings)
    return sum(value*dim[2]/4 for value,dim in zip(ratings,DIMS))


def winner(row):
    if row['A'][0]==0 and row['B'][0]>=2: return 'B'
    if row['B'][0]==0 and row['A'][0]>=2: return 'A'
    gap = row['score_A']-row['score_B']
    return '平局' if abs(gap)<=3 else ('A' if gap>0 else 'B')


def main():
    protocol = EXP/'评测标准_生成前锁定.md'
    result = dict(
        reviewer='Codex（当前会话中的文本评审；未调用DeepSeek评审）',
        allocation_identity_provided=False,
        scoring_time=datetime.now(timezone(timedelta(hours=8))).isoformat(),
        protocol_sha256=sha(protocol),
        dimensions=[dict(id=i,name=n,weight=w) for i,n,w in DIMS],
        score_formula='sum(rating_0_to_4 * weight / 4)',
        episode_rule='faithfulness zero override; otherwise score gap <=3 is tie',
        work_rule='episode win majority; when wins equal, mean score gap >3 breaks tie',
        works={},
        limitations=['两部留出作品，每组各一次生成，一个Codex评审者。',
                     '评分是主观、有证据约束的辅助判断，不是独立人类评审或统计显著性检验。',
                     '评审未见分组身份和原稿，只看共同大纲及匿名两版；不能据此衡量与原作的完整相似度。',
                     '未运行原论文未发布的完整英文解析器、刺激词表或模型结构指标评测器。',
                     '没有揭盲，结论只到作品内A/B偏好，不作技能有效性归因。'])
    lines = [
        '# 两部测试剧本的 Codex 盲评报告', '',
        '《家的真谛》整体偏好B版；《东北婆婆，笑护全家》整体偏好A版。分组身份仍封存，这不是“技能组赢了”的结论。', '',
        '20集共同大纲由DeepSeek生成并冻结，四份稿件共40集。请求模型为 `deepseek-v4-pro`，接口返回 `deepseek-v4-pro-ga-260813`；所有请求显式关闭thinking。接入的是用户提供密钥对应的TeamoRouter兼容接口。测试未更新训练技能库。', '',
        '## 每一步由谁执行', '',
        '| 步骤 | 执行者 | 内容 |', '|---|---|---|',
        '| 原稿读取、拆集、校验及防重复 | Codex/Python | 保留来源与哈希，检查两份测试材料各10集 |',
        '| 大纲提取 | DeepSeek V4 Pro | 每集提取一次，两组共用冻结大纲 |',
        '| 技能检索 | DeepSeek V4 Pro | 依据description选卡，读取冻结库中的适用卡片；空库组不读取 |',
        '| 两组剧本重构 | DeepSeek V4 Pro | 同模型、同基础提示、同采样参数；仅技能输入不同 |',
        '| 文件随机化与公平性审计 | Codex/Python | 两部独立分配A/B；每部标签在十集内不变 |',
        '| 逐集阅读与本报告评分 | Codex | 只读取共同大纲和匿名A/B，不使用DeepSeek代评 |',
        '| 数值计算、引文核验与结果封存 | Codex/Python | 用固定权重计算，不由脚本自动判断艺术质量 |', '',
        '## 生成前锁定的主评标准', '',
        '每项0–4级，再乘权重除以4，得到辅助百分制。0为明显失败，1为明显问题，2为基本完成但有不足，3为较好，4需有明确效果和证据。', '',
        '| 维度 | 权重 |', '|---|---:|',
    ]
    lines += [f'| {n} | {w}% |' for _,n,w in DIMS]
    lines += ['', '逐集分差不超过3分记平局；忠实为0且另一版至少2时优先另一版。全剧先看逐集胜场；胜场相同时，平均分差超过3分才决胜。分数不代表客观质量，也不机械奖励篇幅、辱骂、争吵或道具数量。', '',
              '完整预注册规则见同目录《评测标准_生成前锁定.md》。评分维度顺序在以下逐集表中固定为：忠实、对白、冲突、人物、可拍、情绪。', '',
              '## 汇总', '', '| 作品 | A均分 | B均分 | A胜 / B胜 / 平局 | 整体偏好 |', '|---|---:|---:|---:|---|']
    details=[]
    for title, rows in DATA.items():
        assert [r['episode'] for r in rows]==list(range(1,11))
        for r in rows:
            versions=episode_versions(title,r['episode'])
            for label in ('A','B'):
                assert r['quote_'+label] in versions[label], ('quote mismatch',title,r['episode'],label,r['quote_'+label])
                r['score_'+label]=weighted(r[label])
            r['preference']=winner(r)
            r['ratings_A']={d[0]:v for d,v in zip(DIMS,r.pop('A'))}
            r['ratings_B']={d[0]:v for d,v in zip(DIMS,r.pop('B'))}
        counts={label:sum(r['preference']==label for r in rows) for label in ('A','B','平局')}
        means={label:sum(r['score_'+label] for r in rows)/10 for label in ('A','B')}
        overall=('A' if counts['A']>counts['B'] else 'B' if counts['B']>counts['A'] else
                 '平局' if abs(means['A']-means['B'])<=3 else 'A' if means['A']>means['B'] else 'B')
        result['works'][title]=dict(mean_scores=means,episode_preferences=counts,overall_preference=overall,
                                   common_input_or_shared_issues=SHARED[title],episodes=rows)
        lines.append(f'| {title} | {means["A"]:.2f} | {means["B"]:.2f} | {counts["A"]} / {counts["B"]} / {counts["平局"]} | {overall} |')
        details += ['',f'## 《{title}》逐集证据','',
                    '| 集 | A六项评分 | B六项评分 | A总分 | B总分 | 偏好 |',
                    '|---:|---|---|---:|---:|---|']
        for r in rows:
            aa='/'.join(str(r['ratings_A'][d[0]]) for d in DIMS)
            bb='/'.join(str(r['ratings_B'][d[0]]) for d in DIMS)
            details.append(f'| {r["episode"]} | {aa} | {bb} | {r["score_A"]:.2f} | {r["score_B"]:.2f} | {r["preference"]} |')
        details += ['', '共同输入及两版共有问题：', ''] + ['- '+s for s in SHARED[title]]
        for r in rows:
            details += ['', f'### 第{r["episode"]}集：{r["preference"]}（判断把握：{r["confidence"]}）','',
                        f'A引文：“{r["quote_A"]}”', '', f'B引文：“{r["quote_B"]}”','',r['comparison'],'',
                        '需修正或保留判断：'+r['limitations']]
    lines += ['',
        '《家的真谛》B的优势主要在证据呈现、具体情感损失和最后的合照动作；A在第3、7、8集更利落或更准确。两版的金额与第9集抢写都必须修正。', '',
        '《东北婆婆》A更多把母子互动与关怀落成应答和道具延续；B在第1、10集相对较好。A也存在漏大纲动作、粗俗调侃等问题。剔除信息不足的第2集后，A为5胜、B为2胜、平局2集，整体偏好仍是A。', '',
        '这些结论只用于挑选、修订这四份测试稿。不能凭两部剧和一个评审者证明技能库普遍提升了剧本，也不能把各作品的A/B跨作品合并成处理组统计。',
    ]
    lines += details
    lines += ['', '## 原代码、论文与本次评审的区别', '',
        '压缩包原代码的loss环节比较“原稿”和“重构稿”，用具体引文讨论口语与潜台词、动作、节奏、信息释放和物理细节；没有固定总分，也没有独立compare命令。压缩包未附完整的论文指标评测器。', '',
        '论文比较同一测试大纲下的空库与训练库输出，另有十项行为指标：最长连续对白轮数∼、台词词数∼、旁白提示∼、不可拍动作↓、刺激词↑、冲突密度↑、硬切结尾↑、冷开场↑、道具激活↑、结尾反转∼。∼表示没有统一优劣方向；这些不能直接加成艺术质量总分。', '',
        '论文还用身份隐藏、左右随机的A/B/平局进行整体偏好判断；其人类读者为5人。本次只由Codex一位评审者判断，并提前锁定上述六维权重。[论文表1及附录A、H](https://arxiv.org/pdf/2607.27557v2)', '',
        '原代码位置：`upstream/skill-training-main/prompts/loss.md`。本次的《匿名描述性统计.json》只报告中文格式统计，台词汉字数不是论文英文word数，也未声称复现未公开的词表或全部模型评测。', '',
        '## 可复查性与局限', '',
        '生成公平性检查通过：基础输入、系统提示和采样参数一致；技能条件正确；写作输入不含原稿和反馈；40集齐全；训练库未改；所有请求关闭thinking。更详细的检查见《生成公平性检查.json》。', '',
        '测试API用量另存《API用量汇总.json》，只公开阶段合计，避免用各A/B的提示长度暴露分组。实际费用以接入方账单为准。', '',
        '每集两条引文均由脚本逐字核验对应匿名版本。分数由Codex阅读后给出，脚本只算权重、胜负及哈希。评审未读取密封分组映射，不主动揭盲；这里是输入身份隐藏，没有操作系统级双盲隔离。', '',
        '原稿没有提供给本次评审，因此“忠实”针对冻结大纲。大纲如果本身遗漏或含混，两版可能共同受损，这限制了对原作品的判断。', '',
        '四份剧本的压缩包与本报告分开放置，方便先自行盲读。评审结论与评分文件的SHA256保存于《评审锁定.json》，以后揭盲也保留当前判断。', '',
    ]
    scores=EXP/'我的盲评_逐集评分.json'
    report=EXP/'我的盲评报告.md'
    save(scores,result)
    report.write_text('\n'.join(lines),encoding='utf-8')
    public=EXP/'blind_materials'
    scripts=list(public.glob('*_1-10集.txt'))
    assert len(scripts)==4
    with zipfile.ZipFile(EXP/'四份匿名剧本_AB.zip') as z:
        assert z.testzip() is None
        txt=[n for n in z.namelist() if n.endswith('_1-10集.txt')]
        assert len(txt)==4
        assert all(not any(term in n.lower() for term in ('private','分组映射','api','raw')) for n in z.namelist())
    lock=dict(locked_at=result['scoring_time'],allocation_revealed=False,
              files={p.name:sha(p) for p in (protocol,scores,report,EXP/'四份匿名剧本_AB.zip',
                                            EXP/'API用量汇总.json',EXP/'生成公平性检查.json')},
              quotations_validated=40,episodes_reviewed=40,paired_episodes=20,
              score_dimensions_validated=True,public_zip_four_scripts_verified=True)
    save(EXP/'评审锁定.json',lock)
    status=json.loads((EXP/'status.json').read_text(encoding='utf-8'))
    status.update(phase='complete_reviewed_without_unblinding',codex_pairs_reviewed=20,
                  allocation_revealed=False,review_sha256=lock['files'][report.name])
    save(EXP/'status.json',status)
    print(json.dumps({t:{k:v for k,v in w.items() if k in ('mean_scores','episode_preferences','overall_preference')} for t,w in result['works'].items()},ensure_ascii=False,indent=2))
    print('Verified: 40 quotations, 20 paired episode reviews, four-script ZIP; allocation remains sealed.')


if __name__=='__main__':
    main()
