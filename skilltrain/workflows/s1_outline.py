"""逐集压缩提纲；同一目录保存提纲、当前事实表及独立历史记录。"""
from __future__ import annotations
import argparse,hashlib,json,re
from pathlib import Path
from config.model_api import get_outline_api,use_model_api
from config import model as model_config
from skilltrain import agent,prompts,dataset
from skilltrain.files import archive

def save(path,value):
 path.parent.mkdir(parents=True,exist_ok=True)
 tmp=path.with_suffix(path.suffix+'.pending');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n');tmp.replace(path)
def digest(text):return hashlib.sha256(text.encode()).hexdigest()
def parse(text):
 text=re.sub(r'^```(?:json)?\s*','',text.strip(),count=1).removesuffix('```').strip()
 try:return json.loads(text)
 except json.JSONDecodeError as e:raise ValueError('回复不是合法JSON：'+e.msg) from None
def empty():return {'截至集数':0,'事实':[],'角色认知':[],'观众已知':{},'未解问题':[]}
def numbered(n,text):return '\n'.join(f'{n}:L{i} {line}' for i,line in enumerate(text.splitlines(),1))
def evidence(ref,sources,n):
 if not isinstance(ref,str):raise ValueError('来源必须为集号:L行号')
 match=re.fullmatch(r'(\d+):L(\d+)',ref)
 if not match:raise ValueError('来源格式必须为集号:L行号')
 ep,line=map(int,match.groups())
 if ep>n or ep<1 or ep not in sources:raise ValueError('禁止引用未来或缺失集数')
 lines=sources[ep].splitlines()
 if not 1<=line<=len(lines) or not lines[line-1].strip():raise ValueError('来源行不存在或为空')
 return lines[line-1]
def validate(d,n,sources,old,retired):
 if not isinstance(d,dict) or set(d)!={'集数','标题','提纲','事实表','历史变更'} or d['集数']!=n:raise ValueError('输出须包含正确集号、标题、提纲、事实表、历史变更')
 if not isinstance(d['标题'],str) or not 1<=len(d['标题'])<=30:raise ValueError('标题应为30字内短标题')
 if not isinstance(d['提纲'],str):raise ValueError('提纲须为字符串')
 errors=[]
 length=len(re.sub(r'\s+','',d['提纲']))
 if not 40<=length<=300:errors.append(f'上次提纲实际{length}字，硬性上限300字。此次把正文压到约180字，删除次要细节和重复解释；事实表不计入正文字数')
 f=d['事实表']
 if not isinstance(f,dict) or set(f)!={'截至集数','事实','角色认知','观众已知','未解问题'} or f['截至集数']!=n:raise ValueError('事实表结构或截至集数错误，不能输出历史证据字段')
 if not isinstance(f['事实'],list) or len(f['事实'])>20:raise ValueError('最多20条活跃事实')
 ids=[]
 for row in f['事实']:
  if set(row)!={'编号','内容','性质','来源'}:raise ValueError('每条事实只含编号、内容、性质和来源')
  if not isinstance(row['编号'],str) or not re.fullmatch(r'F\d+',row['编号']) or row['编号'] in retired:raise ValueError('事实编号错误或复用了已归档编号')
  ids.append(row['编号'])
  if not isinstance(row['内容'],str) or not 1<=len(row['内容'])<=60:errors.append(f"事实{row['编号']}内容过长：{row['内容']}。请缩为60字内单一命题")
  if row['性质'] not in ['已确认事实','角色说法','未证实推测','待核对']:raise ValueError('事实性质错误')
  if not isinstance(row['来源'],list):raise ValueError('来源须为数组')
  if not 1<=len(row['来源'])<=3:errors.append(f"事实{row['编号']}须使用1—3个原稿行号引用")
  for ref in row['来源']:evidence(ref,sources,n)
 if len(set(ids))!=len(ids):raise ValueError('事实编号重复')
 if not isinstance(f['未解问题'],list):raise ValueError('未解问题须为数组')
 qids=[]
 for row in f['未解问题']:
  if not isinstance(row.get('编号'),str) or not re.fullmatch(r'Q\d+',row['编号']) or row['编号'] in retired:raise ValueError('问题编号错误或复用')
  if type(row.get('首次出现集')) is not int or not 1<=row['首次出现集']<=n:raise ValueError('问题出现集不能超前')
  qids.append(row['编号'])
 if len(set(qids))!=len(qids):raise ValueError('问题编号重复')
 def known(values):
  if not isinstance(values,dict):raise ValueError('已知信息须为字典')
  missing=sorted(set(values)-set(ids))
  if missing:errors.append('认知表含已归档或不存在的编号'+','.join(missing)+'，请从观众已知及所有角色已知中删除这些键，不要重新加入旧事实')
  invalid={k:v for k,v in values.items() if type(v) is not int or not 1<=v<=n}
  if invalid:errors.append('这些获知集数无效，必须为1至本集整数：'+str(invalid))
 known(f['观众已知'])
 if not isinstance(f['角色认知'],list):raise ValueError('角色认知须为数组')
 for person in f['角色认知']:
  known(person.get('已知'))
  for key,allowed in [('仅听说',ids),('尚未知',ids+qids)]:
   if not isinstance(person.get(key),list):raise ValueError('角色认知须为数组')
   if any(i not in allowed for i in person[key]):errors.append('角色认知引用了不存在或已归档的信息：'+str(person))
  if set(person['已知']) & set(person['尚未知']):raise ValueError('同一角色不能同时知道和不知道同一命题')
 if not isinstance(d['历史变更'],list):raise ValueError('历史变更须为数组')
 olditems={r['编号']:r for r in old['事实']+old['未解问题']};current=set(ids+qids);changes=set()
 for change in d['历史变更']:
  if change.get('编号') not in olditems:raise ValueError('历史变更只能指向先前已有编号')
  changes.add(change['编号'])
  if not change.get('原因'):raise ValueError('历史变更缺少原因')
  for ref in change.get('来源',[]):evidence(ref,sources,n)
 if set(olditems)-current-changes:errors.append('移除旧条目前必须给出归档/失效/解决原因：'+','.join(sorted(set(olditems)-current-changes)))
 for row in f['事实']:
  prior=olditems.get(row['编号'])
  correction=any(h.get('编号')==row['编号'] and h.get('处理')=='纠正' for h in d['历史变更'])
  if prior and not correction and (row['内容']!=prior['内容'] or row['性质']!=prior['性质']):errors.append(f"事实{row['编号']}被改写。未变事实请逐字保留旧内容；状态变化请移除旧编号、写历史变更并使用新编号")
 if errors:raise ValueError('\n'.join(errors))
 return d

