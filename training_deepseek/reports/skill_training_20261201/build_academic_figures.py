"""Render academic report figures from verified, previously scored artifacts."""
from pathlib import Path
import hashlib
import json
import warnings

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import PercentFormatter
import numpy as np

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[1]
ANALYSIS=OUT/'analysis-output'
FIG=ANALYSIS/'figures'
FIG.mkdir(parents=True,exist_ok=True)
COLORS={'empty':'#8C959F','nixi_baseline':'#0072B2','combined':'#D55E00'}
NAMES={'empty':'空库','nixi_baseline':'nixi库','combined':'合并库'}
TITLES=['大婚当日','装穷提亲，娶到全家嫌弃的她','奶奶有我暖余生','进个城，就和大佬闪婚了']
SHORT=['大婚当日','装穷提亲','奶奶有我暖余生','进城闪婚']
FONT=FontProperties(fname=r'C:\Windows\Fonts\msyh.ttc')
plt.rcParams.update({'font.family':FONT.get_name(),'axes.unicode_minus':False,
                     'pdf.fonttype':42,'font.size':10,'axes.titlesize':10,
                     'axes.labelsize':9,'xtick.labelsize':8.5,'ytick.labelsize':9,
                     'legend.fontsize':8.5,'savefig.facecolor':'white'})


def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,s):p.write_bytes((s.rstrip()+'\n').encode())
def export(fig,name):
 for ext in ['png','pdf']:
  fig.savefig(FIG/f'{name}.{ext}',dpi=320,bbox_inches='tight',pad_inches=.07)
 plt.close(fig)


def box(ax,x,y,w,h,label,fill='#EFF4F8',size=9):
 p=FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.008,rounding_size=0.015',
                 edgecolor='#52677A',facecolor=fill,linewidth=.9)
 ax.add_patch(p);ax.text(x+w/2,y+h/2,label,ha='center',va='center',fontsize=size)


def arrow(ax,a,b,label=None,dashed=False,rad=0):
 ax.annotate('',xy=b,xytext=a,arrowprops={'arrowstyle':'->','color':'#52677A','lw':1.0,
             'linestyle':'--' if dashed else '-','connectionstyle':f'arc3,rad={rad}'})
 if label:ax.text((a[0]+b[0])/2,(a[1]+b[1])/2,label,ha='center',fontsize=8)


def method_figure():
 fig,ax=plt.subplots(figsize=(8.0,4.3));ax.set_xlim(0,1);ax.set_ylim(0,1);ax.axis('off')
 ax.text(.01,.97,'(a) 外部技能库训练：固定模型参数，仅更新技能卡',fontsize=11,weight='bold')
 xs=[.02,.185,.35,.515,.68,.845];w=.132;y=.68;h=.14
 labels=['原稿 $x$','退化大纲 $o$','写作器 $F$','重构稿 $\\hat{x}$','文字差异 $\\ell$','归并与更新\n技能库 $M$']
 for x,label in zip(xs,labels):box(ax,x,y,w,h,label,fill='#EAF2F8' if '技能库' not in label else '#FFF0E8')
 for a,b in zip(xs,xs[1:]):arrow(ax,(a+w,y+h/2),(b-.01,y+h/2))
 # Orthogonal supervision path keeps the dashed line clear of the panel title.
 sx=xs[0]+w/2;tx=xs[4]+w/2
 ax.plot([sx,sx,tx],[y+h+.005,.88,.88],ls='--',color='#52677A',lw=1)
 arrow(ax,(tx,.88),(tx,y+h+.005),dashed=True)
 ax.text(.405,.90,'原稿仅用于对照监督',ha='center',fontsize=8.5,color='#52677A')
 arrow(ax,(xs[5]+w/2,y-.015),(xs[2]+w/2,y-.015),dashed=True,rad=-.24)
 ax.text(.64,.50,'下一轮读取更新后的卡片；保留实际读取记录',ha='center',fontsize=8.5,color='#52677A')
 ax.text(.01,.39,'(b) 两个实验：实验2复用实验1已训练的技能库',fontsize=11,weight='bold')
 box(ax,.02,.07,.45,.25,'实验1：四题材独立训练\n16部训练 → 4个题材库；8部留出测试\n有库 / 空库；3位非训练者 + 1个AI\n32次偏好判断，24次人机比较',size=9)
 box(ax,.53,.07,.45,.25,'实验2：三组生成对照\n空库 / nixi库 / 四题材合并库\n4部新作 × 10集 × 3组 = 120集\nFlash关闭thinking；Codex先盲评后揭盲',fill='#FFF5EF',size=9)
 export(fig,'cs-fig01-method-and-design')


