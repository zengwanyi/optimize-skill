import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run_flash_three_arm_test as w


def script(n,marker='银杏'):
    return f'第{n}集\n\n{n}-1 家中-内-日\n▲'+marker+'窗外下着雨，母亲拿起桌上的账本走到门口。'*5+'\n甲：这件事情我们一起商量，今天先把账上的数字核对清楚。'*4+'\n乙：我把材料带来了，现在就可以看。\n'


class ThreeArmWriterTests(unittest.TestCase):
    def setUp(self):w.engine.ABORT.clear()

    def test_private_randomization_has_three_fixed_labels_per_work_and_salted_commitment(self):
        titles=['甲','乙','丙','丁'];first=w.new_allocation(titles);second=w.new_allocation(titles)
        w.validate_allocation(first,titles)
        self.assertNotEqual(w.commitment(first),w.commitment(second))
        bad=copy.deepcopy(first);bad['jobs'][0]['label']=bad['jobs'][1]['label'];bad['jobs'][0]['condition']='not_an_arm'
        with self.assertRaises(ValueError):w.validate_allocation(bad,titles)
        self.assertEqual(set(w.PHASE_ARMS['stage4']),{'empty','nixi_baseline'})
        self.assertEqual(w.PHASE_ARMS['stage5'],('combined',))

    def test_only_cards_differ_in_empty_and_library_initial_contexts(self):
        outlines={'甲':[{'episode':1,'outline':'共同事件'}]};names={'甲':{'Qin':'秦'}}
        empty=w.initial_context('甲',{},outlines,names)
        loaded={'00_general_rules/base.md':'规则正文'}
        skill=w.initial_context('甲',loaded,outlines,names)
        self.assertEqual({k:v for k,v in empty.items() if k!='loaded_skills'},
                         {k:v for k,v in skill.items() if k!='loaded_skills'})
        dirty=copy.deepcopy(skill);dirty['original']='forbidden'
        with self.assertRaises(ValueError):w.validate_initial(dirty,'甲',loaded,outlines,names)
        dirty=copy.deepcopy(skill);dirty['frozen_story_outlines'][0]['outline']='different input'
        with self.assertRaises(ValueError):w.validate_initial(dirty,'甲',loaded,outlines,names)

    def test_format_checks_reject_missing_episode_english_outline_and_group_metadata(self):
        w.validate_scripts({'episodes':[{'episode':1,'script':script(1)}]},[1])
        for bad in [
            {'episodes':[{'episode':1,'script':script(1)}]},
            {'episodes':[{'episode':1,'script':'第1集\nThis is an English summary.'}]},
            {'episodes':[{'episode':1,'script':script(1)+'\n使用nixi技能库。'}]},
            {'episodes':[{'episode':1,'script':23}]},
        ]:
            with self.assertRaises(ValueError):w.validate_scripts(bad,[1,2] if bad['episodes'][0]['script']==script(1) else [1])

    def test_transport_requires_flash_no_thinking_and_equal_writer_parameters(self):
        request={'model':w.MODEL,'thinking':{'type':'disabled'},'temperature':.7,'max_tokens':12000}
        meta={'model':'deepseek-v4.1-flash-1017','reasoning_content_empty':True}
        w.validate_transport('reconstruct',request,meta)
        for field,value in [('model','deepseek-v4-pro'),('thinking',{'type':'enabled'}),('temperature',.2),('max_tokens',16000)]:
            bad=copy.deepcopy(request);bad[field]=value
            with self.assertRaises(ValueError):w.validate_transport('reconstruct',bad,meta)
        bad=copy.deepcopy(meta);bad['model']='deepseek-v4-1-flash-260910'
        with self.assertRaises(ValueError):w.validate_transport('reconstruct',request,bad)

    def test_offline_audit_cannot_trigger_missing_routing_calls(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(w,'HOME',Path(tmp)),patch.object(w.engine,'route') as route:
            with self.assertRaisesRegex(ValueError,'audit cannot call a model'):
                w.load_for_job({'work':'甲','id':'opaque','condition':'empty'},{},allow_model=False)
            route.assert_not_called()

    def test_existing_exact_id_route_injects_and_reloads_actual_general_card_bodies(self):
        available={'00_general_rules/base.md':'---\ndescription: 通用规则。\n---\n基础正文。\n',
                   '01_craft_elements/cadence.md':'---\ndescription: 对话推进。\n---\n专项正文。\n'}
        catalog=w.make_catalog(available,w.engine.memory.parse_entry)
        craft=next(x['id'] for x in catalog if not x['mandatory'])
        loaded,trace=w.resolve_selection({'selected_ids':[craft],'reason':'适用'},available,catalog)
        with tempfile.TemporaryDirectory() as tmp,patch.object(w,'HOME',Path(tmp)),patch.object(w.engine,'cards',return_value=available):
            w.save(Path(tmp)/'jobs/opaque/routes/selection.json',trace)
            actual=w.load_for_job({'work':'甲','id':'opaque','condition':'nixi_baseline'},
                                 {'libraries':{'nixi_baseline':{'path':'unused'}}},allow_model=False)
            self.assertEqual(actual,loaded)
            self.assertEqual(actual['00_general_rules/base.md'],available['00_general_rules/base.md'])
            trace['requested_ids'].append('SC-unknown');w.save(Path(tmp)/'jobs/opaque/routes/selection.json',trace)
            with self.assertRaisesRegex(ValueError,'Unresolved'):
                w.load_for_job({'work':'甲','id':'opaque','condition':'nixi_baseline'},
                               {'libraries':{'nixi_baseline':{'path':'unused'}}},allow_model=False)

    def test_ten_episode_continuity_is_isolated_per_job_and_resume_uses_no_requests(self):
        outlines={'甲':[{'episode':n,'outline':f'本集事件{n}'} for n in range(1,11)]};names={'甲':{'A':'甲'}}
        calls=[]
        def model(stage,label,system,user,**kwargs):
            calls.append({'label':label,'history':copy.deepcopy(kwargs['history']),'user':json.loads(user)})
            w.engine.API_LOCAL.last={'call_dir':f'calls/mock/{len(calls)}','request_sha256':str(len(calls))}
            expected=json.loads(user)['episodes'];marker='银杏' if label.startswith('one/') else '梧桐'
            return json.dumps({'episodes':[{'episode':n,'script':script(n,marker)} for n in expected]},ensure_ascii=False)
        with tempfile.TemporaryDirectory() as tmp,patch.object(w,'HOME',Path(tmp)),patch.object(w,'RUN',Path(tmp)/'run'),patch.object(w,'load_for_job',return_value={}),patch.object(w.engine,'prompt',return_value='COMMON_PROMPT'),patch.object(w.engine,'api',side_effect=model):
            one={'work':'甲','id':'one','condition':'empty'};two={'work':'甲','id':'two','condition':'empty'}
            w.forward_job(one,outlines,names,{})
            self.assertEqual([x['user']['episodes'] for x in calls],[[1,2,3],[4,5,6],[7,8,9],[10]])
            self.assertEqual(len(calls[0]['history']),2)
            self.assertEqual(len(calls[3]['history']),8)
            trace=w.read(Path(tmp)/'jobs/one/reads/ep010.json')
            self.assertEqual(trace['prior_reconstructed_episodes_in_context'],list(range(1,10)))
            w.forward_job(two,outlines,names,{})
            second_history=json.dumps(calls[7]['history'],ensure_ascii=False)
            self.assertNotIn('银杏',second_history)
            self.assertIn('梧桐',second_history)
            count=len(calls);w.forward_job(one,outlines,names,{})
            self.assertEqual(len(calls),count)
            (Path(tmp)/'jobs/one/scripts/ep001.txt').write_text('tampered',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'Completed script changed'):w.forward_job(one,outlines,names,{})

    def test_format_failure_has_same_two_retry_budget_and_preserves_checkpoint(self):
        outlines={'甲':[{'episode':n,'outline':'事件'} for n in range(1,11)]};names={'甲':{}}
        def model(*args,**kwargs):
            w.engine.API_LOCAL.last={'call_dir':'calls/mock','request_sha256':'mock'}
            return json.dumps({'episodes':[{'episode':1,'script':script(1)}]},ensure_ascii=False)
        with tempfile.TemporaryDirectory() as tmp,patch.object(w,'HOME',Path(tmp)),patch.object(w,'RUN',Path(tmp)/'run'),patch.object(w,'load_for_job',return_value={}),patch.object(w.engine,'prompt',return_value='COMMON'),patch.object(w.engine,'api',side_effect=model) as api:
            with self.assertRaisesRegex(ValueError,'three attempts'):
                w.forward_job({'work':'甲','id':'one','condition':'empty'},outlines,names,{})
            self.assertEqual(api.call_count,3)
            self.assertEqual(len(list((Path(tmp)/'jobs/one/validation').glob('*.json'))),3)
            self.assertFalse((Path(tmp)/'jobs/one/forward_complete.json').exists())
            with self.assertRaisesRegex(ValueError,'three attempts'):
                w.forward_job({'work':'甲','id':'one','condition':'empty'},outlines,names,{})
            self.assertEqual(api.call_count,3,'resuming cannot reset the failed-generation budget')


if __name__=='__main__':unittest.main()