def write_chapters(sources, name, out, api, settings):
    chapters = []
    for number, source in sorted(sources.items()):
        case = out / '.记录' / f'ep{number:02}'
        case.mkdir(parents=True, exist_ok=True)
        cached = case / '章节.json'
        prompt = prompts.render_selected('outline', episode_number=number, screenplay=source)
        if cached.exists():
            chapter = json.loads(cached.read_text())
        else:
            for attempt in range(settings['attempts']):
                (case / f'请求_{attempt + 1}.txt').write_text(prompt)
                with use_model_api(api):
                    chapter = agent.run_text(prompt, model=api.api_model, timeout=settings['timeout'],
                                             retries=settings['retries'], min_chars=1).strip()
                (case / f'回复_{attempt + 1}.txt').write_text(chapter)
                heading, _, body = chapter.partition('\n')
                if (re.fullmatch(rf'# Chapter {number}: [^\n]+', heading) and body.strip()
                        and not re.search(r'^# Chapter ', body, re.M)):
                    break
                prompt += f'\n请只返回第 {number} 集的规定标题和非空正文。'
            else:
                raise ValueError(f'第{number}集未返回有效章节')
            save(cached, chapter)
        chapters.append(chapter)
    (out / f'{name}_new.txt').write_text('\n\n'.join(chapters) + '\n')
    save(out / '生成状态.json', {'状态':'完成','已完成集数':len(chapters),'总集数':len(sources)})
    return out