def votes_figure(d):
 fig,axs=plt.subplots(1,2,figsize=(7.8,2.55),layout='constrained')
 s=d['study1']
 groups=[(s['skill_votes'],s['all_votes'],'(a) 有库版本偏好','24个人工判断 + 8个AI判断','选择有库','其他选择'),
         (s['agreement_human_ai'],s['agreement_total'],'(b) 人工与AI一致','8部作品 × 3次人机比较','一致','不一致')]
 for ax,(positive,n,title,subtitle,a,b) in zip(axs,groups):
  rate=positive/n
  ax.barh(.56,rate,height=.3,color=COLORS['nixi_baseline'])
  ax.barh(.56,1-rate,left=rate,height=.3,color='#DCE2E8')
  ax.text(rate/2,.56,f'{a}\n{positive}/{n}',ha='center',va='center',color='white',fontsize=10)
  ax.text(rate+(1-rate)/2,.56,f'{b}\n{n-positive}/{n}',ha='center',va='center',fontsize=9)
  ax.text(.5,.94,f'{rate:.2%}',ha='center',fontsize=17,weight='bold')
  ax.text(.5,.14,subtitle,ha='center',fontsize=8.5,color='#52677A')
  ax.set_title(title,pad=11);ax.set_xlim(0,1);ax.set_ylim(0,1.15)
  ax.set_xticks([0,.25,.5,.75,1]);ax.xaxis.set_major_formatter(PercentFormatter(1));ax.set_yticks([])
  ax.spines[['left','right','top']].set_visible(False)
 export(fig,'cs-fig02-votes-and-agreement')


def primary_figure(d):
 s=d['study2'];fig,axs=plt.subplots(1,2,figsize=(8.3,4.0),gridspec_kw={'width_ratios':[1.55,1]},layout='constrained')
 y=np.arange(5)
 for delta,c,marker in [(-.12,'nixi_baseline','o'),(.12,'combined','s')]:
  vals=[s['effects'][c]['per_work_primary_score_ratios'][t] for t in TITLES]
  vals.append(s['effects'][c]['primary_score_ratio_to_empty'])
  axs[0].scatter(vals,y+delta,color=COLORS[c],marker=marker,s=36,label=NAMES[c],zorder=3)
  for i,v in enumerate(vals):axs[0].annotate(f'{v:.3f}',(v,i+delta),xytext=(4,-3),textcoords='offset points',fontsize=8)
 axs[0].axvline(1,color='#78838D',ls='--',lw=.9);axs[0].axhline(3.5,color='#DCE2E8',lw=.8)
 axs[0].set_yticks(y,SHORT+['汇总']);axs[0].invert_yaxis();axs[0].set_xlim(.998,1.069)
 axs[0].set_xticks([1,1.02,1.04,1.06]);axs[0].set_xlabel('评分比：该库 / 空库（1＝同分）')
 axs[0].set_title('(a) 相对空库的原六维盲评分比')
 axs[0].legend(loc='lower right',frameon=False)
 vals=[s['primary_by_work'][t]['combined']-s['primary_by_work'][t]['nixi_baseline'] for t in TITLES]
 vals.append(s['primary_means']['combined']-s['primary_means']['nixi_baseline'])
 for i,v in enumerate(vals):
  axs[1].hlines(i,0,v,color=COLORS['combined'] if v>0 else COLORS['nixi_baseline'],lw=2)
  axs[1].scatter(v,i,color=COLORS['combined'] if v>0 else COLORS['nixi_baseline'],s=35,zorder=3)
  axs[1].annotate(f'{v:+.2f}',(v,i),xytext=(-5 if v<0 else 5,-3),textcoords='offset points',ha='right' if v<0 else 'left',fontsize=8.5)
 axs[1].axvline(0,color='#78838D',ls='--',lw=.9);axs[1].axhline(3.5,color='#DCE2E8',lw=.8)
 axs[1].set_yticks(y,[]);axs[1].invert_yaxis();axs[1].set_xlim(-1.65,.95)
 axs[1].set_xlabel('原分差：合并 − nixi（百分制）');axs[1].set_title('(b) 合并库的增量表现')
 for ax in axs:ax.spines[['top','right']].set_visible(False);ax.grid(axis='x',alpha=.12)
 export(fig,'cs-fig03-primary-paired-results')


