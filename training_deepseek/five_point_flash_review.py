"""Evidence validation for Codex's new five-item, post-reveal review."""
import argparse
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
import re

import codex_blind_review as original

EXP=original.EXP
OUT=EXP/'five_point_review_v1'
METRICS=['独白通顺','事实准确','细节充实','节奏好','动作具体']


def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,d):
 p.parent.mkdir(parents=True,exist_ok=True)
 p.write_bytes((json.dumps(d,ensure_ascii=False,indent=2)+'\n').encode())


def verify():
 original.check_lock()
 lock=read(OUT/'复评前标准锁定.json')
 assert sha(OUT/'评分标准.md')==lock['rubric_sha256']
 assert sha(EXP/'评分锁定.json')==lock['original_score_lock_sha256']


def show(work,first,last):
 verify()
 for e in original.packet(work)['episodes']:
  if first<=e['episode']<=last:
   print('\n=====第'+str(e['episode'])+'集=====')
   for l in 'ABC':print('\n---'+l+'---\n'+e['versions'][l])


def record(path):
 verify();incoming=read(path)
 if (OUT/'五项评分锁定.json').exists():raise ValueError('Scores locked')
 file=OUT/'scores.json'
 d=read(file) if file.exists() else {'reviewer':'Codex','allocation_known':True,'unit':'one complete ten-episode version','metrics':METRICS,'maximum_each':5,'maximum_total':25,'rows':[]}
 for r in incoming['rows']:
  work,label=r['work'],r['label'];scores=r['scores']
  assert label in ['A','B','C'] and len(scores)==5 and len(r['evidence'])==5
  assert all(isinstance(x,(int,float)) and 0<=x<=5 and x*2==round(x*2) for x in scores)
  packet=original.packet(work)
  for item in r['evidence']:
   ep=item['episode'];assert ep in range(1,11) and len(item['quote'])>=5 and item['note']
   assert re.sub(r'\s+','',item['quote']) in re.sub(r'\s+','',packet['episodes'][ep-1]['versions'][label]),f'Quote not found: {work}/{label}/{ep}/{item["quote"]}'
  row={**r,'total':sum(scores),'rated_at':datetime.now(timezone(timedelta(hours=8))).isoformat()}
  prior=next((x for x in d['rows'] if (x['work'],x['label'])==(work,label)),None)
  if prior:
   assert {k:v for k,v in prior.items() if k!='rated_at'}=={k:v for k,v in row.items() if k!='rated_at'}
  else:d['rows'].append(row)
 save(file,d)
 print(f'五项复评已保存{len(d["rows"])}/12份，逐项引句通过校验。')


if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('command',choices=['show','record']);p.add_argument('--work');p.add_argument('--first',type=int,default=1);p.add_argument('--last',type=int,default=10);p.add_argument('--file',type=Path)
 a=p.parse_args()
 if a.command=='show':show(a.work,a.first,a.last)
 else:record(a.file)
