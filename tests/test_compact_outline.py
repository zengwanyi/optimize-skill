"""压缩提纲的输入边界、引用、状态迁移和真实HTTP参数检查。"""
import io,json,tempfile,unittest
from pathlib import Path
from copy import deepcopy
from dataclasses import replace
from unittest.mock import patch
from config.model_api import get_outline_api,get_model_api,use_model_api
from skilltrain import agent
from skilltrain.workflows import s1_outline as c

def sample():
 return {'集数':1,'标题':'交接','提纲':'顾安接收物品后将其锁好，对未经证实的指控提出质疑。对方没有拿出交接凭据，她决定保留物品，等有明确证据后再处理。',
 '事实表':{'截至集数':1,'事实':[{'编号':'F001','内容':'顾安保管钥匙','性质':'已确认事实','来源':['1:L2']}],
 '角色认知':[{'人物':'顾安','已知':{'F001':1},'仅听说':[],'尚未知':[]}],'观众已知':{'F001':1},'未解问题':[]},'历史变更':[]}

class TestCompactOutline(unittest.TestCase):
 def setUp(self):
  selection=patch.dict(c.model_config.PROMPTS, {"outline":"diffuse_fact"})
  selection.start();self.addCleanup(selection.stop)
 def test_retry_repairs_model_draft_and_keeps_facts_out_of_outline(self):
  out=Path(tempfile.mkdtemp(prefix='compact-outline-check-'))
  good=sample();long=deepcopy(good);long['提纲']='这是一段重复的剧情介绍。'*40
  replies=[json.dumps(long,ensure_ascii=False),json.dumps(good,ensure_ascii=False)]
  with patch.object(c.agent,'run_text',side_effect=replies) as call:
   c.run({1:'EP 1\n顾安保管钥匙。'},'样例',out)
  repair=call.call_args_list[1].args[0]
  self.assertIn(replies[0],repair)
  self.assertIn('硬性上限300字',repair)
  outline=(out/'样例_new.txt').read_text()
  self.assertNotIn('事实表',outline)
  self.assertTrue(outline.startswith('# Chapter 1:'))
  self.assertIn(good['提纲'],outline)
  self.assertEqual(json.loads((out/'样例_事实表.json').read_text()),good['事实表'])
  self.assertEqual(json.loads((out/'生成状态.json').read_text())['状态'],'完成')

 def test_renamed_prompt_is_used_without_a_review_call(self):
  out=Path(tempfile.mkdtemp(prefix='outline-no-review-'))
  raw=json.dumps(sample(),ensure_ascii=False)
  with patch.object(c.agent,'run_text',return_value=raw) as call:
   c.run({1:'EP 1\n顾安保管钥匙。'},'样例',out)
  call.assert_called_once()
  prompt=call.call_args.args[0]
  self.assertIn('目标5—8条',prompt)
  self.assertIn('不超过40字',prompt)
  self.assertFalse(list(out.rglob('核查*.txt')))
  config=json.loads((out/'生成配置.json').read_text())
  self.assertEqual(config['prompt'],'diffuse_fact')
  self.assertNotIn('review',config['parameters'])
  self.assertEqual(json.loads((out/'样例_事实表.json').read_text()),sample()['事实表'])
  self.assertFalse((out/'样例_事实表.txt').exists())

 def test_work_outline_exports_training_input_only_after_success(self):
  root=Path(tempfile.mkdtemp(prefix='outline-training-link-'));work=root/'作品';work.mkdir()
  (work/'ep01.txt').write_text('EP 1\n顾安保管钥匙。')
  (work/'story.md').write_text('旧提纲')
  out=root/'output';reply=json.dumps(sample(),ensure_ascii=False)
  with patch.object(c.agent,'run_text',side_effect=[reply]):
   c.main(['--work',str(work),'--out',str(out)])
  self.assertEqual((work/'story.md').read_text(),(out/'作品_new.txt').read_text())
  self.assertEqual(next(work.glob('.story.md.archive-*')).read_text(),'旧提纲')
  from skilltrain.dataset import chapters_from
  self.assertIn('顾安',chapters_from(work/'story.md',1,1))

 def test_failed_outline_does_not_publish_partial_training_story(self):
  root=Path(tempfile.mkdtemp(prefix='outline-training-failure-'));work=root/'作品';work.mkdir()
  (work/'ep01.txt').write_text('EP 1\n顾安保管钥匙。')
  with patch.object(c.agent,'run_text',side_effect=c.agent.AgentError('network')):
   with self.assertRaises(c.agent.AgentError):c.main(['--work',str(work),'--out',str(root/'out')])
  self.assertFalse((work/'story.md').exists())

 def test_future_or_missing_source_lines_are_rejected(self):
  sources={1:'EP 1\n顾安保管钥匙。',2:'EP 2\n归还钥匙。'}
  self.assertEqual(c.evidence('1:L2',sources,1),'顾安保管钥匙。')
  for ref in ['2:L2','1:L99','0:L1','1:L0']:
   with self.subTest(ref=ref),self.assertRaises(ValueError):c.evidence(ref,sources,1)

 def test_compact_state_and_knowledge_constraints(self):
  sources={1:'EP 1\n顾安保管钥匙。'};good=sample();c.validate(good,1,sources,c.empty(),set())
  bad=deepcopy(good);bad['事实表']['角色认知'][0]['尚未知']=['F001']
  with self.assertRaisesRegex(ValueError,'同时知道'):c.validate(bad,1,sources,c.empty(),set())
  bad=deepcopy(good);bad['事实表']['事实']*=21
  with self.assertRaisesRegex(ValueError,'最多20'):c.validate(bad,1,sources,c.empty(),set())
  with self.assertRaisesRegex(ValueError,'复用'):c.validate(good,1,sources,c.empty(),{'F001'})

 def test_old_fact_cannot_disappear_without_history_record(self):
  d=sample();old={'事实':[{'编号':'F002','内容':'旧状态'}],'未解问题':[]}
  with self.assertRaisesRegex(ValueError,'归档'):c.validate(d,1,{1:'EP 1\n顾安保管钥匙。'},old,set())

 def test_state_change_needs_new_id_and_history(self):
  old=sample()['事实表'];d=sample();d['集数']=2;d['事实表']['截至集数']=2
  d['事实表']['事实'][0]['内容']='周远保管钥匙'
  sources={1:'EP 1\n顾安保管钥匙。',2:'EP 2\n周远保管钥匙。'}
  with self.assertRaisesRegex(ValueError,'被改写'):c.validate(d,2,sources,old,set())
  d['事实表']['事实'][0].update(编号='F002',来源=['2:L2'])
  d['事实表']['角色认知']=[];d['事实表']['观众已知']={'F002':2}
  d['历史变更']=[{'编号':'F001','处理':'失效','原因':'钥匙已移交','来源':['2:L2']}]
  c.validate(d,2,sources,old,set())

 def test_flash_nothinking_reaches_http_and_context_restores(self):
  api=replace(get_outline_api(),api_key='test-key');prior=get_model_api('deepseek_flash').thinking
  stream=b'data: '+json.dumps({'choices':[{'index':0,'delta':{'content':'完成'},'finish_reason':'stop'}]}).encode()+b'\n\ndata: [DONE]\n\n'
  with use_model_api(api),patch('urllib.request.urlopen',return_value=io.BytesIO(stream)) as req:
   agent.run_text('配置验证',model='deepseek_flash',min_chars=1,retries=0)
  payload=json.loads(req.call_args.args[0].data)
  self.assertEqual(payload['model'],'deepseek-flash');self.assertEqual(payload['thinking'],{'type':'disabled'})
  self.assertEqual(get_model_api('deepseek_flash').thinking,prior)

if __name__=='__main__':unittest.main()
