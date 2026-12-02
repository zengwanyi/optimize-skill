"""Audit two completed experiments; no model requests or re-scoring."""
from pathlib import Path
import hashlib
import json
import statistics as st

ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent
EXP=ROOT/'evaluations/flash_three_libraries_20261130'
ANALYSIS=OUT/'analysis-output'
ORDER=['大婚当日','装穷提亲，娶到全家嫌弃的她','奶奶有我暖余生','进个城，就和大佬闪婚了']
CONDS=['empty','nixi_baseline','combined']
NAMES={'empty':'空库','nixi_baseline':'nixi库','combined':'合并库'}


def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,t):
 p.parent.mkdir(parents=True,exist_ok=True)
 p.write_bytes((t.rstrip()+'\n').encode())
def save(p,d):write(p,json.dumps(d,ensure_ascii=False,indent=2))


def main():
 lock=read(EXP/'评分锁定.json')
 for name,h in lock['score_files'].items():assert sha(EXP/'blind_reviews'/name)==h
 assert sha(EXP/'匿名材料_评审前锁定.json')==lock['anonymous_material_lock_sha256']
 reveal=read(EXP/'揭盲记录.json')
 assert reveal['score_lock_sha256']==sha(EXP/'评分锁定.json')
 ints=read(EXP/'five_point_review_v1/整数评分.json')
 assert ints['source_scores_sha256']==sha(EXP/'five_point_review_v1/scores.json')
 int_by={t:{r['condition']:r['total'] for r in ints['rows'] if r['work']==t} for t in ORDER}
 for row in ints['rows']:
  assert row['total']==sum(row['scores']) and all(isinstance(x,int) for x in row['scores'])
 train=read(ROOT/'runs/five_rounds_v2/completed.json')
 assert train['completed_rounds']==5 and train['source_episodes']==280 and train['scripts']==280
 family_usage=read(ROOT/'runs/five_rounds_v2/usage.json')
 possible={(0,0,0)}
 for _ in range(8):
  possible={(wins+h+a,agree+(h if a else 3-h),ai+a) for wins,agree,ai in possible for a in [0,1] for h in range(4)}
 ai_counts=sorted({ai for wins,agree,ai in possible if wins==22 and agree==18})
 assert ai_counts
 team={'source':'user-confirmed aggregate, 2026-12-01',
       'genres':['都市情感','都市逆袭','乡村','家庭亲情'],
       'genre_label_basis':'session classification; detailed genre tagging not independently audited',
       'members':4,'training_works_per_genre':4,'test_works_per_genre':2,
       'training_works':16,'heldout_works':8,'all_original_works':24,
       'generated_conditions':['empty','own_genre_library'],
       'human_votes_per_test_work':3,'ai_votes_per_test_work':1,
       'humans_exclude_the_trainer':True,'human_votes':24,'ai_votes':8,'all_votes':32,
       'skill_votes':22,'other_votes':10,'mixed_preference_rate':22/32,
       'agreement_human_ai':18,'agreement_total':24,'agreement_rate':18/24,
       'disagreement_human_ai':6,'superseded_agreement_number':19,
       'correction':'用户更正为18/24；19/24为记忆错误，不用于报告结果。',
       'same_batch_binary_aggregate_is_feasible':True,
       'possible_ai_skill_votes_from_aggregates':ai_counts,
       'possible_human_skill_votes_from_aggregates':[22-a for a in ai_counts],
       'raw_votes_and_per_work_results_available':False,
       'all_teammate_training_configs_available':False}
 works=reveal['original_six_dimension_by_work']
 means={c:st.mean(works[t][c] for t in ORDER) for c in CONDS}
 effects={c:{'wins_over_empty':sum(works[t][c]>works[t]['empty'] for t in ORDER),
             'comparisons':4,'primary_score_ratio_to_empty':means[c]/means['empty'],
             'primary_mean_score_difference':means[c]-means['empty'],
             'per_work_primary_score_ratios':{t:works[t][c]/works[t]['empty'] for t in ORDER}}
          for c in ['nixi_baseline','combined']}
 raw5=read(EXP/'five_point_review_v1/scores.json')
 def tie_break_total(title,c):
  label=next(l for l,v in reveal['allocations'][title].items() if v==c)
  return next(r['total'] for r in raw5['rows'] if r['work']==title and r['label']==label)
 decisions={t:max(['nixi_baseline','combined'],key=lambda c:(int_by[t][c],tie_break_total(t,c))) for t in ORDER}
 totals={c:sum(int_by[t][c] for t in ORDER) for c in CONDS}
 assert totals=={'empty':73,'nixi_baseline':84,'combined':83}
 study2={'primary_score_protocol':'six-dimension weighted review, locked before reveal',
         'supplemental_score_protocol':'five items, maximum five each, reviewed after reveal; metric-wise half-up integer display',
         'source_test_works':4,'source_test_episodes':40,'conditions':3,
         'generated_versions':12,'generated_episode_versions':120,
         'generation_repetitions_per_work_condition':1,'codex_judges':1,
         'requested_generation_model':'deepseek-flash-1017','thinking':'disabled',
         'nixi_cards':24,'combined_cards':35,'source_cards_before_merging':65,
         'primary_means':means,'effects':effects,'primary_by_work':works,
         'integer_by_work':int_by,'integer_four_work_totals':totals,
         'integer_score_ratio_to_empty':{c:totals[c]/totals['empty'] for c in ['nixi_baseline','combined']},
         'combined_to_nixi_integer_ratio':totals['combined']/totals['nixi_baseline'],
         'unique_ranking_with_recorded_five_point_tie_break':decisions,
         'combined_vs_nixi_wins':sum(v=='combined' for v in decisions.values()),
         'nixi_vs_combined_wins':sum(v=='nixi_baseline' for v in decisions.values()),
         'no_generated_script_changed_for_report':True}
 sourcefiles=[ROOT/'runs/five_rounds_v2/completed.json',ROOT/'runs/five_rounds_v2/config.json',
              ROOT/'runs/five_rounds_v2/verification.json',ROOT/'runs/five_rounds_v2/usage.json',
              EXP/'评分锁定.json',EXP/'揭盲记录.json',EXP/'生成参数_三组共用_生成前锁定.json',
              EXP/'共同大纲冻结记录.json',EXP/'来源清单.json',EXP/'libraries_frozen_stage2.json',
              EXP/'five_point_review_v1/整数评分.json',EXP/'five_point_review_v1/scores.json']
 data={'report_date':'2026-12-01','primary_questions':['题材库相对空库有无观察到偏好优势','合并库是否额外优于nixi库'],
       'study1':team,'study2':study2,'audited_family_training':{
        'complete':train,'new_paid_responses_this_run':family_usage['current_run_calls'],
        'all_successful_responses_including_pilots':family_usage['calls'],
        'new_paid_prompt_tokens_this_run':family_usage['current_run_prompt_tokens'],
        'new_paid_completion_tokens_this_run':family_usage['current_run_completion_tokens']},
       'provenance':{p.relative_to(ROOT).as_posix():sha(p) for p in sourcefiles},
       'paper_sources':{'paper':'https://arxiv.org/pdf/2607.27557v2','implementation':'https://github.com/skilltraining-project/skill-training'},
       'no_independence_assumption_for_judges_or_episodes':True,'p_values':None,'confidence_intervals':None,
       'score_ratios_are_not_ratio_scale_measurements_of_actual_writing_quality':True}
 save(ANALYSIS/'data/verified_metrics.json',data)
 save(ANALYSIS/'data/user_confirmed_experiment1.json',team)
 write(ANALYSIS/'analysis-report.md','''# 双实验严格分析摘要

问题是已训练库相对空库有没有本次可观察到的偏好优势，以及整合后的库是否额外超过nixi库。实验一依据用户最终确认的汇总；实验二依据生成前锁定配置、揭盲承诺与评分哈希核对，不再生成文本或重新评分。

实验一：16部训练、8部测试，共24部原始作品。每部测试3位非训练者和1个AI各投一票，共32票，22票选择技能库，22/32=68.75%，支持与其他选择之比22:10=2.2:1。人工与AI相符18/24=75%，不符6/24=25%。此前19/24已被用户更正，禁用于结果。32是人机混合投票数，24是逐人工票与同剧AI票的一致性比较数，独立测试作品只有8部。

实验二：4部新测试，每部三组，12版120集。原六维盲评中nixi、合并各自对空库为4胜0负；评分比各为1.026784和1.022646。后续五项整数复评的四部合计为84:83:73，nixi/空库=1.150685，合并/空库=1.136986，合并/nixi=0.988095。后一口径知晓身份且整数化，不能与前一盲评混成独立实验。用已保存原始半分作唯一排序的次级依据，nixi与合并各胜2部，胜负比2:2。

评分比依赖主观评分尺度，不能写成实际写作质量提高2.68%或15.07%。4/4只描述本次4部作品，不代表新剧本100%有效。第一组22/32也不是纯人工胜率，无法与论文纯人工49/75直接做优劣推断。

## 结论候选

结论一：当前样本有技能库带来正向偏好信号。证据是实验一22/32与实验二两库各4/4。允许说本次观察到优势；禁止写成稳定、显著或普遍有效。缺少逐票明细、生成重复与独立外部评委。决定：保留为观察。

结论二：整合库尚无额外优势。证据是合并:nixi的整数合计83:84，作品层面2:2；原盲评均分也略低于nixi。允许说本次未见合并收益；禁止说合并必然有害。决定：保留有限结论；下一步用等载入长度、路由对照核查。

结论三：未证明效果低于论文。两边数据、模型、训练次数和指标不同；本实验没有跑论文的完整行为指标。允许说尚未建立可比复现；禁止说论文效果被推翻或所有差距归因于no thinking。决定：修正原先预期。
''')
 details=[]
 for c in ['nixi_baseline','combined']:
  vals=[effects[c]['per_work_primary_score_ratios'][t] for t in ORDER]
  diffs=[works[t][c]-works[t]['empty'] for t in ORDER]
  details.append(f"{NAMES[c]}：4部逐作品评分比均值{st.mean(vals):.6f}，样本SD={st.stdev(vals):.6f}；原分差均值{st.mean(diffs):.6f}，样本SD={st.stdev(diffs):.6f}。这些SD仅描述四部既定作品的差异，不是模型随机生成方差。主报告汇总比使用先等权汇总分数再取比，不能与逐作品比值均值混用。")
 write(ANALYSIS/'stats-appendix.md','''# 统计单位与证据边界

实验一的偏好率为22/(8×4)=68.75%，人机一致率为18/(8×3)=75%。前者是32次混合偏好判断；后者是24次人机成对一致比较。8是测试作品数；24是全部原始作品数时又表示16训练加8测试，须在语境中区分。相同AI判断在同一作品的3个人机比较中重复使用，组内人工评价者也跨作品出现，不能把24或32当独立作品数。

在同批严格二选一假设下，22个技能库支持票和18个人机一致比较在数学上可兼容。仅由汇总，AI技能票可能4、5、6或7，人工技能票对应18、17、16或15；纯人工偏好率不能唯一恢复。这里的代数可能范围不是置信区间。没有原始逐作品逐评委票表，不计算Cohen/Fleiss kappa、逐题材胜率或人类多数票胜出的作品数。

实验二的主要评价单位为每作品每条件的一次10集连续生成。4个作品、3组、每格生成重复数1，评委1。40个源剧集扩展为120个分集评分；这些评分在作品内相关，不能当120次独立实验。后续五项复评的单位是每份完整10集稿，共12份，仍不是新的生成重复。

主证据是揭盲前锁定六维评分。五项半分尺度复评发生于揭盲后，整数展示按每维四舍五入再相加。大婚两库整数同为20，唯一名次用已保存的五项原始总分nixi19、合并18打破同分；这是展示和次级排序，不是独立投票，也没有改写20分本身。

'''+ '\n\n'.join(details)+'''

不作逐集t检验、逐票二项检验、独立行bootstrap或多组显著性筛选。没有独立重复生成，不估计随机生成误差，不报告p值、95%CI、标准化效应量或统计显著。所报告的原分差与评分比只用于描述本次样本。无检验，因此多重检验校正不适用。

评分没有客观比例尺度属性。84/73或82.18125/80.0375只是当前标尺下的评分比，不能当真实写作质量倍数。换用五项标准、揭盲后判断、整数化均会改变数值；不能挑较大的比值作为唯一主结论。

两次实验复用了已训技能库，实验二还依据先前表现选择nixi作比较对象，不是两套完全独立训练重复。论文的行为指标、人类偏好投票、本组混合投票、Codex评分并非同一种结果变量，不能直接相减做跨研究显著性推断。
''')
 make_figures(data)
 write(ANALYSIS/'figure-catalog.md','''# 图表目录

## figure-01-primary-score-ratios.png / .pdf

数据：data/verified_metrics.json中实验二原六维盲评。用途：展示两库对同作品空库的评分比，区分方向一致与幅度不大。每部作品各两根柱，1代表与空库同分，纵轴从0开始；无误差条、CI或显著性标记。注意四部均在1上方但很接近1，不能从4/4推断普遍100%有效。该图支持继续核查局部行为改善，而非认定巨大总体收益。

## figure-02-preference-and-agreement.png / .pdf

数据：用户2026-12-01最终确认的实验一汇总。用途：并列呈现两种分母，防止把68.75%有效率误写成人机一致率。左图22个支持技能库与10个其他选择，共32票，其中24人工加8AI；右图18个人机一致与6个不一致，共24次比较。没有置信区间。注意一张图代表混合偏好，另一张代表一致性；它们不能互相替代，也不等于32或24部独立作品。该图支持保留人工评价，不把AI判断当真值。
''')
 print(json.dumps({'analysis_ready':True,'team_preference':'22/32 = 68.75%','human_ai_agreement':'18/24 = 75%',
       'binary_aggregate_feasible':bool(ai_counts),'primary_ratios':{c:effects[c]['primary_score_ratio_to_empty'] for c in effects},
       'integer_ratios':study2['integer_score_ratio_to_empty'],'no_new_model_calls':True},ensure_ascii=False))