def run(sources,name,out):
 settings=model_config.get("outline")
 if sorted(sources)!=list(range(1,len(sources)+1)):raise ValueError('需要从第一集开始的连续原稿')
 api=get_outline_api();out=out.resolve();out.mkdir(parents=True,exist_ok=True)
 prompt_name=prompts.selected('outline')
 template=(prompts.PROMPT_DIR/f'{prompt_name}.md').read_text()
 schema = 'compact-outline-v2-no-review' if '{{fact_memory}}' in template else 'chapter-markdown-v1'
 config={'schema':schema,'source_hashes':{str(n):digest(t) for n,t in sources.items()},'prompt_sha256':digest(template),
         'model':api.api_model,'thinking':api.thinking,'max_tokens':api.max_tokens,'base_url':api.base_url,'prompt':prompt_name,'parameters':settings}
 cfgpath=out/'生成配置.json'
 if cfgpath.exists() and json.loads(cfgpath.read_text())!=config:raise ValueError('本目录已有不同配置或输入，请使用新的输出文件夹')
 save(cfgpath,config)
 if schema == 'chapter-markdown-v1':
  return write_chapters(sources,name,out,api,settings)
 old=empty();retired=set();chapters=[];history=[]
 for n,source in sorted(sources.items()):
  assert old['截至集数']==n-1,'不能把最终事实表用于先前集数'
  case=out/'.记录'/f'ep{n:02}';case.mkdir(parents=True,exist_ok=True);cached=case/'结果.json'
  if cached.exists():d=validate(json.loads(cached.read_text()),n,sources,old,retired)
  else:
   refs={ref for f in old['事实'] for ref in f['来源']}
   memory={**old,'已归档编号':sorted(retired),'历史证据':{r:evidence(r,sources,n-1) for r in sorted(refs)}}
   base=prompts.render_selected('outline',episode_number=n,screenplay=numbered(n,source),previous_screenplay=numbered(n-1,sources[n-1]) if n>1 else '无，第一集。',fact_memory=json.dumps(memory,ensure_ascii=False,separators=(',',':')))
   issue='';draft='';start=1
   prior=sorted(case.glob('回复_*.txt'),key=lambda p:int(p.stem.split('_')[-1]))
   if prior:
    last=prior[-1];draft=last.read_text();start=int(last.stem.split('_')[-1])+1
    try:
     validate(parse(draft),n,sources,old,retired)
     errorpath=case/f'问题_{start-1}.txt';issue=errorpath.read_text() if errorpath.exists() else '上次生成未保存完成，请保持原稿依据并重试'
    except ValueError as e:issue=str(e)
   for attempt in range(start,start+settings["attempts"]):
    prompt=base+('\n此前校验问题（全部修正）：'+issue+'。修订下方上一版JSON，只修正明确错误，保留正确字段及编号，不要重新扩写正文。重新输出完整JSON，不得补写未来答案。\n待修订JSON：'+draft if issue else '')
    (case/f'请求_{attempt}.txt').write_text(prompt)
    with use_model_api(api):raw=agent.run_text(prompt,model=api.api_model,timeout=settings["timeout"],retries=settings["retries"],min_chars=80)
    response=case/f'回复_{attempt}.txt';response.write_text(raw);draft=raw
    try:
     d=validate(parse(raw),n,sources,old,retired)
    except ValueError as e:
     error=str(e);issue=error;(case/f'问题_{attempt}.txt').write_text(error);continue
    save(cached,d);save(case/'来源记录.json',{'模型':api.api_model,'thinking':api.thinking,'回复':str(response),'回复sha256':digest(raw)})
    break
   else:
    save(out/'生成状态.json',{'状态':'失败','已完成集数':n-1,'失败集数':n,'总集数':len(sources),'模型':api.api_model,'thinking':api.thinking,'原因':issue})
    raise ValueError(f'第{n}集反复未通过检查：{issue}')
  olditems={x['编号']:x for x in old['事实']+old['未解问题']};newids={x['编号'] for x in d['事实表']['事实']+d['事实表']['未解问题']}
  for change in d['历史变更']:history.append({'集数':n,**change,'旧条目':olditems[change['编号']]})
  retired.update(set(olditems)-newids);old=d['事实表'];chapters.append(f"# Chapter {n}: {d['标题']}\n\n{d['提纲']}")
  (out/f'{name}_new.txt').write_text('\n\n'.join(chapters)+'\n');save(out/f'{name}_事实表.json',old)
  (out/f'{name}_历史变更.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in history))
  save(out/'生成状态.json',{'状态':'完成' if n==len(sources) else '进行中','已完成集数':n,'总集数':len(sources),'模型':api.api_model,'thinking':api.thinking})
  print(f'[压缩提纲] {name} 第{n}集完成；活跃事实{len(old["事实"])}条',flush=True)
 return out

def main(argv=None):
 parser=argparse.ArgumentParser(prog="python -m skilltrain outline",description=__doc__)
 group=parser.add_mutually_exclusive_group(required=True);group.add_argument('--source',type=Path);group.add_argument('--work',type=Path)
 parser.add_argument('--name');parser.add_argument('--out',type=Path);args=parser.parse_args(argv)
 if args.source:
  raw=args.source.read_text();heads=list(re.finditer(r'^EP\s+(\d+)\b',raw,re.M))
  if not heads:raise ValueError('原稿TXT须按EP 1、EP 2等分集')
  sources={int(m[1]):raw[m.start():heads[i+1].start() if i+1<len(heads) else len(raw)].strip() for i,m in enumerate(heads)}
  name=args.name or args.source.stem
 else:
  work=dataset.load(args.work);sources={n:p.read_text() for n,p in work.human_episodes().items()};name=args.name or work.name
 out=args.out or Path('output/dagang')/(name+'_new')
 result=run(sources,name,out)
 if args.work:
  text=(result/f"{name}_new.txt").read_text()
  if work.story_path.exists() and work.story_path.read_text()!=text:archive(work.story_path)
  work.story_path.write_text(text)

if __name__=='__main__':main()