def supplementary_figure(integer_rows):
 conds=['empty','nixi_baseline','combined']
 matrix=np.array([[sum(r['scores'][j] for r in integer_rows if r['condition']==c) for j in range(5)] for c in conds])
 totals=matrix.sum(axis=1)
 assert list(totals)==[73,84,83]
 fig,axs=plt.subplots(1,2,figsize=(8.0,3.3),gridspec_kw={'width_ratios':[1.7,1]},layout='constrained')
 im=axs[0].imshow(matrix,cmap='YlGnBu',vmin=0,vmax=20,aspect='auto')
 for i in range(3):
  for j in range(5):axs[0].text(j,i,str(matrix[i,j]),ha='center',va='center',color='white',fontsize=11)
 axs[0].set_xticks(range(5),['独白','事实','细节','节奏','动作'])
 axs[0].set_yticks(range(3),[NAMES[c] for c in conds]);axs[0].set_title('(a) 每项四部累计（满分20）')
 fig.colorbar(im,ax=axs[0],shrink=.75,pad=.02,ticks=[0,10,20])
 bars=axs[1].bar(range(3),totals,color=[COLORS[c] for c in conds],width=.6)
 axs[1].bar_label(bars,padding=4,fontsize=11)
 axs[1].set_xticks(range(3),[NAMES[c] for c in conds]);axs[1].set_ylim(0,100)
 axs[1].set_ylabel('四部总分 / 100');axs[1].set_title('(b) 五项整数总分')
 axs[1].spines[['right','top']].set_visible(False);axs[1].grid(axis='y',alpha=.15)
 export(fig,'cs-fig04-post-reveal-five-metrics')
 return matrix.tolist()


def library_figure():
 src=read(ROOT/'evaluations/flash_three_libraries_20261130/来源清单.json')
 count={x['source']:x['card_count'] for x in src['libraries']}
 counts=[count[c] for c in ['emotion','nixi','rural','family']]
 folders=['00_general_rules','01_craft_elements','02_genre_specifics']
 base=ROOT/'evaluations/flash_three_libraries_20261130/libraries'
 values={c:[len(list((base/pool/'memory'/f).glob('*.md'))) for f in folders] for c,pool in [('nixi_baseline','nixi_baseline'),('combined','combined_candidate_v1')]}
 assert values=={'nixi_baseline':[2,19,3],'combined':[3,15,17]}
 fig,axs=plt.subplots(1,2,figsize=(8.0,3.2),layout='constrained')
 bars=axs[0].bar(range(4),counts,color=['#8C959F',COLORS['nixi_baseline'],'#8C959F','#8C959F'],width=.62)
 axs[0].bar_label(bars,padding=3);axs[0].set_xticks(range(4),['都市情感','都市逆袭','乡村','家庭亲情'],rotation=15,ha='right')
 axs[0].set_ylim(0,30);axs[0].set_ylabel('技能卡数量');axs[0].set_title('(a) 四个来源库：合计65张')
 bottoms=np.zeros(2);x=np.arange(2)
 for j,(label,color) in enumerate(zip(['通用','技巧','题材'],['#8C959F','#0072B2','#E69F00'])):
  heights=np.array([values[c][j] for c in ['nixi_baseline','combined']])
  axs[1].bar(x,heights,bottom=bottoms,color=color,label=label,width=.57)
  for i,h in enumerate(heights):axs[1].text(i,bottoms[i]+h/2,str(h),ha='center',va='center',color='white' if j!=2 else '#1D252D',fontsize=9)
  bottoms+=heights
 for i,v in enumerate(bottoms):axs[1].text(i,v+1,f'{int(v)}张',ha='center',fontsize=10)
 axs[1].set_xticks(x,['nixi库','合并库']);axs[1].set_ylim(0,41);axs[1].set_ylabel('目录中的卡片数')
 axs[1].set_title('(b) 测试库的目录组成');axs[1].legend(loc='upper left',frameon=False,ncol=3,columnspacing=.7,handlelength=.9,fontsize=7.5)
 for ax in axs:ax.spines[['top','right']].set_visible(False);ax.grid(axis='y',alpha=.12)
 export(fig,'cs-fig05-library-composition')
 return {'raw_source_counts':count,'condition_folder_counts':values}


