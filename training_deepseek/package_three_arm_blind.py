"""Publish all twelve anonymous versions without printing the allocation key."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import zipfile

import run_flash_three_arm_test as w

PUBLIC=w.EXP/'blind_materials'
INPUTS=w.EXP/'review_inputs'
RUBRIC=w.EXP/'盲评标准_沿用生成前权重.md'

RUBRIC_TEXT='''# Codex匿名剧本评审标准

权重沿用生成前锁定配置：提纲忠实度20、对白20、冲突20、人物15、可拍性15、情感10，合计100分。每维先评0–10分，总分为维度分乘权重后除以10。

| 维度 | 权重 | 评审依据 |
|---|---:|---|
| 提纲忠实度 fidelity | 20 | 事件因果、人物关系、知情与揭晓时点、关键物件和结尾状态；允许不改变这些事实的创作变化 |
| 对白 dialogue | 20 | 生活口语、角色目的、关系与潜台词、信息密度；不把短句数量或与原文相似当作质量 |
| 冲突 conflict | 20 | 行动与回应是否改变条件、证据、选择或代价，升级是否有因果，是否只有重复争吵 |
| 人物 character | 15 | 语言与行为是否一致、角色是否有自己的选择和区别、与前文关系是否连续 |
| 可拍性 filmability | 15 | 动作和空间能否清楚执行，物件与走位是否有因果；不以场次、动作数量机械打分 |
| 情感 emotion | 10 | 情绪是否由处境、选择和关系累积支撑，反应是否可信；不偏好单一煽情或克制风格 |

评分锚点：9–10完成充分且具体；7–8总体有效但有明确局限；5–6基本成立但有实质缺口；0–4出现严重遗漏、矛盾或无法完成当前任务。分数允许0.5分步进。先读同集三个版本，再对照共同大纲评分。

每集每版至少给一处可核对原句与解释，重要扣分要说明事实或写作问题。不从字数、对话轮数等统计直接生成质量分。原稿与大纲未能确定的事实不自行编答案，不把风格差异自动当缺点。排版差异不参与打分。

同一作品的A/B/C标签在10集内固定；不同作品独立随机分配，不能把跨剧所有A版、B版或C版当同一方案求平均。逐集评价后，各作品分别对10集总分取均值，作为本次匿名版本的描述性比较。单集总分相同记并列；微小分差不解释成统计显著。

这是一次生成、一次Codex判断，没有独立生成重复或多人一致性验证。剧集在同一故事内相关，不能把120个分集分数当成120次独立实验。不给虚构的p值或置信区间，不据此声称普遍优于某方法。

评审只读取共同大纲、姓名对照、A/B/C稿件及本标准，不查看分配密钥、技能卡、检索轨迹、请求用量或条件路径。当前Codex会话曾做原稿/提纲核对；盲评未知的是方案身份。评审依据须落在本次匿名材料，不借先前原稿记忆偏好某种还原措辞。

所有评分及引用先保存并锁定哈希。只有用户明确要求揭秘后，才把匿名标签对应到空库、nixi库或合并库。

## 原代码的比较标准

原仓库prompts/loss.md比较人类稿与模型稿的写作差异，重点包括：口语特征；每句承载的信息、潜台词和情感；动作的具体程度；场景及信息释放节奏；物件和环境的运用，另允许记录其他实质差异。它要求先描述实际做法、再判断此处效果，双方原句作证据；不预设模型一定更啰嗦或更差，忽略排版差异。

这个loss模板不提供固定百分制或六项权重，也不是三组匿名排名脚本。它假定事件相同并要求忽略剧情差异。本次使用生成前已经锁定的六项权重，保留提纲忠实度检查，以免剧情偏移被当作写作改善。
'''


def uniform_write(path,text):
    data=text.encode('utf-8')
    if path.exists() and path.read_bytes()!=data:raise ValueError('Existing blind artifact changed')
    if not path.exists():w.write(path,text)
    timestamp=datetime(2026,11,30,tzinfo=timezone.utc).timestamp()
    os.utime(path,(timestamp,timestamp))


def main():
    outlines,names,libraries,key=w.configure()
    status=w.read(w.EXP/'status.json')
    if status.get('total_generated_outputs')!=12 or not (w.EXP/'第5步_验收.json').exists():
        raise ValueError('All three conditions must finish before anonymous release')
    # Private allocation is used only in this process, never returned to a reviewer.
    audit=w.audit_jobs(key['jobs'],outlines,names,libraries)
    if audit['episodes']!=120:raise ValueError('Expected 120 completed episodes')
    PUBLIC.mkdir(parents=True,exist_ok=True);INPUTS.mkdir(parents=True,exist_ok=True)
    weights=w.read(w.EXP/'测试配置_阶段2.json')['scoring_weights']
    if weights!={'fidelity':20,'dialogue':20,'conflict':20,'character':15,'filmability':15,'emotion':10}:
        raise ValueError('Evaluation weights changed')
    uniform_write(RUBRIC,RUBRIC_TEXT)
    public_hashes={};packet_hashes={}
    for title in outlines:
        scripts={}
        for label in 'ABC':
            job=next(j for j in key['jobs'] if j['work']==title and j['label']==label)
            rows=[]
            for n in range(1,11):
                body=(w.HOME/'jobs'/job['id']/'scripts'/f'ep{n:03}.txt').read_text(encoding='utf-8')
                if w.DENIED_OUTPUT.search(body):raise ValueError('Condition identity leaked in text')
                rows.append(body.strip())
            scripts[label]=rows
            path=PUBLIC/f'{title}_{label}_1-10集.txt'
            uniform_write(path,title+' · '+label+'版\n\n'+'\n\n'.join(rows)+'\n')
            public_hashes[path.name]=w.sha(path.read_bytes())
        packet={'work':title,'shared_name_index':names[title],'episodes':[]}
        md=['# '+title+'：匿名逐集对照','', '## 共同姓名对照','',json.dumps(names[title],ensure_ascii=False,indent=2),'']
        for n in range(1,11):
            order=key['review_order'][title][n-1]
            case={'episode':n,'outline':outlines[title][n-1]['outline'],'presentation_order':order,
                  'versions':{label:scripts[label][n-1] for label in order}}
            packet['episodes'].append(case)
            md.extend([f'## 第{n}集共同大纲','',case['outline'],''])
            for label in order:md.extend([f'### {label}版','',case['versions'][label],''])
        packet_path=INPUTS/f'{title}_ABC匿名对照.json'
        uniform_write(packet_path,json.dumps(packet,ensure_ascii=False,indent=2)+'\n')
        md_path=INPUTS/f'{title}_ABC匿名逐集对照.md'
        uniform_write(md_path,'\n'.join(md))
        packet_hashes[packet_path.name]=w.sha(packet_path.read_bytes())
        packet_hashes[md_path.name]=w.sha(md_path.read_bytes())
    if len(public_hashes)!=12:raise ValueError('Anonymous package must hold twelve scripts')
    uniform_write(PUBLIC/'盲评标准.md',RUBRIC_TEXT)
    uniform_write(PUBLIC/'文件校验值.json',json.dumps(public_hashes,ensure_ascii=False,indent=2)+'\n')
    archive=w.EXP/'十二份匿名剧本_ABC_四部测试.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for path in sorted(PUBLIC.iterdir()):
            if path.is_file():
                info=zipfile.ZipInfo(path.name,date_time=(2026,11,30,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
                z.writestr(info,path.read_bytes())
    with zipfile.ZipFile(archive) as z:
        if z.testzip() or len([n for n in z.namelist() if n.endswith('.txt')])!=12:raise ValueError('Anonymous archive failed CRC/coverage')
    lock={'scripts':public_hashes,'review_packets':packet_hashes,'rubric_sha256':w.sha(RUBRIC.read_bytes()),
          'allocation_commitment_sha256':w.read(w.COMMITMENT)['sha256'],'generated_episodes':120,
          'labels_independent_per_work':True,'reviewer':'Codex','scores_started':False,'allocation_revealed':False}
    w.save(w.EXP/'匿名材料_评审前锁定.json',lock)
    status.update(stage=6,phase='blind_materials_ready_for_codex_review',completed_at=w.read(w.EXP/'第5步_验收.json')['completed_at'],
                  stage_confirmations_required=False,ai_review_started=False,allocation_revealed=False)
    w.save(w.EXP/'status.json',status)
    print('12份匿名剧本、4套逐集对照材料已核对并导出；分配身份未输出，尚未评分。',flush=True)


if __name__=='__main__':main()