def make_figures(data):
 import matplotlib
 matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 from matplotlib.font_manager import FontProperties
 import numpy as np
 font=FontProperties(fname=r'C:\Windows\Fonts\msyh.ttc')
 plt.rcParams.update({'font.family':font.get_name(),'axes.unicode_minus':False,'pdf.fonttype':42,'font.size':11})
 folder=ANALYSIS/'figures';folder.mkdir(parents=True,exist_ok=True)
 fig,ax=plt.subplots(figsize=(11,5.6),layout='constrained')
 x=np.arange(4);width=.33
 for offset,c,color in [(-width/2,'nixi_baseline','#277C8E'),(width/2,'combined','#BD671B')]:
  vals=[data['study2']['effects'][c]['per_work_primary_score_ratios'][t] for t in ORDER]
  bars=ax.bar(x+offset,vals,width,label=NAMES[c],color=color)
  ax.bar_label(bars,labels=[f'{v:.3f}' for v in vals],padding=4,fontsize=10)
 ax.axhline(1,color='#555',linestyle='--',linewidth=1,label='空库＝1')
 ax.set_xticks(x,['大婚当日','装穷提亲','奶奶有我暖余生','进城闪婚'])
 ax.set_ylim(0,1.16);ax.set_ylabel('原六维盲评评分比：技能库 / 同剧空库')
 ax.set_title('实验二：四部作品均为正向，小幅评分差异')
 ax.legend(loc='lower right');ax.spines[['right','top']].set_visible(False)
 for ext in ['png','pdf']:fig.savefig(folder/f'figure-01-primary-score-ratios.{ext}',dpi=180)
 plt.close(fig)
 fig,axs=plt.subplots(1,2,figsize=(11,5),layout='constrained')
 charts=[([22,10],['选技能库：22','其他选择：10'],'混合偏好率 22/32＝68.75%\n24人工判断＋8个AI判断'),
         ([18,6],['一致：18','不一致：6'],'人机一致率 18/24＝75%\n8部作品×3次人工与AI比较')]
 for ax,(values,labels,title) in zip(axs,charts):
  ax.pie(values,labels=labels,startangle=90,colors=['#277C8E','#D7DDE3'],wedgeprops={'width':.5,'edgecolor':'white'},textprops={'fontsize':11})
  ax.set_title(title,fontsize=12)
 fig.suptitle('实验一：偏好率与人机一致率是两个指标',fontsize=14)
 for ext in ['png','pdf']:fig.savefig(folder/f'figure-02-preference-and-agreement.{ext}',dpi=180)
 plt.close(fig)


if __name__=='__main__':main()