def main():
 d=read(ANALYSIS/'data/verified_metrics.json')
 for rel,h in d['provenance'].items():assert sha(ROOT/rel)==h,rel
 assert d['study1']['skill_votes']==22 and d['study1']['agreement_human_ai']==18
 integer_rows=read(ROOT/'evaluations/flash_three_libraries_20261130/five_point_review_v1/整数评分.json')['rows']
 method_figure();votes_figure(d);primary_figure(d)
 dimensions=supplementary_figure(integer_rows);libraries=library_figure()
 derived={'no_new_generations_or_quality_judgments':True,'post_reveal_integer_dimension_sums':dimensions,
          'condition_order':['empty','nixi_baseline','combined'],'library_inventory':libraries,
          'source_metrics_sha256':sha(ANALYSIS/'data/verified_metrics.json'),
          'figure_files':{p.name:sha(p) for p in FIG.glob('cs-fig*.*')}}
 write(ANALYSIS/'data/academic_derived.json',json.dumps(derived,ensure_ascii=False,indent=2))
 write(ANALYSIS/'figure-catalog.md','''# 学术版图表目录

图1 cs-fig01-method-and-design：训练循环与双实验设计示意。仅描述已执行的流程，不表示损失下降或学习曲线。原稿进入文字差异比较，写作者只读取退化提纲与技能卡；实验2复用实验1的技能库，不是独立训练重复。

图2 cs-fig02-votes-and-agreement：实验一22/32偏好率与18/24一致率。两个面板分别以32与24为分母，8部作品是共同聚类单位；未显示CI，不把票数当独立作品数。该图要求读者区分“选择谁”和“人机是否同向”。

图3 cs-fig03-primary-paired-results：原六维盲评的作品内评分比和合并减nixi的原分差。汇总行先按作品等权平均再取比；右侧为四个分差的均值。数据来自生成前定义、揭盲前锁定的评分。每格仅一次生成，无误差条或显著性标记。比值是主观评分标尺的描述，非真实质量倍数。图表支持小幅正向观察与合并增量不稳定的结论。

图4 cs-fig04-post-reveal-five-metrics：揭盲后五项整数复评的累计维度分与总分。每维四部累计满分20，总分满分100。数据为已存每项半分判断四舍五入后的整数，不进行新评分。不同维度可同分；要求唯一版本名次时仍用原始五项细分分数作为次级依据，不改整数。此图仅作补充诊断，不是独立盲评重复。

图5 cs-fig05-library-composition：四个来源库的65张卡与两种测试库的目录构成。计数来自来源清单及冻结目录。卡片数不是token量或执行率，结构变化也不证明性能变化的原因；这张图用于约束“合并必然更好”的解释，提示检索与执行需要单独消融。

所有学术版图均提供PNG阅读版和PDF矢量版；未虚构训练收敛曲线、重复生成、CI或p值。此前figure-01、figure-02保留为历史分析图，学术版正文只使用cs-fig前缀的五幅图。
''')
 print('五幅学术版图及PDF矢量源已生成；源评分哈希保持一致。')


if __name__=='__main__':main()
