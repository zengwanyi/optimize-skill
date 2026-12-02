"""Evidence-based Codex factual copyedits, separate from original Flash outputs.

The original diffuser, prompt, sources and model chapter caches are never edited.
This file records explicit before/after spans, reviews all forty episodes, and
publishes one common input for the three conditions. It does not call a model.
"""
from __future__ import annotations
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import zipfile

import run_flash_upstream_diffuse as r
from stage3_codex_fact_review import REVIEW

A='大婚当日'
B='装穷提亲，娶到全家嫌弃的她'
C='奶奶有我暖余生'
D='进个城，就和大佬闪婚了'

# Literal spans: only factual attribution, names, units, invented completion,
# or source ambiguity. No craft guidance, new dialogue, or scene improvement.
PATCHES={
(A,1):[
 ("destroying her own chance to marry into the wealthiest family in the province.","destroying Liu Ruyan's chance to marry into the wealthiest family in the province.",'消除机会归属的歧义：失去儿媳机会的是柳如烟'),
 ("Huo Yunting tried to intervene and explain, but Liu Ruyan silenced him and turned to the crowd,", "Liu Ruyan rejected an attempted explanation and turned to the crowd,",'第1集霍的发言与其第3至6集到场线冲突，不据孤立标签补他已站在现场'),
 ("Qin Lan replied that she herself was that person, that her mother-in-law Qin Lan was the richest in the province, and that she was the daughter-in-law Qin Lan had recognized.","Qin Lan knew she was the wealthy matriarch being invoked, while Liu Ruyan relied on her position as Qin Lan's chosen daughter-in-law.",'秦岚母亲、柳如烟儿媳的关系已明确，不能写秦岚是自己的婆婆或儿媳'),
 ("She then turned to Liu Ruyan and promised","Qin Lan then turned to Liu Ruyan and promised",'明确保证者为秦岚，消除承接上句柳如烟的代词歧义'),
],
(A,5):[
 ("She struck Liu Ruyan across the face.","The violent confrontation continued.",'捂脸动作与打人台词标签冲突，不能据此强定全部施受关系'),
 ("Qin Lan seized on the broken bracelet, threatening to make Liu Ruyan stay with it forever.","The confrontation escalated around the broken bracelet.",'碎玉威胁台词的施受归属冲突，保留冲突不强指秦岚威胁柳'),
 ("and he answered her as his mother.","and he addressed her as his mother-in-law.",'王琴是霍云亭岳母，不能成为生母'),
 ("then asked how he was going to greet his mother-in-law and noted that the auspicious hour was almost upon them, asking whether his mother had come with him.","then noted that the auspicious hour was almost upon them and asked whether his mother had come with him.",'礼貌亲属称呼与问句不应展开成另一次迎接岳母的安排'),
 ("and he turned to his mother, who asked what was the matter with him.","and Wang Qin asked what was the matter with him.",'此处搭话者为现场王琴，霍尚未找到秦岚'),
],
(A,9):[
 ("and his mother would be proven wrong about his judgment.","and he hoped to use the project to justify his choice of marriage.",'原稿我的眼光是错的人称有矛盾，保留争取项目证明选择的意图，不伪造原句的肯否'),
 ("A warm-toned memory surfaced, in which Liu Ruyan privately panicked that the lie she had once told to attract Huo Yunting's attention—that she knew the Qin Lan Group—had been remembered by him.","Liu Ruyan privately panicked because Huo Yunting remembered her earlier lie about knowing the chairman of the Qin Lan Group. A separate recollection then established the origin of the company's name.",'柳的内心与秦怀恩创办集团的独立回忆不能混成柳知晓的记忆'),
],
(A,10):[
 ("Hu Yunting","Huo Yunting",'统一霍云亭的姓名转写'),
 ("Hu family","Huo family",'统一霍家姓氏转写'),
 ("He had made her sign a share transfer agreement to that effect.","A share-transfer agreement was among the documents Qin Lan held during that recollection.",'原稿仅呈现合同封面及罢免授权，未交代丈夫强令签署已完成'),
 ("That memory was the only thing standing between her and total surrender.","",'删除未获原稿证实的唯一条件推断；现实决定只是暂代董事长'),
],
(B,1):[
 ("his black backpack open to reveal neat stacks of gold bars.","with gold bars and the other gifts prepared nearby.",'金条展示包与提亲旧包连续性不清，只保留已备礼品仍未送到林家'),
 ("a man worth hundreds of millions","a man worth over a hundred million",'上亿不等于确定数亿元，避免放大数额'),
 ("Lin Guofu's daughter by his current wife Wang Xiulan","Lin Guofu's daughter, accompanied by Wang Xiulan",'当前称谓与待遇不足以确认雪晴的生母，保留明确父女关系'),
 ("Her half-sister Lin Xiaoman, the daughter of an earlier union,","Her sister Lin Xiaoman,",'原稿未明确两女是否同父异母，不增设婚史'),
 ("Lin Guofu himself wonders aloud why his two daughters should be treated so differently.","Lin Guofu disparages Xiaoman by comparing her unfavorably with Xueqing.",'都是我的女儿怎么差这么多指女儿比较，不是父亲反省待遇不同'),
],
(B,3):[
 ("the old man's grandfather had saved Guofu's life","Chengchuan's grandfather had saved Guofu's life",'救命者是顾承川祖父顾正山，不是林父的祖父'),
 ("asked him to call her by name—she wanted to say a few words to him.","asked whether she could say a few words to him.",'原稿仅追到门口请求单谈，没有要求对方改用其名字称呼'),
],
(B,4):[
 ("how his relatives had settled her future","how her family had settled her future",'安排小满替嫁的是林家，不是顾家亲属'),
 ("Chengchuan first answered that he would, then corrected himself: he dealt with problems by talking them through, not by cursing.","Chengchuan said problems should be discussed rather than answered with abuse.",'会/不的断句不清，不能据此写成先承认会家暴再改口'),
 ("Xueqing snapped that eighty thousand was not eight hundred","Xueqing snapped that eight hundred thousand was not eight hundred",'八十万元为800000，不是80000'),
],
(B,5):[
 ("its twin still on her wrist","another bracelet visible on her wrist",'手部动作出现两镯，但未交代成对遗物关系'),
 ("she had worn its pair for years","she had kept her mother's bracelet for years",'不把两镯误扩成确定成对的母亲遗物'),
 ("He reminded her of what had happened earlier, when the creditors had told her to take him away and she had refused, and had asked him whether he was willing.","Xiaoman recalled that Chengchuan had insisted on asking her consent rather than accepting the marriage imposed by her family.",'台词说话人错位：先前是顾尊重小满意愿；不是催债人要求领走顾'),
 ("so she owed the Lin family no debt of gratitude.","so she did not have to repay the Lin family's debt of gratitude to his grandfather.",'无需替林家报恩，不是女孩欠林家恩情'),
],
(B,6):[
 ("a man eighty thousand in debt","a man eight hundred thousand in debt",'恢复八十万元数额'),
 ("used the marriage certificate to go after Xueqing","used the betrothal document to go after Xueqing",'婚书是旧订婚凭据，不是已领结婚证'),
],
(B,7):[
 ("shabby guest room in the old house","shabby guest room at the Lin family's home",'住的是林家安排的破客房，未搬回顾祖屋'),
 ("Jiarning","Jiaming",'家明姓名转写错误'),
],
(B,10):[
 ("a slip of paper with Lin Xiaoxuan's name on it in her hand","a slip of paper in her hand",'纸片林晓萱与林小满冲突，只保留拿纸片行为，不造新身份'),
 ("a couple of pounds of meat","two jin (one kilogram) of meat",'两斤约1公斤，不能精确等同两英磅'),
],
(C,2):[
 ("the doctor, whose face bore a fresh injury.","the doctor.",'无因果的伤容细节不作为医生的新人物事实'),
 ("stay overnight for observation against lung infection","remain in hospital for observation against lung infection",'需住院观察未限定仅一夜'),
],
(C,4):[
 ("touting the brand's long history","touting the brand's twenty-year history",'保留触发恐惧的顾氏食品20年广告标记'),
],
(C,5):[
 ("At the clinic, Gu Zhenshan reviewed his notes","At the clinic, a clinician reviewed notes",'问诊者误标寻孙祖父同名，按诊室功能称谓，不造祖父已见孙'),
 ("When Gu Zhenshan asked","When the clinician asked",'同一问诊角色归属'),
 ("Gu Zhenshan explained","The clinician explained",'同一问诊角色归属'),
 ("Xiao Man","Xiaoman",'统一小满姓名拼写'),
 ("Deyong","Dayong",'统一周大勇姓名拼写'),
],
(C,6):[
 ("That night there was a knock at the door, and Qin Yulan opened it to find the son of Zhou Dayong standing outside with a folded quilt and a backpack. He explained that his second brother had said they no longer needed it and had sent him to deliver it.","That night a young family member delivered a quilt. His message linked it to the second brother, without clearly establishing who had supplied it.",'送被者标大勇儿子、却称二哥、秦又问二强，亲属标签冲突；不自行判定真正赠予者'),
],
(C,7):[
 ("She turned to Gu Xiaoman, who put down her paper and pencil and came over, and the girl urged her grandmother to take up her old trade again. Qin Yulan's expression softened as she looked at her granddaughter, and Gu Xiaoman smiled back at her.","Gu Xiaoman put down his paper and pencil and came over. Qin Yulan considered taking up her old trade again, and her expression softened as she looked at the boy.",'顾小满是男孩；末句奶奶再干老本行误标儿童，不能把第8集开口提前'),
],
(C,8):[
 ("Xiaoman, still writing, quietly agreed that the writing was good.","",'写字夸赞句错标儿童，不据此补第8集市场前已恢复说话'),
],
(C,9):[
 ("soothed the girl","soothed the boy",'小满为男孩'),
 ("looking at her with wet eyes","looking at him with wet eyes",'小满为男孩'),
 ("did not make the girl a real grandchild","did not make the boy a real grandchild",'小满为男孩'),
 ("protect her grandmother","protect his grandmother",'小满为男孩'),
 ("told the girl that","told the boy that",'小满为男孩'),
 ("find Xiaoman and bring her back","find Xiaoman and bring him back",'失踪孙子为男孩'),
 ("Smiling at the girl","Smiling at the boy",'小满为男孩'),
 ("buy meat for her","buy meat for him",'小满为男孩'),
 ("Xiaoman turned her head at the word \"meat,\" and Qin Yulan, still holding the money as they walked, told her that their Xiaoman needed to eat plenty of meat to grow strong and tall.","Xiaoman expressed that he wanted meat, and Qin Yulan, still holding the money as they walked, told him that their Xiaoman needed to eat plenty of meat to grow strong and tall.",'保留小满恢复说话后表达想吃肉，不误写女童'),
],
(D,4):[
 ("Fu Yuzhi's answer was simple and absolute: himself. He was the reason.","Fu Yuzhi briefly affirmed his decision.",'原稿仅简短应答，不能扩写成自我身份宣告'),
],
(D,5):[
 ("She was alarmed at whatever he was saying and tried to signal him to stop, but he kept going, arguing that there was nothing wrong with being a son-in-law of a wealthy family and that without the two of them she would never have become this heiress and would not dare break off the engagement. A voice on the other end of the line—their father's—cut him off and told him to say no more.","She overheard the call, which concerned Jiang Ji's childhood betrothal to the Su heiress and the claim that her status depended on his family, giving them leverage to prevent her from breaking the engagement.",'千金是苏家小姐不是顾盼儿；父子标签不清不强指逐句发言者'),
 ("Fu Yuzhi began to answer with a string of unfamiliar words.","",'结尾乱码不足以确认为人物另说外语，不补清晰答复'),
],
(D,6):[
 ("She offered a quiet word about falling leaves, and then told him he was a good man.","She told him he was a good man.",'孤立落叶片段无清晰剧情意义，不能展开新谈话'),
],
(D,9):[
 ("Su Yueyao denied knowing her, then immediately contradicted herself by calling her Liu Chunhua and declaring herself Chunhua's oldest and closest friend, now going by the name Wei Yi. Gu Pan'er insisted she had the wrong person and that she was not this Chunhua, privately panicking that her face had been recognized despite her surgery and resolving to admit nothing. Su Yueyao kept pressing, claiming Gu Pan'er resembled her dearest friend while simultaneously insisting she did not know this country bumpkin and would not be latched onto. She then returned to demanding the dress.","Gu Pan'er recognized Su Yueyao as her childhood friend Liu Chunhua and introduced herself using her restored name, Gu Weiyi. Su Yueyao denied that she was Chunhua and refused to acknowledge their past friendship, then returned to demanding the dress.",'恢复姓名与发小身份依据前集确定；整容台词归属混乱，不造顾整容或顾即刘春花'),
],
(D,10):[
 ("The assistant explained that the lady had already paid for the dress.","The assistant explained that the dress Gu Pan'er wore had already been paid for.",'明确付款状态指顾所穿的裙，避免误读苏已买下；不补谁亲自付款'),
 ("Gu Pan'er gave a quiet assent.","Gu Pan'er reacted without yet agreeing to sell.",'五倍时嗯不足以视为同意，明确答卖发生在十倍'),
 ("He told her he would give ten times the price, beginning to say that even at ten times they would not—when Gu Pan'er, eyes wide, cut in that at ten times they would sell.","As Su Yueyao's offer reached ten times the original price—a million yuan—Fu Yuzhi began to refuse it, but Gu Pan'er cut in that at ten times they would sell.",'十倍出价者苏月瑶、顾卖裙；不能把傅写成向苏买裙，接凭证不补到账'),
],
}

