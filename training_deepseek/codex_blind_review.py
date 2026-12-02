"""Read only frozen anonymous packets; store Codex's evidence-backed ratings.

No allocation, library, route, provider metadata or human reference is imported.
This script does not compute quality scores: the Codex reviewer supplies six
ratings after reading each triad; Python only validates evidence and arithmetic.
"""
import argparse
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
import re

EXP=Path(__file__).resolve().parent/'evaluations/flash_three_libraries_20261130'
OUT=EXP/'blind_reviews'
METRICS=['fidelity','dialogue','conflict','character','filmability','emotion']
WEIGHTS=[20,20,20,15,15,10]


def read(path):return json.loads(path.read_text(encoding='utf-8'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes((json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode())


def check_lock():
    lock=read(EXP/'匿名材料_评审前锁定.json')
    if sha(EXP/'盲评标准_沿用生成前权重.md')!=lock['rubric_sha256']:raise ValueError('Rubric changed')
    for name,h in lock['review_packets'].items():
        if sha(EXP/'review_inputs'/name)!=h:raise ValueError('Anonymous packet changed')
    for name,h in lock['scripts'].items():
        if sha(EXP/'blind_materials'/name)!=h:raise ValueError('Anonymous script changed')
    return lock


def packet(work):return read(EXP/'review_inputs'/f'{work}_ABC匿名对照.json')


def show(work,first,last):
    check_lock();p=packet(work)
    print(work+' 共同姓名：'+json.dumps(p['shared_name_index'],ensure_ascii=False))
    for e in p['episodes']:
        if first<=e['episode']<=last:
            print('\n===== 第'+str(e['episode'])+'集共同大纲 =====\n'+e['outline'])
            for label in e['presentation_order']:
                print('\n----- '+label+'版 -----\n'+e['versions'][label])


def record(path):
    check_lock()
    if (EXP/'评分锁定.json').exists():raise ValueError('Scores have already been locked')
    incoming=read(path);work=incoming['work'];p=packet(work)
    target=OUT/(work+'.json')
    saved=read(target) if target.exists() else {'reviewer':'Codex','work':work,'metrics':METRICS,'weights':WEIGHTS,'rows':[]}
    for row in incoming['rows']:
        n,label=row['episode'],row['label'];scores=row['scores']
        if n not in range(1,11) or label not in 'ABC' or len(label)!=1:raise ValueError('Invalid episode or anonymous label')
        if len(scores)!=6 or any(not isinstance(v,(int,float)) or not 0<=v<=10 or v*2!=round(v*2) for v in scores):
            raise ValueError('Six ratings must use the locked 0–10 scale and half points')
        quote=row['quote'];body=p['episodes'][n-1]['versions'][label]
        if len(quote)<5 or re.sub(r'\s+','',quote) not in re.sub(r'\s+','',body):
            raise ValueError(f'Unverified literal evidence: {work}/{n}/{label}: {quote}')
        if not row.get('note') or re.search(r'nixi|空库|合并库|技能库|实验组|对照组',row['note'],re.I):
            raise ValueError('Review must discuss anonymous text rather than guess identity')
        total=sum(v*t/10 for v,t in zip(scores,WEIGHTS))
        stored={**row,'total':round(total,2),'source_script_sha256':hashlib.sha256(body.encode()).hexdigest()}
        prior=next((r for r in saved['rows'] if (r['episode'],r['label'])==(n,label)),None)
        if prior is not None:
            if prior!=stored:raise ValueError('Previously recorded score differs; no silent amendments')
        else:saved['rows'].append(stored)
    saved['rows'].sort(key=lambda r:(r['episode'],r['label']))
    write(target,saved)
    all_rows=sum(len(read(f)['rows']) for f in OUT.glob('*.json') if f.name!='progress.json')
    write(OUT/'progress.json',{'reviewer':'Codex','reviewed_episode_versions':all_rows,'expected':120,
                              'allocation_received_by_reviewer':False,'quality_scores_generated_by_program':False})
    state=read(EXP/'status.json');state.update(stage=6,phase='codex_blind_review_in_progress',ai_review_started=True,blind_reviewed_episode_versions=all_rows,allocation_revealed=False)
    write(EXP/'status.json',state)
    print(f'已保存匿名评分 {all_rows}/120；引文和计分均通过校验。')


def lock_scores():
    materials=check_lock();expected={(t,n,l) for t in read(EXP/'共同大纲/outlines.json') for n in range(1,11) for l in 'ABC'}
    actual=set();files={}
    for f in OUT.glob('*.json'):
        if f.name=='progress.json':continue
        data=read(f)
        for row in data['rows']:actual.add((data['work'],row['episode'],row['label']))
        files[f.name]=sha(f)
    if actual!=expected:raise ValueError('All 120 anonymous episode versions must be scored')
    document={'reviewer':'Codex','locked_at':datetime.now(timezone(timedelta(hours=8))).isoformat(),
              'score_files':files,'reviewed_episode_versions':120,'rubric_sha256':materials['rubric_sha256'],
              'audited_amendments':{p.relative_to(OUT).as_posix():sha(p) for p in OUT.glob('amendments/*.json')},
              'anonymous_material_lock_sha256':sha(EXP/'匿名材料_评审前锁定.json'),
              'allocation_revealed':False,'unblind_only_on_user_request':True,'score_method':'Codex reading, literal evidence, six locked weighted dimensions'}
    path=EXP/'评分锁定.json'
    if path.exists():
        old=read(path)
        if old['score_files']!=files:raise ValueError('Existing score lock differs')
    else:write(path,document)
    print('120份分集评分已锁定；仍未读取分配身份。')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['show','record','lock'])
    parser.add_argument('--work');parser.add_argument('--first',type=int,default=1);parser.add_argument('--last',type=int,default=1);parser.add_argument('--file',type=Path)
    args=parser.parse_args()
    if args.command=='show':show(args.work,args.first,args.last)
    elif args.command=='record':record(args.file)
    else:lock_scores()
