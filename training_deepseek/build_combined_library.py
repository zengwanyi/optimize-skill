"""Build and locally validate the stage-two candidate; never call a model."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

from combined_cards_v1 import CARDS
from skill_routing import make_catalog, ROUTER_VERSION
import train_deepseek as engine

ROOT = Path(__file__).resolve().parent
EXP = ROOT/'evaluations/flash_three_libraries_20261130'
BUNDLE = EXP/'libraries/combined_candidate_v1'
POOL = BUNDLE/'memory'
ALIASES = {'E':'emotion','N':'nixi','R':'rural','F':'family'}
FOLDERS = {'g':'00_general_rules','c':'01_craft_elements','t':'02_genre_specifics'}


def sha(data):return hashlib.sha256(data).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8', newline='\n')


def source_id(short):
    source, folder, name = short.split('/')
    return ALIASES[source]+':'+FOLDERS[folder]+'/'+name+'.md'


def files_hashes(pool):
    return {f.relative_to(pool).as_posix():sha(f.read_bytes()) for f in sorted(pool.glob('*/*.md'))}


def tree_digest(hashes):
    return sha(json.dumps(hashes,sort_keys=True,ensure_ascii=False).encode('utf-8'))


def run_git(*args):
    binary = shutil.which('git') or r'C:\Program Files\Git\cmd\git.exe'
    proc = subprocess.run([binary,'-C',str(POOL),*args],capture_output=True,text=True,encoding='utf-8')
    if proc.returncode:
        raise RuntimeError('Git failed: '+proc.stderr[:1000])
    return proc.stdout.strip()


def main():
    sources=json.loads((EXP/'来源清单.json').read_text(encoding='utf-8'))
    source_index={}
    for library in sources['libraries']:
        for c in library['cards']:
            key=library['source']+':'+c['path']
            raw=EXP/'private/library_sources'/library['source']/'original_cards'/c['path']
            if sha(raw.read_bytes()) != c['raw_sha256']:raise ValueError('Source snapshot changed: '+key)
            source_index[key]={'source':library['source'],'path':c['path'],'sha256':c['raw_sha256']}
    assert len(source_index)==65
    lineage=[]; coverage={key:[] for key in source_index}; texts={}
    test_titles=json.loads((EXP/'测试配置_阶段1.json').read_text(encoding='utf-8'))['works']
    for spec in CARDS:
        if spec['path'] in texts:raise ValueError('Duplicate target card')
        refs=list(dict.fromkeys(source_id(x) for x in spec['sources']))
        for ref in refs:
            if ref not in source_index:raise ValueError('Unknown provenance reference: '+ref)
            coverage[ref].append(spec['path'])
        text='---\ndescription: '+spec['description']+'\n---\n\n## Rules\n\n'+spec['body']+'\n'
        if any(title in text for title in test_titles):raise ValueError('Test work reference in candidate card')
        if any(name in text for name in ['李建国','许望舒','陈铮','秦岚','顾承川','顾小满']):
            raise ValueError('Specific character name in candidate')
        texts[spec['path']]=text
        lineage.append({'target_path':spec['path'],'sources':[source_index[r] for r in refs],
                        'editorial_decision':spec['decision']})
    missing=[key for key, targets in coverage.items() if not targets]
    if missing:raise ValueError('Unaccounted source cards: '+', '.join(missing))
    if len(texts)!=35:raise ValueError('Unexpected candidate inventory')
    lock_path=EXP/'libraries_frozen_stage2.json'
    expected={path:sha(text.encode('utf-8')) for path,text in texts.items()}
    if lock_path.exists() and files_hashes(POOL)!=expected:
        raise ValueError('Frozen candidate differs from requested content; create a new candidate version')
    for folder in FOLDERS.values():(POOL/folder).mkdir(parents=True,exist_ok=True)
    if any(name not in expected for name in files_hashes(POOL)):
        raise ValueError('Unexpected existing cards in candidate; no automatic deletion')
    for path,text in texts.items():
        (POOL/path).write_bytes(text.encode('utf-8'))
    lint=engine.memory.lint_layout(POOL)
    for f in engine.memory.entries(POOL):lint.extend(engine.memory.lint_entry(f))
    if lint:raise ValueError('\n'.join(lint))
    catalog=make_catalog(texts,engine.memory.parse_entry)
    for row in catalog:
        row['editorial_status']='candidate_unproven'
    save(BUNDLE/'catalog.json',catalog)
    save(BUNDLE/'来源映射.json', {'cards':lineage,'source_to_targets':coverage,
                                 'source_cards_accounted_for':65,'candidate_cards':35,
                                 'method':'Codex编辑整合来源规则；未进行新一轮模型训练或效果验证；未将测试剧本内容写入卡片。'})
    skill='''---
name: combined-chinese-drama-library
description: 为中文短剧提供按场景检索的写作规则，覆盖家庭伦理、都市关系与逆袭、乡村生活及特定悬疑场面；根据已确认大纲写作时使用，不代替原稿校对、事实核验或效果评测。
---

# 中文短剧合并技能库候选版

先查看[catalog.json](catalog.json)的description。读取memory/00_general_rules中的全部基础卡，再根据场景任务、人物关系和排除条件选择共通技巧与题材卡；不要一次加载全部卡片，也不按题材名称强套。

使用目录中的真实ID解析至文件，再读取正文。遇到未知ID或缺失文件应重新选择或停止，不能默默跳过。记录真正提供给写作模型的路径与内容哈希。

优先级为已确认事实、人物目标和交付要求，其次是当前场景的具体功能，再其次是技巧偏好。两张技巧冲突时，选能完成该场功能的一种，不叠加执行。

写作上下文仅包含冻结大纲、选中卡片和该版本自身的连续输出。原稿、训练反馈和另一版本输出不进入写作输入。

本包是编辑整合的候选版本，是否改善质量须在同条件测试中验证。[来源映射.json](来源映射.json)保留归并依据，供维护者审阅，不必随每次写作载入。
'''
    (BUNDLE/'SKILL.md').write_text(skill,encoding='utf-8')
    counts={folder:sum(path.startswith(folder+'/') for path in texts) for folder in FOLDERS.values()}
    validation={'card_lint_passed':True,'candidate_cards':len(texts),'counts':counts,
                'source_coverage':{'accounted':len(coverage),'total':len(source_index)},
                'max_lines':max(len(t.splitlines()) for t in texts.values()),
                'max_body_characters':max(len(engine.memory.parse_entry(t)[1]) for t in texts.values()),
                'max_description_characters':max(len(engine.memory.parse_entry(t)[0]['description']) for t in texts.values()),
                'duplicate_ids':False,'router_version':ROUTER_VERSION,'model_calls':0,
                'effectiveness':'not_evaluated','test_scripts_used_to_write_cards':False}
    save(BUNDLE/'结构校验.json',validation)
    # This is a new isolated repository. No imported hooks or Git configuration are used.
    if not (POOL/'.git').exists():run_git('init','-q')
    if Path(run_git('rev-parse','--show-toplevel')).resolve()!=POOL.resolve():
        raise ValueError('Candidate memory is not an independent repository')
    run_git('config','user.name','skill-integration')
    run_git('config','user.email','skill-integration@localhost')
    run_git('config','commit.gpgsign','false')
    run_git('config','core.autocrlf','false')
    run_git('config','core.eol','lf')
    run_git('config','core.hooksPath','.git/hooks')
    # Install only the already-reviewed upstream shape validator.
    import sys
    hook=POOL/'.git/hooks/pre-commit'
    hook.write_text('#!/bin/sh\nexec "'+Path(sys.executable).as_posix()+'" "'+
                    (ROOT/'upstream/skill-training-main/skilltrain/memory.py').as_posix()+
                    '" --pool "'+POOL.as_posix()+'" --report "'+(BUNDLE/'lint_report.txt').as_posix()+'"\n',encoding='utf-8')
    hook.chmod(0o755)
    run_git('add','--',*FOLDERS.values())
    if run_git('status','--porcelain'):
        run_git('commit','-q','-m','Integrate four Chinese drama skill libraries into candidate v1')
    head=run_git('rev-parse','HEAD')
    if run_git('status','--porcelain'):raise ValueError('Candidate repository is not clean')
    pools={}
    for label,folder in [('nixi_baseline',EXP/'libraries/nixi_baseline/memory'),('combined',POOL)]:
        available=engine.cards(folder)
        rows=make_catalog(available,engine.memory.parse_entry)
        save(folder.parent/'catalog.json',rows)
        hashes=files_hashes(folder)
        pools[label]={'path':folder.relative_to(EXP).as_posix(),'cards':len(hashes),
                      'tree_sha256':tree_digest(hashes),'files':hashes}
    for c in next(x for x in sources['libraries'] if x['source']=='nixi')['cards']:
        if pools['nixi_baseline']['files'][c['path']]!=c['normalized_sha256']:
            raise ValueError('Nixi baseline wording/normalized content changed')
    frozen={'status':'frozen_candidates_pending_effect_test','libraries':pools,
            'empty_library':{'cards':0,'tree_sha256':tree_digest({})},'combined_memory_commit':head,
            'router_version':ROUTER_VERSION,'test_content_used_for_library_updates':False}
    if lock_path.exists() and json.loads(lock_path.read_text(encoding='utf-8'))!=frozen:
        raise ValueError('Existing frozen-library record changed')
    save(lock_path,frozen)
    report='''# 第2步：四来源库整合与检索修复

原来源共65张：都市情感13、都市逆袭24、乡村11、原家庭伦理17。合并为35张候选卡，基础原则3、共通技巧15、题材规则17；每张来源卡均有归并去向。

nixi基线保持24张，规则措辞不改，只延续第1步的编码与换行规范化。原卡和原压缩包均保留。合并版与nixi版单独冻结，后续测试不根据先跑结果再改库。

## 主要归并决定

| 冲突或重复 | 候选版处理 |
|---|---|
| 钩子后立即切，或必须写完反应和离场 | 后一拍改变权力、误解或结果判断才留；普通余波省去 |
| 屏幕信息必须念出，或禁止人物照念 | 观众和角色都能读清时不重复；有人看不到而必须照办时交代必要部分 |
| 冲突固定多回合，或最多两三轮 | 每回合须新增条件、证据、代价或选择，无固定轮数 |
| 同房间换节拍就换场头，或尽量全部合场 | 物理场景与镜头节拍分开，按时间、空间和信息功能处理 |
| 所有心理词均不可拍、每场必配道具 | 检查能否表演及是否有叙事作用，不使用词语黑名单或动作配额 |
| 一律留白，或必须明确表态 | 必须成立的拒绝、道歉、授权和承诺先成立，其余情绪可留白 |
| 多张对白、动作、公开施压与反应卡重复 | 归入共同技巧，保留题材使用边界 |
| 原句、角色名和单故事元素进入规则 | 改成可执行机制；来源证据放在库外映射，不送入写作正文 |

合并依据仅为来源卡片，不以本次测试剧本对白或测试结果编写新规则。都市情感来源中也包含悬疑、复仇等适用条件，按实际description检索，不按压缩包标签一律加载。

## 检索修复

程序生成稳定卡片ID；模型只能选择目录中的ID。任何未知ID、错误目录、过期内容哈希或不匹配目录都拒绝，不能再静默丢弃一部分后继续写作。基础卡由程序注入，专项卡按需选。

检索结果记录所选ID、实际路径、内容哈希和校验失败次数。写作模型收到的正文可与记录逐一核对。新接口使用独立route_ids_v3阶段与提示词，不复用旧版错误选卡响应。

## 状态与下一步

此阶段只做本地整合、版本冻结和离线校验，不发起收费模型请求。结构正确与来源覆盖不证明合并库优于nixi；效果需后续三组对照。

下一阶段按用户确认后才开始：核实Flash接入、提取并核对40集共同大纲，冻结输入。生成使用deepseek-flash且thinking显式disabled；最终AI盲评由Codex完成，三组全部生成后统一评分。
'''
    (EXP/'第2步_整合与检索检查.md').write_text(report,encoding='utf-8')
    package=EXP/'四题材合并技能库_候选v1.zip'
    include=[f for f in BUNDLE.rglob('*') if f.is_file() and '.git' not in f.relative_to(BUNDLE).parts]
    with zipfile.ZipFile(package,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for f in sorted(include):z.write(f,'combined_candidate_v1/'+f.relative_to(BUNDLE).as_posix())
    with zipfile.ZipFile(package) as z:
        if z.testzip() is not None:raise ValueError('Candidate ZIP corrupt')
        if sum('/memory/' in n and n.endswith('.md') for n in z.namelist())!=35:
            raise ValueError('Wrong candidate ZIP card count')
    status=json.loads((EXP/'status.json').read_text(encoding='utf-8'))
    status.update(stage=2,phase='stage_2_built_pending_offline_checks',model_calls=0,
                  combined_cards=35,nixi_cards=24,combined_commit=head)
    save(EXP/'status.json',status)
    print(json.dumps({'candidate_cards':35,'counts':counts,'source_cards_accounted_for':65,
                      'nixi_cards':24,'combined_commit':head,'model_calls':0},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