NAMES={
A:{'Qin Lan':'秦岚','Huo Yunting / Huo Yun Ting':'霍云亭','Liu Ruyan':'柳如烟','Wang Qin':'王琴',"Qin Huai'en":'秦怀恩'},
B:{'Gu Chengchuan / Chengchuan':'顾承川','Gu Zhengshan':'顾正山','Chen Li':'陈莉','Lin Guofu':'林国富','Wang Xiulan':'王秀兰','Lin Xueqing / Xueqing':'林雪晴','Lin Xiaoman / Xiaoman':'林小满','Liu Wei':'刘伟','Zhou Jiaming / Jiaming':'周家明（家明）','Manager Zhao':'赵经理'},
C:{'Qin Yulan':'秦玉兰','Gu Xiaoman / Xiaoman':'顾小满（男孩）','Zhou Dayong':'周大勇','Liu Caixia':'刘彩霞','Zhou Erqiang':'周二强','Zhao Meiqin':'赵美琴','Zhou Xiaojun':'周小军','Luo Chunmei':'罗春梅','Ma Guixiang':'马桂香','Ma Qiang':'马强','Gu Zhenshan':'顾振山（寻孙祖父）','Steward Gu / Gu the steward':'顾管家'},
D:{"Gu Pan'er / Pan'er":'顾盼儿（第7集恢复原名顾唯一）','Gu Weiyi / Weiyi':'顾唯一（与顾盼儿为同一人）','Fu Yuzhi / Yuzhi':'傅聿之','Jiang Ji':'江季','Su Yueyao':'苏月瑶（旧名刘春花）','Liu Chunhua':'刘春花（苏月瑶旧名）','Lin, special assistant':'林特助','Shanghai':'沪市（沿用原稿称谓）'},
}


