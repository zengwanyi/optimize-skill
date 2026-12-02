"""Export the user's integer score view; preserve all underlying judgments."""
import csv
from datetime import datetime,timedelta,timezone
from decimal import Decimal,ROUND_HALF_UP
import hashlib
import io
import json
from pathlib import Path

import five_point_flash_review as review

EXP=review.EXP
OUT=review.OUT
ORDER=['大婚当日','装穷提亲，娶到全家嫌弃的她','奶奶有我暖余生','进个城，就和大佬闪婚了']
CONDS=['empty','nixi_baseline','combined']
NAMES={'empty':'空库','nixi_baseline':'nixi库','combined':'合并库'}


def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,t):
 p.parent.mkdir(parents=True,exist_ok=True)
 p.write_bytes((t.rstrip()+'\n').encode())
def save(p,d):write(p,json.dumps(d,ensure_ascii=False,indent=2))
def integer(v):return int(Decimal(str(v)).quantize(Decimal('1'),rounding=ROUND_HALF_UP))


def main():
 review.verify()
 raw=read(OUT/'scores.json')
 assert len(raw['rows'])==12
 assert {(r['work'],r['label']) for r in raw['rows']}=={(t,l) for t in ORDER for l in 'ABC'}
 for r in raw['rows']:
  assert r['total']==sum(r['scores'])
  p=review.original.packet(r['work'])
  for e in r['evidence']:
   import re
   assert re.sub(r'\s+','',e['quote']) in re.sub(r'\s+','',p['episodes'][e['episode']-1]['versions'][r['label']])
 old=read(EXP/'评分锁定.json')
 for n,h in old['score_files'].items():assert sha(EXP/'blind_reviews'/n)==h
 stamp=datetime.now(timezone(timedelta(hours=8))).isoformat()
 lock={'locked_at':stamp,'scores_sha256':sha(OUT/'scores.json'),'rubric_sha256':sha(OUT/'评分标准.md'),
       'parts_sha256':{p.name:sha(p) for p in (OUT/'parts').glob('*.json')},
       'reviewed_whole_versions':12,'evidence_items':60,'allocation_known_to_reviewer':True,
       'quality_judgments_by':'Codex reading full texts','old_six_dimension_score_files_unchanged':True}
 path=OUT/'五项评分锁定.json'
 if path.exists():assert read(path)['scores_sha256']==lock['scores_sha256']
 else:save(path,lock)
 supplement='''# 整数展示规则补充

用户在本轮五项复评后要求“用整数”。保留Codex已给的五项半分尺度原始判断及60处证据，单项按四舍五入转为0—5整数，五项整数相加为0—25总分。不能把原总分独立四舍五入，否则可能与表内五项和不一致。

各作品仍按完整1—10集每版整体评价。四部合计满分100，直接相加，不作平均后再取整。这里是评分展示精度调整，没有重新生成稿件或为了排名重新改分；原六维盲评分不变。

整数化会改变接近分数的排序或产生并列，不把一分差认定为稳定优势。本轮评委已知身份，明确属于揭盲后复评。
'''
 write(OUT/'整数评分规则.md',supplement)
 reveal=read(EXP/'揭盲记录.json')
 rows=[]
 for title in ORDER:
  for condition in CONDS:
   label=next(l for l,c in reveal['allocations'][title].items() if c==condition)
   source=next(r for r in raw['rows'] if (r['work'],r['label'])==(title,label))
   values=[integer(v) for v in source['scores']]
   rows.append({'work':title,'label':label,'condition':condition,'condition_name':NAMES[condition],
                'scores':values,'total':sum(values),'source_half_point_scores':source['scores'],
                'evidence':source['evidence']})
 totals={c:sum(r['total'] for r in rows if r['condition']==c) for c in CONDS}
 result={'version':'five_point_integer_display_v1','metrics':review.METRICS,'maximum_each':5,
         'maximum_total_per_work':25,'maximum_four_work_total':100,'rounding':'ROUND_HALF_UP each metric, then sum',
         'reviewer':'Codex','allocation_known':True,'original_manual_judgments_locked':True,
         'source_scores_sha256':sha(OUT/'scores.json'),'integer_rule_sha256':sha(OUT/'整数评分规则.md'),
         'rows':rows,'four_work_totals':totals,'inferential_statistics':None}
 save(OUT/'整数评分.json',result)
 header='| 剧本 | 方案（原标签） | 独白通顺 | 事实准确 | 细节充实 | 节奏好 | 动作具体 | 总分/25 |'
 table=[header,'|---|---|---:|---:|---:|---:|---:|---:|']
 for r in rows:
  table.append('| '+' | '.join(map(str,[r['work'],r['condition_name']+'（'+r['label']+'）',*r['scores'],r['total']]))+' |')
 total_table=['| 方案 | 四部合计/100 |','|---|---:|']+['| '+NAMES[c]+' | '+str(totals[c])+' |' for c in sorted(CONDS,key=lambda c:totals[c],reverse=True)]
 body='''# 用户指定五项：整数评分及揭盲结果

按独白通顺、事实准确、细节充实、节奏好、动作具体五项，单项满分5、单部总分25。Codex重读12份完整1—10集稿件，先记录五项半分原始判断，再根据用户“用整数”的要求对每项四舍五入并重新相加。此表不能与之前六维100分盲评直接换算。未新增DeepSeek调用，未改写稿件。

“独白通顺”按人物内心独白、自语和自述的连贯与自然度理解，未擅自替换为对白；无独白不因数量少扣分。事实以冻结共同大纲和姓名表为准，不凭原稿记忆判定未指定的音译。

分组承诺、旧评分哈希及12份匿名稿与生成任务的对应已验证。本轮已知身份，属于揭盲后复评；原六维盲评分保持原样。

'''+ '\n'.join(table)+'\n\n## 四部等权合计\n\n'+'\n'.join(total_table)+'''

这次nixi库和合并库都比空库得分高；nixi合计比合并只高1分，不能据此宣称稳定优胜。大婚当日两库并列，装穷提亲和进城闪婚合并较高，奶奶有我暖余生nixi较高。整数化压缩了细微差异，排序和此前半分总分可能不同。

具体依据：大婚空库先让霍云亭看清秦岚，之后又等待母亲和辨认声音，知情状态冲突；装穷nixi把两千万元股份写成两成，合并也有姐妹顺序错误；奶奶空库第3—4集重复且缺掉产权协议/账本，nixi第8集补出孩子实际护奶开口；进城合并细节和内心表达较充分，但新增拿走手机后仍称无手机，事实准确项因此不能高分。两种库都没有消除事实问题。

## 各项引句和解释

'''
 for r in rows:
  body+=f"### {r['work']} · {r['condition_name']}（{r['label']}）\n\n"
  for name,score,evidence in zip(review.METRICS,r['scores'],r['evidence']):
   body+=f"**{name}：{score}/5**（第{evidence['episode']}集）\n\n> {evidence['quote']}\n\n{evidence['note']}\n\n"
 write(OUT/'五项复评结果.md',body)
 buf=io.StringIO(newline='');cw=csv.writer(buf)
 cw.writerow(['剧本','标签','方案',*review.METRICS,'总分'])
 for r in rows:cw.writerow([r['work'],r['label'],r['condition_name'],*r['scores'],r['total']])
 (OUT/'整数评分.csv').write_bytes(('\ufeff'+buf.getvalue()).encode())
 save(OUT/'整数评分验收.json',{'passed':True,'reviewed_versions':12,'evidence_items_verified':60,
      'all_metric_scores_integer':all(isinstance(x,int) and 0<=x<=5 for r in rows for x in r['scores']),
      'all_totals_equal_metric_sum':all(r['total']==sum(r['scores']) for r in rows),
      'prior_blind_scores_unchanged':True,'external_model_calls_added':0,'allocation_known':True,
      'integer_display_does_not_claim_a_new_blind_review':True})
 # Historical reports stay intact; this new report has its own hashes.
 save(OUT/'交付校验值.json',{p.name:sha(p) for p in OUT.iterdir() if p.is_file() and p.name!='交付校验值.json'})
 status=read(EXP/'status.json');status.update(five_point_post_reveal_review_complete=True,
        five_point_integer_report='five_point_review_v1/五项复评结果.md',five_point_reviewed_versions=12,
        five_point_metrics_maximum_each=5,five_point_scores_are_integers=True)
 save(EXP/'status.json',status)
 print(json.dumps({'four_work_totals':totals,'rows':[{k:r[k] for k in ['work','label','condition_name','scores','total']} for r in rows]},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
