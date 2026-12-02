"""Run the unmodified upstream heavy diffuser through the authorized Flash API.

Only skilltrain.workflows.s1_diffuse.run_text is adapted. Its prompt rendering,
per-episode transformation, chapter validation, cache and story assembly remain
the upstream functions. Codex factual review is external and never model input.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading

import train_deepseek as transport

ROOT=Path(__file__).resolve().parent
EXP=ROOT/'evaluations/flash_three_libraries_20261130'
UPSTREAM=ROOT/'upstream/skill-training-main'
VERSION=EXP/'private/upstream_heavy_v1'
API_ROOT=VERSION/'api'
RUN=VERSION/'run'
DATA=VERSION/'data'
MODEL='deepseek-flash-1017'
ENDPOINT='https://api.teamorouter.com/v1/chat/completions'
ACCEPTED_MODELS={'deepseek-v4-1-flash-261017','deepseek-v4.1-flash-1017'}
SYSTEM='You are a helpful assistant.'
ORIGINAL_API=transport.api
LOCK=threading.Lock()

sys.path.insert(0,str(UPSTREAM))
from skilltrain import dataset, prompts
from skilltrain.agent import AgentError
from skilltrain.workflows import s1_diffuse


def sha(value):return hashlib.sha256(value).hexdigest()
def read(path):return json.loads(path.read_text(encoding='utf-8'))


def write(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.tmp')
    temp.write_bytes(text.encode('utf-8'))
    temp.replace(path)


def save(path,value):write(path,json.dumps(value,ensure_ascii=False,indent=2)+'\n')


def log(value):
    line=datetime.now(timezone(timedelta(hours=8))).strftime('%H:%M:%S')+' '+value
    with LOCK:
        print(line,flush=True)
        path=RUN/'progress.log';path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('a',encoding='utf-8',newline='\n') as f:f.write(line+'\n')


def verify_inputs():
    locks=read(EXP/'阶段2文件校验值.json')
    for row in locks['files']:
        path=Path(locks['roots'][row['scope']])/row['path']
        if sha(path.read_bytes())!=row['sha256']:raise ValueError('Stage-two artifact changed')
    libraries=read(EXP/'libraries_frozen_stage2.json')
    for library in libraries['libraries'].values():
        pool=EXP/library['path']
        actual={p.relative_to(pool).as_posix():sha(p.read_bytes()) for p in pool.glob('*/*.md')}
        if actual!=library['files']:raise ValueError('Frozen library changed')
    manifest=read(EXP/'private/inputs.json')
    for work in manifest['works']:
        for episode in work['episodes']:
            source=EXP/'private/data'/work['title']/'human'/f'ep{episode["episode"]:03}.txt'
            if sha(source.read_bytes())!=episode['sha256']:raise ValueError('Source changed')
    return manifest


def configure():
    manifest=verify_inputs()
    if read(EXP/'status.json')['stage']>3:raise ValueError('Cannot replace inputs after generation')
    config={'version':'upstream_heavy_v1','noise':'heavy','requested_model':MODEL,
            'thinking':{'type':'disabled'},'endpoint':ENDPOINT,'system':SYSTEM,
            'source_episodes':40,'outline_workers':8,
            'upstream_diffuser_sha256':sha((UPSTREAM/'skilltrain/workflows/s1_diffuse.py').read_bytes()),
            'upstream_template_sha256':sha((UPSTREAM/'prompts/diffuse_heavy.md').read_bytes()),
            'upstream_renderer_sha256':sha((UPSTREAM/'skilltrain/prompts.py').read_bytes()),
            'adapter_sha256':sha(Path(__file__).read_bytes()),
            'prompt_modified':False,'source_modified':False,
            'source_to_prompt':'one unchanged human episode, no QA feedback or prior draft',
            'output_language':'English, exactly as upstream heavy prompt',
            'prompt_word_target':[500,1200],
            'cli_replacement':'only s1_diffuse.run_text -> Flash HTTP adapter',
            'max_tokens':5000,'temperature':0.2,'accepted_response_model_ids':sorted(ACCEPTED_MODELS)}
    target=VERSION/'config.json'
    if target.exists() and read(target)!=config:raise ValueError('Runtime changed; use a new version')
    save(target,config)
    for name in ['prompts/diffuse_heavy.md','skilltrain/workflows/s1_diffuse.py','skilltrain/prompts.py']:
        target=VERSION/'upstream_snapshot'/name;source=UPSTREAM/name
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists() and target.read_bytes()!=source.read_bytes():raise ValueError('Upstream snapshot changed')
        if not target.exists():shutil.copyfile(source,target)
    for work in manifest['works']:
        for episode in work['episodes']:
            n=episode['episode'];source=EXP/'private/data'/work['title']/'human'/f'ep{n:03}.txt'
            dest=DATA/work['title']/'human'/f'ep{n:02}.txt'
            dest.parent.mkdir(parents=True,exist_ok=True)
            if dest.exists() and dest.read_bytes()!=source.read_bytes():raise ValueError('Working source changed')
            if not dest.exists():shutil.copyfile(source,dest)
    transport.ROOT=API_ROOT;transport.RUN=RUN;transport.MODEL=MODEL;transport.ENDPOINT=ENDPOINT
    transport.write=write;transport.write_json=save;transport.log=log
    transport.ABORT.clear()
    s1_diffuse.run_text=flash_run_text
    return manifest


def flash_run_text(prompt,*,model=None,timeout=1800,retries=2,min_chars=200):
    if model!=MODEL:raise ValueError('Unexpected Flash model request')
    match=re.search(r'^Chapter number: (\d+)\s*$',prompt,re.M)
    if not match:raise ValueError('Missing upstream chapter marker')
    label=f'chapter{int(match[1]):02}/'+sha(prompt.encode())[:16]
    # The complete upstream prompt is the user message, just as in run_text(stdin).
    # No previous outline, correction, library card or reviewer note is supplied.
    for attempt in range(retries+1):
        answer=ORIGINAL_API('upstream_diffuse_heavy',label+f'/text_attempt_{attempt}',SYSTEM,prompt,max_tokens=5000)
        reference=transport.API_LOCAL.last
        path=API_ROOT/reference['call_dir']
        request=read(path/'request.json');meta=read(sorted(path.glob('meta_*.json'))[-1])
        validate_api_response(prompt,request,meta)
        if len(answer)>=min_chars:return answer
    raise AgentError('text call stayed too short after upstream retry budget')


def validate_api_response(prompt,request,meta):
    if request.get('model')!=MODEL or request.get('thinking')!={'type':'disabled'}:
        raise ValueError('Flash or thinking mode mismatch')
    if request['messages']!=[{'role':'system','content':SYSTEM},{'role':'user','content':prompt}]:
        raise ValueError('Non-upstream material entered extraction context')
    if meta['model'] not in ACCEPTED_MODELS:raise ValueError('Provider returned a different model')
    if not meta['reasoning_content_empty']:raise ValueError('Unexpected reasoning output')


def status(phase,**fields):
    record=read(EXP/'status.json')
    for key in ['error','error_type','requires_user_decision_on_revised_extraction_method']:
        record.pop(key,None)
    record.update(stage=3,phase=phase,active_outline_version='upstream_heavy_v1',
                  writer_generation_started=False,frozen_outlines=0,**fields)
    save(EXP/'status.json',record)


def usage():
    records=[read(p) for p in (API_ROOT/'calls').glob('**/meta_*.json')]
    requests=[read(p) for p in (API_ROOT/'calls').glob('**/request.json')]
    result={'version':'upstream_heavy_v1','requested_model':MODEL,
      'actual_model_ids':sorted({r['model'] for r in records}),
      'successful_responses':len(records),'calls_by_stage':dict(Counter(r['stage'] for r in records)),
      'prompt_tokens':sum(r['usage'].get('prompt_tokens',0) for r in records),
      'completion_tokens':sum(r['usage'].get('completion_tokens',0) for r in records),
      'all_requests_thinking_disabled':all(r.get('thinking')=={'type':'disabled'} for r in requests),
      'all_responses_reasoning_empty':all(r['reasoning_content_empty'] for r in records),
      'prior_attempt_usage_file':'阶段3API用量.json','billing_note':'以接入方账单为准。'}
    save(EXP/'阶段3_原代码提取_API用量.json',result)
    return result


def extract(manifest,only_work=None,only_episode=None):
    status('stage_3_upstream_heavy_extracting')
    works=[w for w in manifest['works'] if only_work is None or w['title']==only_work]
    if not works:raise ValueError('Unknown work')
    for work in works:
        s1_diffuse.run(dataset.load(DATA/work['title']),noise='heavy',model=MODEL,workers=8,
                       only=[only_episode] if only_episode is not None else None)
    count=len(list(DATA.glob('*/.cache/heavy/ch*.md')))
    status('stage_3_upstream_heavy_drafts_ready_for_codex_review',upstream_draft_chapters=count)
    usage()


def freeze(manifest):
    qa=read(VERSION/'codex_fact_review.json')
    expected={(w['title'],n) for w in manifest['works'] for n in range(1,11)}
    if qa.get('reviewer')!='Codex' or len(qa.get('episodes',[]))!=40:
        raise ValueError('All 40 episodes require Codex factual review')
    if {(r['work'],r['episode']) for r in qa['episodes']}!=expected:
        raise ValueError('Factual review episode coverage mismatch')
    outlines={w['title']:[] for w in manifest['works']}
    for row in qa['episodes']:
        title,n=row['work'],row['episode']
        if row['status']!='passed':raise ValueError('Factual review is unresolved')
        chapter=DATA/title/'.cache/heavy'/f'ch{n:02}.md'
        source=DATA/title/'human'/f'ep{n:02}.txt'
        if sha(chapter.read_bytes())!=row['outline_sha256'] or sha(source.read_bytes())!=row['source_sha256']:
            raise ValueError('Reviewed source or outline changed')
        outlines[title].append({'episode':n,'outline':chapter.read_text(encoding='utf-8').strip()})
    verify_inputs()
    folder=EXP/'共同大纲';folder.mkdir(parents=True,exist_ok=True)
    for title in outlines:
        source=DATA/title/'story.md'
        # Assemble through the same original diffuser; all chapters must be cached.
        if not source.exists():raise ValueError('Missing upstream story.md')
        expected_story='\n\n---\n\n'.join(e['outline'] for e in outlines[title])
        if dataset.chapters_from(source,1,10)!=expected_story:
            raise ValueError('Upstream story.md does not match reviewed chapters')
        path=folder/(title+'_1-10集大纲.md')
        if path.exists() and path.read_bytes()!=source.read_bytes():raise ValueError('Cannot overwrite frozen outline')
        shutil.copyfile(source,path)
    save(folder/'outlines.json',outlines)
    save(EXP/'共同大纲冻结记录.json',{'version':'upstream_heavy_v1','source_episodes':40,'outline_episodes':40,
       'requested_model':MODEL,'thinking':{'type':'disabled'},'prompt_modified':False,
       'upstream_diffuser_sha256':sha((UPSTREAM/'skilltrain/workflows/s1_diffuse.py').read_bytes()),
       'upstream_template_sha256':sha((UPSTREAM/'prompts/diffuse_heavy.md').read_bytes()),
       'codex_review_sha256':sha((VERSION/'codex_fact_review.json').read_bytes()),
       'files':{p.relative_to(EXP).as_posix():sha(p.read_bytes()) for p in folder.iterdir() if p.is_file()},
       'shared_by':['empty','nixi_baseline','combined'],'writer_generation_started':False})
    status('stage_3_complete_awaiting_user_confirmation',upstream_draft_chapters=40)
    current=read(EXP/'status.json');current['frozen_outlines']=40;save(EXP/'status.json',current)
    log('40 upstream chapters reviewed and frozen. Writer generation has not started.')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['extract','freeze','usage'])
    parser.add_argument('--work');parser.add_argument('--only',type=int)
    args=parser.parse_args();manifest=configure()
    if args.command=='extract':
        token=os.environ.get('EVAL_API_KEY')
        if not token:raise RuntimeError('Process credential EVAL_API_KEY required')
        os.environ['DEEPSEEK_API_KEY']=token
    try:
        if args.command=='extract':extract(manifest,args.work,args.only)
        elif args.command=='freeze':freeze(manifest)
        else:print(json.dumps(usage(),ensure_ascii=False,indent=2))
    except Exception as error:
        status('stage_3_upstream_heavy_checkpoint_saved',error_type=type(error).__name__,error=str(error)[:400])
        usage();raise


if __name__=='__main__':main()