def build():
    manifest=r.verify_inputs()
    output=r.VERSION/'codex_reviewed_chapters_v3'
    rows=[];all_patches=[];outlines={}
    # Validate every raw output against the actual exact-prompt API response.
    calls=[]
    for p in (r.API_ROOT/'calls/upstream_diffuse_heavy').glob('**/request.json'):
        req=r.read(p);meta=r.read(sorted(p.parent.glob('meta_*.json'))[-1])
        result=r.read(p.parent/'result.json')
        calls.append((req,meta,result))
    if len(calls)!=40:raise ValueError('Expected forty original extraction requests')
    for title,notes in REVIEW.items():
        outlines[title]=[]
        for n,(facts,uncertainty,_) in enumerate(notes,1):
            source=r.DATA/title/'human'/f'ep{n:02}.txt'
            raw=r.DATA/title/'.cache/heavy'/f'ch{n:02}.md'
            text=raw.read_text(encoding='utf-8').strip()
            prompt=r.prompts.render('diffuse_heavy',episode_number=n,screenplay=source.read_text(encoding='utf-8'))
            matches=[x for x in calls if x[0]['messages'][-1]['content']==prompt]
            if len(matches)!=1:raise ValueError('Missing or duplicate exact upstream request')
            req,meta,result=matches[0];r.validate_api_response(prompt,req,meta)
            if result['text'].strip()!=text:raise ValueError('Raw model output was modified')
            if not r.s1_diffuse.HEADING.match(text) or int(r.s1_diffuse.HEADING.match(text).group(1))!=n:
                raise ValueError('Raw chapter number mismatch')
            edits=[]
            for old,new,reason in PATCHES.get((title,n),[]):
                count=text.count(old)
                if not count:raise ValueError(f'Missing literal correction anchor: {title}/{n}: {old[:65]}')
                text=text.replace(old,new)
                edits.append({'old':old,'new':new,'occurrences':count,'reason':reason})
            # Remove spacing left by a deleted nonfactual sentence, not prose editing.
            text=re.sub(r' {2,}',' ',text).strip()+'\n'
            accepted=output/title/f'ch{n:02}.md'
            if accepted.exists() and accepted.read_text(encoding='utf-8')!=text:
                raise ValueError('Reviewed chapter changed; use a new reviewed version')
            if not accepted.exists():r.write(accepted,text)
            outlines[title].append({'episode':n,'outline':text.strip()})
            record={'work':title,'episode':n,'status':'passed',
                    'source_sha256':r.sha(source.read_bytes()),'raw_outline_sha256':r.sha(raw.read_bytes()),
                    'outline_sha256':r.sha(accepted.read_bytes()),
                    'reviewed_outline_path':accepted.relative_to(r.EXP).as_posix(),
                    'checked_source_facts':facts.split('；'),
                    'source_uncertainties':[uncertainty] if uncertainty else [],
                    'factual_copyedits':edits,'new_creative_content_added':False}
            rows.append(record)
            if edits:all_patches.append({'work':title,'episode':n,'edits':edits})
    if len(rows)!=40:raise ValueError('Incomplete factual review')
    qa={'reviewer':'Codex','extraction_model':r.MODEL,'method':'未修改的原仓库heavy提取；Codex仅事实核对与最小勘误，未改剧情或技巧。',
        'raw_model_outputs_preserved':True,'all_episodes_reviewed':True,
        'episodes':rows,'episodes_with_copyedits':len(all_patches),
        'copyedit_spans':sum(len(p['edits']) for p in all_patches)}
    r.save(r.EXP/'阶段3_原代码事实核对.json',qa)
    r.save(r.EXP/'阶段3_事实勘误记录.json',{'editor':'Codex','originals_unchanged':True,'patches':all_patches})
    r.save(r.VERSION/'reviewed_outlines.json',outlines)
    r.save(r.VERSION/'name_index.json',NAMES)
    print(json.dumps({'reviewed_episodes':len(rows),'episodes_with_copyedits':len(all_patches),
                      'copyedit_spans':qa['copyedit_spans']},ensure_ascii=False))


