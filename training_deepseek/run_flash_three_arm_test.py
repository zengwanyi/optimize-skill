"""Frozen three-arm held-out writing; stage 4 generates empty and nixi only.

Stage 5 reuses the very same locked runner/settings to generate the combined arm.
No source scripts, factual-copyedit reports, critic feedback or other arm's text
are available to the writer. Allocation stays private until scoring is locked.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import threading

import train_deepseek as engine
from skill_routing import make_catalog, resolve_selection

ROOT=Path(__file__).resolve().parent
EXP=ROOT/'evaluations/flash_three_libraries_20261130'
PRIVATE=EXP/'private'
HOME=PRIVATE/'three_arm_writer_v1'
RUNTIME=HOME/'api'
RUN=HOME/'run'
DATA=HOME/'input'
KEY=HOME/'勿打开_三组分配密钥.json'
COMMITMENT=EXP/'三组盲评_分组承诺.json'
MODEL='deepseek-flash-1017'
ENDPOINT='https://api.teamorouter.com/v1/chat/completions'
ALLOWED_MODELS={'deepseek-v4-1-flash-261017','deepseek-v4.1-flash-1017'}
ARMS=('empty','nixi_baseline','combined')
PHASE_ARMS={'stage4':('empty','nixi_baseline'),'stage5':('combined',)}
ORIGINAL_API=engine.api
CURRENT=threading.local()
LOG_LOCK=threading.RLock()
PARAMS={'writer_temperature':0.7,'router_temperature':0.2,'writer_max_tokens':12000,
        'batch_size':3,'writer_validation_retries':2,'router_validation_retries':2,
        'network_retries':2,'work_workers':4,'script_output_language':'zh-CN',
        'partial_blind_material_release':False,'automatic_content_rewriting':False}
DENIED_OUTPUT=re.compile(r'技能库|空库|合并库|对照组|实验组|loaded_skills|nixi|skill library|deepseek|codex',re.I)


def sha(value):
    if isinstance(value,str):value=value.encode('utf-8')
    return hashlib.sha256(value).hexdigest()


def read(path):return json.loads(path.read_text(encoding='utf-8'))


def write(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+'.tmp')
    temporary.write_bytes(text.encode('utf-8'));temporary.replace(path)


def save(path,value):write(path,json.dumps(value,ensure_ascii=False,indent=2)+'\n')


def now():return datetime.now(timezone(timedelta(hours=8))).isoformat()


def log(value):
    # API/body/card/job-condition details belong in private files, not stdout.
    with LOG_LOCK:
        path=RUN/'progress.log';path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('a',encoding='utf-8',newline='\n') as stream:stream.write(now()+' '+value+'\n')


def public_progress(value):
    print(datetime.now(timezone(timedelta(hours=8))).strftime('%H:%M:%S')+' '+value,flush=True)
    log(value)


def verify_frozen():
    frozen=read(EXP/'共同大纲冻结记录.json')
    if frozen['version']!='upstream_heavy_v1_codex_fact_checked' or frozen['outline_episodes']!=40:
        raise ValueError('Unexpected common outlines')
    if frozen['requested_model']!=MODEL or frozen['thinking']!={'type':'disabled'}:
        raise ValueError('Outline model and writer model protocol mismatch')
    for relative,digest in frozen['files'].items():
        if sha((EXP/relative).read_bytes())!=digest:raise ValueError('Frozen common input changed')
    if sha((EXP/'阶段3_原代码事实核对.json').read_bytes())!=frozen['codex_review_sha256']:
        raise ValueError('Frozen factual sign-off changed')
    libraries=read(EXP/'libraries_frozen_stage2.json')
    for spec in libraries['libraries'].values():
        pool=EXP/spec['path']
        actual={p.relative_to(pool).as_posix():sha(p.read_bytes()) for p in pool.glob('*/*.md')}
        if actual!=spec['files']:raise ValueError('Frozen library changed')
    locks=read(EXP/'阶段2文件校验值.json')
    for row in locks['files']:
        if sha((Path(locks['roots'][row['scope']])/row['path']).read_bytes())!=row['sha256']:
            raise ValueError('Frozen engine, router or stage-two artifact changed')
    outlines=read(EXP/'共同大纲/outlines.json')
    names=read(EXP/'共同大纲/人物姓名对照.json')
    protocol=read(EXP/'测试配置_阶段2.json')
    if list(outlines)!=protocol['works'] or set(names)!=set(outlines):
        raise ValueError('Wrong works or shared name index')
    for rows in outlines.values():
        if [r['episode'] for r in rows]!=list(range(1,11)):raise ValueError('Outline coverage mismatch')
    return outlines,names,libraries


def commitment(key):return sha(json.dumps(key,sort_keys=True,ensure_ascii=False))


def new_allocation(titles):
    rng=secrets.SystemRandom();allocations={};jobs=[];review_order={}
    for title in titles:
        labels=list('ABC');rng.shuffle(labels)
        allocations[title]={label:arm for arm,label in zip(ARMS,labels)}
        for arm,label in zip(ARMS,labels):
            jobs.append({'id':secrets.token_hex(16),'work':title,'condition':arm,'label':label})
        order=[]
        for n in range(1,11):
            row=list('ABC');rng.shuffle(row);order.append(row)
        review_order[title]=order
    rng.shuffle(jobs)
    return {'version':1,'salt':secrets.token_hex(32),'allocations':allocations,
            'jobs':jobs,'review_order':review_order,'created_at':now()}


def validate_allocation(key,titles):
    if set(key['allocations'])!=set(titles) or len(key['jobs'])!=12:
        raise ValueError('Invalid private allocation')
    if len({j['id'] for j in key['jobs']})!=12:raise ValueError('Duplicate opaque job ID')
    for title in titles:
        selected=[j for j in key['jobs'] if j['work']==title]
        if len(selected)!=3 or {j['condition'] for j in selected}!=set(ARMS) or {j['label'] for j in selected}!=set('ABC'):
            raise ValueError('Each work requires one independent A/B/C permutation')
        if any(key['allocations'][title][j['label']]!=j['condition'] for j in selected):
            raise ValueError('Job/allocation mismatch')
        if len(key['review_order'][title])!=10 or any(set(x)!=set('ABC') or len(x)!=3 for x in key['review_order'][title]):
            raise ValueError('Invalid anonymous presentation order')


def configure():
    outlines,names,libraries=verify_frozen()
    status=read(EXP/'status.json')
    if status['stage']<3 or status.get('frozen_outlines')!=40:raise ValueError('Common inputs not ready')
    if status['stage']>5:raise ValueError('Generation cannot resume after blind review starts')
    prompt_hashes={}
    for name in ['reconstruct.txt','route_ids_v3.txt']:
        source=ROOT/'prompts'/name;target=RUNTIME/'prompts'/name
        if target.exists() and target.read_bytes()!=source.read_bytes():raise ValueError('Prompt snapshot changed')
        if not target.exists():target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
        prompt_hashes[name]=sha(source.read_bytes())
    config={'version':'three_arm_writer_v1','requested_model':MODEL,'endpoint':ENDPOINT,
            'thinking':{'type':'disabled'},**PARAMS,'arms':list(ARMS),
            'phase_arms':{k:list(v) for k,v in PHASE_ARMS.items()},
            'common_frozen_record_sha256':sha((EXP/'共同大纲冻结记录.json').read_bytes()),
            'library_frozen_record_sha256':sha((EXP/'libraries_frozen_stage2.json').read_bytes()),
            'stage2_protocol_sha256':sha((EXP/'测试配置_阶段2.json').read_bytes()),
            'engine_sha256':sha((ROOT/'train_deepseek.py').read_bytes()),
            'router_sha256':sha((ROOT/'skill_routing.py').read_bytes()),
            'runner_sha256':sha(Path(__file__).read_bytes()),'prompt_hashes':prompt_hashes,
            'writer_common_context_keys':['work','round','episode_range','frozen_story_outlines','shared_name_index'],
            'writer_condition_difference':'loaded_skills only; selection performed before writing',
            'source_scripts_or_factual_review_feedback_in_context':False,
            'skill_updates_during_testing':False,'final_ai_judge':'Codex'}
    config_path=HOME/'config.json'
    if config_path.exists() and read(config_path)!=config:raise ValueError('Writer runtime changed; use a new version')
    save(config_path,config)
    # Routing receives only the already-frozen common outlines.
    for title,chapters in outlines.items():
        for chapter in chapters:
            path=DATA/title/'outline'/f'ep{chapter["episode"]:03}.txt'
            body=chapter['outline']+'\n'
            if path.exists() and path.read_text(encoding='utf-8')!=body:raise ValueError('Routing input changed')
            if not path.exists():write(path,body)
    if not KEY.exists():
        if list((HOME/'jobs').glob('*/scripts/*.txt')):raise ValueError('Cannot reassign existing generations')
        key=new_allocation(list(outlines));validate_allocation(key,list(outlines))
        save(KEY,key)
        save(COMMITMENT,{'sha256':commitment(key),'method':'salted SHA256; independent per-work A/B/C permutation',
                         'works':4,'planned_versions':12,'reveal_after_score_lock_and_user_request':True})
    key=read(KEY);validate_allocation(key,list(outlines))
    if read(COMMITMENT)['sha256']!=commitment(key):raise ValueError('Blind allocation commitment changed')
    engine.ROOT=RUNTIME;engine.RUN=RUN;engine.DATA=DATA
    engine.MODEL=MODEL;engine.ENDPOINT=ENDPOINT;engine.api=checked_api
    engine.write=write;engine.write_json=save;engine.log=log;engine.ABORT.clear()
    return outlines,names,libraries,key


def initial_context(title,loaded,outlines,names):
    return {'work':title,'round':'heldout_episodes_1_10','episode_range':[1,10],
            'frozen_story_outlines':outlines[title],'shared_name_index':names[title],
            'loaded_skills':[{'path':path,'content':body} for path,body in loaded.items()]}


def validate_initial(initial,title,loaded,outlines,names):
    expected=initial_context(title,loaded,outlines,names)
    if initial!=expected:raise ValueError('Writer initial context differs from frozen inputs and selected cards')
    if set(initial)!={'work','round','episode_range','frozen_story_outlines','shared_name_index','loaded_skills'}:
        raise ValueError('Unapproved writer context field')


def checked_api(stage,label,system,user,**kwargs):
    if stage not in {'flash_probe','route_ids_v3','reconstruct'}:raise ValueError('This held-out run does not allow critic or training calls')
    if stage=='reconstruct':
        history=kwargs.get('history')
        if not history or sha(json.dumps(history,ensure_ascii=False))!=getattr(CURRENT,'history_sha256',None):
            raise ValueError('Writer history is not this job own approved context')
        if system!=engine.prompt('reconstruct') or history[0]!={'role':'system','content':system}:
            raise ValueError('Writer system prompt changed')
        if history[1]!=getattr(CURRENT,'initial_message',None):raise ValueError('Writer initial message changed')
        if kwargs.get('max_tokens')!=12000 or not kwargs.get('json_mode'):
            raise ValueError('Writer output parameters changed')
    text=ORIGINAL_API(stage,label,system,user,**kwargs)
    call=RUNTIME/engine.API_LOCAL.last['call_dir']
    request=read(call/'request.json');meta=read(sorted(call.glob('meta_*.json'))[-1])
    validate_transport(stage,request,meta)
    return text


def validate_transport(stage,request,meta):
    if request['model']!=MODEL or request['thinking']!={'type':'disabled'}:
        raise ValueError('Model or thinking mode changed')
    if meta['model'] not in ALLOWED_MODELS or not meta['reasoning_content_empty']:
        raise ValueError('Provider returned another model or reasoning output')
    if stage=='reconstruct' and (request['temperature']!=.7 or request['max_tokens']!=12000):
        raise ValueError('Unequal writer sampling parameters')


def validate_scripts(value,expected):
    if not isinstance(value,dict) or not isinstance(value.get('episodes'),list):raise ValueError('episodes array missing')
    if any(not isinstance(row,dict) or not isinstance(row.get('episode'),int) or not isinstance(row.get('script'),str) for row in value['episodes']):
        raise ValueError('Invalid episode or script field type')
    rows=engine.validate_scripts(value,expected)
    for row in rows:
        n=row['episode'];text=row['script'].strip()
        if len(re.findall(r'[\u3400-\u9fff]',text))<50:raise ValueError(f'episode {n}: Chinese screenplay missing')
        scene_numbers=re.findall(r'^\s*(\d+)-\d+\s+',text,re.M)
        if not scene_numbers or any(int(x)!=n for x in scene_numbers):raise ValueError(f'episode {n}: scene numbering invalid')
        if not re.search(r'^\s*▲',text,re.M) or not re.search(r'^[^\n：:]{1,25}[：:]\s*\S+',text,re.M):
            raise ValueError(f'episode {n}: screenplay action or dialogue missing')
        if DENIED_OUTPUT.search(text):raise ValueError(f'episode {n}: condition metadata in script')
    return rows


def load_for_job(job,libraries,*,allow_model=True):
    title=job['work'];out=HOME/'jobs'/job['id']/'routes/selection.json'
    arm=job['condition']
    available={} if arm=='empty' else engine.cards(EXP/libraries['libraries'][arm]['path'])
    catalog=make_catalog(available,engine.memory.parse_entry)
    if out.exists():
        trace=read(out)
        loaded,reconstructed=resolve_selection({'selected_ids':trace['requested_ids'],'reason':trace['reason']},available,catalog)
        for key in ['loaded','snapshot_sha256','selected_ids','all_requested_ids_resolved']:
            if trace[key]!=reconstructed[key]:raise ValueError('Saved routing does not match frozen pool')
    else:
        if not allow_model:raise ValueError('Saved routing trace missing; audit cannot call a model')
        loaded=engine.route(title,1,10,available,out)
        trace=read(out)
    if arm=='empty' and loaded:raise ValueError('Empty condition has skill cards')
    if arm!='empty' and not loaded:raise ValueError('Library condition loaded no cards')
    mandatory={c['path'] for c in catalog if c['mandatory']}
    if not mandatory.issubset(loaded):raise ValueError('Mandatory general rules absent')
    if {p:sha(t) for p,t in loaded.items()}!={r['path']:r['sha256'] for r in trace['loaded']}:
        raise ValueError('Loaded card bodies differ from read trace')
    return loaded


def forward_job(job,outlines,names,libraries):
    if engine.ABORT.is_set():raise RuntimeError('Run stopped before this job started')
    title=job['work'];out=HOME/'jobs'/job['id']
    loaded=load_for_job(job,libraries)
    initial=initial_context(title,loaded,outlines,names)
    validate_initial(initial,title,loaded,outlines,names)
    initial_path=out/'initial_context.json'
    if initial_path.exists() and read(initial_path)!=initial:raise ValueError('Initial job context changed')
    save(initial_path,initial)
    history=[{'role':'system','content':engine.prompt('reconstruct')},
             {'role':'user','content':json.dumps(initial,ensure_ascii=False)}]
    CURRENT.initial_message=dict(history[1])
    prior=[]
    for start in range(1,11,3):
        if engine.ABORT.is_set():raise RuntimeError('Run stopped; completed batches retained')
        expected=list(range(start,min(10,start+2)+1))
        target=out/'writer_batches'/f'ep{start:03}-{expected[-1]:03}.json'
        history_sha=sha(json.dumps(history,ensure_ascii=False))
        CURRENT.history_sha256=history_sha
        base={'episodes':expected,'instruction':'按集号顺序重构这些集，每集一个script字段。仅返回约定JSON，不合并、不挪用其他集情节。'}
        if target.exists():
            saved=read(target)
            if saved['history_sha256']!=history_sha:raise ValueError('Saved writer history changed')
            user_text,raw,reference=saved['user_text'],saved['raw_reply'],saved['request']
            rows=validate_scripts(json.loads(raw),expected)
        else:
            error=''
            for attempt in range(3):
                failure_path=out/'validation'/f'ep{start:03}_attempt{attempt}.json'
                if failure_path.exists():
                    error=read(failure_path)['error']
                    continue
                user=dict(base)
                if error:user['previous_validation_error']=error
                user_text=json.dumps(user,ensure_ascii=False)
                try:
                    raw=engine.api('reconstruct',f'{job["id"]}/ep{start:03}-{expected[-1]:03}/candidate_{attempt}',
                                   engine.prompt('reconstruct'),user_text,max_tokens=12000,json_mode=True,history=history)
                except json.JSONDecodeError:
                    error='Response is not valid JSON'
                    save(out/'validation'/f'ep{start:03}_attempt{attempt}.json',{'error':error,'request':dict(engine.API_LOCAL.last)})
                    continue
                reference=dict(engine.API_LOCAL.last)
                try:rows=validate_scripts(json.loads(raw),expected);break
                except (ValueError,KeyError,TypeError) as exc:
                    error=str(exc)
                    save(out/'validation'/f'ep{start:03}_attempt{attempt}.json',{'error':error,'request':reference})
            else:raise ValueError('Writer format validation failed after three attempts')
            save(target,{'episodes':expected,'history_sha256':history_sha,'user_text':user_text,
                         'raw_reply':raw,'request':reference})
        for row in rows:
            n=row['episode'];body=row['script'].strip()+'\n';path=out/'scripts'/f'ep{n:03}.txt'
            if path.exists() and path.read_text(encoding='utf-8')!=body:raise ValueError('Completed script changed')
            write(path,body)
            save(out/'reads'/f'ep{n:03}.json',{'episode':n,'loaded_skills':[{'path':p,'sha256':sha(t)} for p,t in loaded.items()],
               'original_in_writer_input':False,'loss_in_writer_input':False,'writer_has_file_tools':False,
               'request':reference,'prior_reconstructed_episodes_in_context':list(prior),
               'history_sha256':history_sha,'script_sha256':sha(body)})
        history.extend([{'role':'user','content':user_text},{'role':'assistant','content':raw}])
        prior.extend(expected)
        log('batch ready '+job['id']+f' {start}-{expected[-1]}')
    save(out/'forward_complete.json',{'episode_count':10,'episodes':prior,
         'script_hashes':{p.name:sha(p.read_bytes()) for p in sorted((out/'scripts').glob('ep*.txt'))}})
    return job['id']


def update_status(phase,stage,**fields):
    with LOG_LOCK:
        value=read(EXP/'status.json')
        for key in ['error','error_type']:value.pop(key,None)
        started=any((RUNTIME/'calls/reconstruct').glob('**/request.json'))
        value.update(stage=stage,phase=phase,writer_generation_started=started,**fields)
        save(EXP/'status.json',value)


def usage():
    metas=[read(p) for p in (RUNTIME/'calls').glob('**/meta_*.json')]
    requests=[read(p) for p in (RUNTIME/'calls').glob('**/request.json')]
    result={'requested_model':MODEL,'actual_model_ids':sorted({m['model'] for m in metas}),
            'successful_responses':len(metas),'by_stage':dict(Counter(m['stage'] for m in metas)),
            'prompt_tokens':sum(m['usage'].get('prompt_tokens',0) for m in metas),
            'completion_tokens':sum(m['usage'].get('completion_tokens',0) for m in metas),
            'all_requests_thinking_disabled':all(q['thinking']=={'type':'disabled'} for q in requests),
            'all_responses_reasoning_empty':all(m['reasoning_content_empty'] for m in metas),
            'billing_note':'以接入方账单为准；不输出条件对应或逐匿名版本用量。'}
    save(EXP/'测试生成_API用量.json',result)
    return result


def audit_jobs(jobs,outlines,names,libraries):
    records=[];writer_requests=0
    for job in jobs:
        title=job['work'];out=HOME/'jobs'/job['id'];loaded=load_for_job(job,libraries,allow_model=False)
        initial=initial_context(title,loaded,outlines,names)
        if read(out/'initial_context.json')!=initial:raise ValueError('Saved initial context changed')
        history=[{'role':'system','content':engine.prompt('reconstruct')},
                 {'role':'user','content':json.dumps(initial,ensure_ascii=False)}]
        initial_h=sha(json.dumps(initial,ensure_ascii=False))
        prior=[]
        for start in range(1,11,3):
            expected=list(range(start,min(10,start+2)+1))
            saved=read(out/'writer_batches'/f'ep{start:03}-{expected[-1]:03}.json')
            if saved['history_sha256']!=sha(json.dumps(history,ensure_ascii=False)):raise ValueError('Continuity history mismatch')
            request=read(RUNTIME/saved['request']['call_dir']/'request.json')
            call=RUNTIME/saved['request']['call_dir']
            validate_transport('reconstruct',request,read(sorted(call.glob('meta_*.json'))[-1]))
            expected_messages=history+[{'role':'user','content':saved['user_text']}]
            if request['messages']!=expected_messages:raise ValueError('Unexpected writer context')
            if set(request)-{'model','thinking','temperature','messages','max_tokens','stream','response_format'}:
                raise ValueError('Writer received unexpected tools or parameters')
            if request['model']!=MODEL or request['thinking']!={'type':'disabled'} or request['temperature']!=.7 or request['max_tokens']!=12000:
                raise ValueError('Writer parameters differ between jobs')
            rows=validate_scripts(json.loads(saved['raw_reply']),expected)
            for row in rows:
                n=row['episode'];path=out/'scripts'/f'ep{n:03}.txt'
                if path.read_text(encoding='utf-8')!=row['script'].strip()+'\n':raise ValueError('Output differs from accepted model reply')
                trace=read(out/'reads'/f'ep{n:03}.json')
                if trace['prior_reconstructed_episodes_in_context']!=prior or trace['loaded_skills']!=[{'path':p,'sha256':sha(t)} for p,t in loaded.items()]:
                    raise ValueError('Card read or continuity trace mismatch')
                if sha(path.read_bytes())!=trace['script_sha256']:raise ValueError('Script hash mismatch')
            prior.extend(expected)
            history.extend([{'role':'user','content':saved['user_text']},{'role':'assistant','content':saved['raw_reply']}])
            writer_requests+=1
        if prior!=list(range(1,11)):raise ValueError('Episode omission or duplication')
        complete=read(out/'forward_complete.json')
        actual={p.name:sha(p.read_bytes()) for p in sorted((out/'scripts').glob('ep*.txt'))}
        if len(actual)!=10 or actual!=complete['script_hashes']:raise ValueError('Completed artifact hashes mismatch')
        records.append({'opaque_job_id':job['id'],'work':title,'episodes':10,'initial_context_sha256':initial_h,'script_hashes':actual})
    verify_frozen()
    return {'jobs':len(jobs),'episodes':len(jobs)*10,'accepted_writer_requests':writer_requests,
            'all_writer_requests_closed_book':True,'own_history_only':True,
            'all_loaded_cards_match_frozen_pool':True,'common_outlines_and_name_index_match':True,
            'same_writer_prompt_temperature_max_tokens_and_revision_budget':True,
            'no_cross_condition_script_context':True,'formal_script_quality_scoring_started':False,
            'artifacts':records}


def generate(phase):
    outlines,names,libraries,key=configure()
    if phase=='stage4' and read(EXP/'status.json')['stage']>4:raise ValueError('Cannot rewind stage five')
    if phase=='stage5':
        before=[j for j in key['jobs'] if j['condition'] in PHASE_ARMS['stage4']]
        if not (EXP/'第4步_验收.json').exists():raise ValueError('Stage four must pass before combined generation')
        audit_jobs(before,outlines,names,libraries)
    token=os.environ.get('EVAL_API_KEY')
    if not token:raise RuntimeError('EVAL_API_KEY must be supplied to the process')
    os.environ['DEEPSEEK_API_KEY']=token
    stage=4 if phase=='stage4' else 5
    jobs=[j for j in key['jobs'] if j['condition'] in PHASE_ARMS[phase]]
    update_status(f'{phase}_generating',stage,planned_outputs_current_stage=len(jobs),generated_outputs_current_stage=0)
    try:
        reply=engine.api('flash_probe','connectivity','直接按用户要求回答。','只输出OK。',max_tokens=16)
        if reply.strip().upper()!='OK':raise ValueError('Unexpected connection reply')
        public_progress(f'Flash接入通过，thinking disabled；开始本阶段{len(jobs)}份连续剧本。')
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures=[pool.submit(forward_job,j,outlines,names,libraries) for j in jobs]
            for count,future in enumerate(as_completed(futures),1):
                try:future.result()
                except Exception:engine.ABORT.set();raise
                update_status(f'{phase}_generating',stage,generated_outputs_current_stage=count)
                public_progress(f'本阶段剧本完成 {count}/{len(jobs)}。')
        audit=audit_jobs(jobs,outlines,names,libraries)
        usage_record=usage()
        audit.update(all_requests_thinking_disabled=usage_record['all_requests_thinking_disabled'],
                     all_successful_responses_reasoning_empty=usage_record['all_responses_reasoning_empty'],
                     shared_input_and_libraries_unchanged=True,blind_allocation_revealed=False,
                     actual_model_ids=usage_record['actual_model_ids'],completed_at=now())
        save(EXP/f'第{stage}步_验收.json',audit)
        update_status(f'{phase}_complete_awaiting_user_confirmation',stage,
                      generated_outputs_current_stage=len(jobs),generated_episodes_current_stage=len(jobs)*10,
                      total_generated_outputs=8 if stage==4 else 12,total_generated_episodes=80 if stage==4 else 120,
                      ai_review_started=False,allocation_revealed=False,writer_api_successes=usage_record['successful_responses'])
        public_progress(f'第{stage}步完成：{len(jobs)}份、{len(jobs)*10}集，完整性验收通过；未进行质量评审或揭盲。')
    except Exception as exc:
        engine.ABORT.set();usage()
        update_status(f'{phase}_checkpoint_saved_after_error',stage,error_type=type(exc).__name__,error=str(exc)[:250])
        raise


def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['prepare','generate','usage','audit'])
    parser.add_argument('--phase',choices=['stage4','stage5'],default='stage4');args=parser.parse_args()
    if args.command=='generate':generate(args.phase)
    elif args.command=='usage':print(json.dumps(usage(),ensure_ascii=False))
    else:
        outlines,names,libraries,key=configure()
        if args.command=='prepare':public_progress('三组共同写作配置、两套冻结库与私有匿名分配已锁定。未发送API请求。')
        else:
            jobs=[j for j in key['jobs'] if j['condition'] in PHASE_ARMS[args.phase]]
            audit_jobs(jobs,outlines,names,libraries);public_progress('当前阶段全部剧本完整性与上下文核对通过。')


if __name__=='__main__':main()