def freeze():
    r.verify_inputs()
    qa=r.read(r.EXP/'阶段3_原代码事实核对.json')
    if qa.get('reviewer')!='Codex' or len(qa['episodes'])!=40 or any(x['status']!='passed' for x in qa['episodes']):
        raise ValueError('Current factual QA has not passed')
    for row in qa['episodes']:
        accepted=r.EXP/row['reviewed_outline_path']
        if r.sha(accepted.read_bytes())!=row['outline_sha256']:raise ValueError('Reviewed outline changed')
        source=r.DATA/row['work']/'human'/f'ep{row["episode"]:02}.txt'
        if r.sha(source.read_bytes())!=row['source_sha256']:raise ValueError('Reviewed source changed')
        raw=r.DATA/row['work']/'.cache/heavy'/f'ch{row["episode"]:02}.md'
        if r.sha(raw.read_bytes())!=row['raw_outline_sha256']:raise ValueError('Original model chapter changed')
    outlines=r.read(r.VERSION/'reviewed_outlines.json')
    folder=r.EXP/'共同大纲';folder.mkdir(parents=True,exist_ok=True)
    for title,chapters in outlines.items():
        if [c['episode'] for c in chapters]!=list(range(1,11)):raise ValueError('Missing episode')
        text='\n\n'.join(c['outline'] for c in chapters)+'\n'
        path=folder/(title+'_1-10集大纲.md')
        if path.exists() and path.read_text(encoding='utf-8')!=text:raise ValueError('Frozen common input already differs')
        if not path.exists():r.write(path,text)
    r.save(folder/'outlines.json',outlines)
    r.save(folder/'人物姓名对照.json',NAMES)
    frozen={'version':'upstream_heavy_v1_codex_fact_checked','source_episodes':40,'outline_episodes':40,
            'requested_model':r.MODEL,'thinking':{'type':'disabled'},'upstream_prompt_modified':False,
            'upstream_diffuser_sha256':r.sha((r.UPSTREAM/'skilltrain/workflows/s1_diffuse.py').read_bytes()),
            'upstream_template_sha256':r.sha((r.UPSTREAM/'prompts/diffuse_heavy.md').read_bytes()),
            'post_extraction_factual_copyediting_by':'Codex','factual_copyedit_episodes':qa['episodes_with_copyedits'],
            'factual_copyedit_spans':qa['copyedit_spans'],'original_model_chapters_preserved':True,
            'script_output_language':'zh-CN','common_outline_language':'English per original heavy prompt',
            'name_index_is_shared_by_all_conditions':True,'source_uncertainties_not_silently_resolved':True,
            'codex_review_sha256':r.sha((r.EXP/'阶段3_原代码事实核对.json').read_bytes()),
            'shared_by':['empty','nixi_baseline','combined'],'writer_generation_started':False,
            'files':{p.relative_to(r.EXP).as_posix():r.sha(p.read_bytes()) for p in folder.iterdir() if p.is_file()}}
    r.save(r.EXP/'共同大纲冻结记录.json',frozen)
    status=r.read(r.EXP/'status.json')
    for k in ['error','error_type','requires_user_decision_on_revised_extraction_method']:status.pop(k,None)
    status.update(stage=3,phase='stage_3_complete_awaiting_user_confirmation',
                  active_outline_version=frozen['version'],draft_outlines=40,frozen_outlines=40,
                  reviewed_source_episodes=40,reviewed_outlines=40,writer_generation_started=False,
                  latest_factual_review='阶段3_原代码事实核对.json',outline_extraction_method='unmodified upstream heavy',
                  models={'extraction':r.MODEL,'thinking':'disabled','factual_qa':'Codex','final_blind_judge':'Codex'})
    latest_usage=r.usage()
    prior=r.read(r.EXP/'阶段3API用量.json')
    status.update(completed_at=r.datetime.now(r.timezone(r.timedelta(hours=8))).isoformat(),
                  model_calls_current_outline_version=latest_usage['successful_responses'],
                  model_calls=latest_usage['successful_responses']+prior['total_successful_responses_including_initial_probe'])
    r.save(r.EXP/'status.json',status)
    zpath=r.EXP/'四部测试剧本_共同大纲_原代码提取核对版.zip'
    with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.iterdir()):
            if p.is_file():z.write(p,p.name)
        for name in ['共同大纲冻结记录.json','阶段3_事实勘误记录.json']:
            z.write(r.EXP/name,name)
    print('40 common chapters frozen; no script generation or judging started')


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('action',choices=['build','freeze']);args=p.parse_args()
    if args.action=='build':build()
    else:freeze()
