"""Offline regression checks for routing, actual writer exposure and frozen pools."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import train_deepseek as engine
from skill_routing import card_id, make_catalog, resolve_selection


def rule(description,body='先确认人物的实际目标，再选择表达。'):
    return '---\ndescription: '+description+'\n---\n\n## Rules\n'+body+'\n'


class ExactRoutingChecks(unittest.TestCase):
    def setUp(self):
        engine.ABORT.clear()
        self.available={'00_general_rules/facts.md':rule('事实基础。'),
                        '01_craft_elements/subtext.md':rule('人物隐藏意图。'),
                        '02_genre_specifics/family.md':rule('家庭照料。')}
        self.catalog=make_catalog(self.available,engine.memory.parse_entry)

    def test_one_unknown_among_valid_ids_rejects_whole_selection(self):
        with self.assertRaisesRegex(ValueError,'Unresolved card IDs'):
            resolve_selection({'selected_ids':[card_id('01_craft_elements/subtext.md'),
                                               '00_general_rules/subtext.md']},self.available,self.catalog)

    def test_unknown_only_still_fails_when_mandatory_general_cards_exist(self):
        with self.assertRaisesRegex(ValueError,'Unresolved card IDs'):
            resolve_selection({'selected_ids':['SC-unknown']},self.available,self.catalog)

    def test_specialist_can_be_omitted_without_loading_unrelated_genre(self):
        loaded,trace=resolve_selection({'selected_ids':[]},self.available,self.catalog)
        self.assertEqual(set(loaded),{'00_general_rules/facts.md'})
        self.assertTrue(trace['all_requested_ids_resolved'])

    def test_id_is_independent_of_file_order_and_content_but_snapshot_is_not(self):
        altered=dict(reversed(list(self.available.items())))
        altered['01_craft_elements/subtext.md']=rule('人物隐藏意图。','让对方误解先改变一次选择。')
        catalog=make_catalog(altered,engine.memory.parse_entry)
        self.assertEqual({x['path']:x['id'] for x in catalog},{x['path']:x['id'] for x in self.catalog})
        with self.assertRaisesRegex(ValueError,'content hash'):
            resolve_selection({'selected_ids':[]},altered,self.catalog)

    def test_same_filename_in_different_folders_has_distinct_ids(self):
        self.assertNotEqual(card_id('00_general_rules/voice.md'),card_id('01_craft_elements/voice.md'))

    def test_old_path_schema_is_not_accepted_as_a_success(self):
        with self.assertRaisesRegex(ValueError,'selected_ids'):
            resolve_selection({'selected':['01_craft_elements/subtext.md']},self.available,self.catalog)

    def test_unresolved_catalog_must_not_write_success_trace(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);out=root/'round_01/甲/route.json'
            engine.write(root/'data/甲/outline/ep001.txt','甲被质问后隐藏来意。')
            with patch.object(engine,'DATA',root/'data'),patch.object(engine,'api',return_value='{"selected_ids":["SC-unknown"]}') as api:
                with self.assertRaisesRegex(ValueError,'after three validated attempts'):
                    engine.route('甲',1,1,self.available,out)
            self.assertEqual(api.call_count,3)
            self.assertFalse(out.exists())
            self.assertEqual(len(engine.read_json(out.with_name('route_validation_attempts.json'))),3)

    def test_empty_pool_uses_no_model(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(engine,'api') as api:
            out=Path(temp)/'route.json'
            self.assertEqual(engine.route('甲',1,1,{},out),{})
            api.assert_not_called()
            self.assertEqual(engine.read_json(out)['loaded'],[])

    def test_all_six_core_cards_reach_writer_after_bad_path_is_rejected(self):
        names=['action_and_props','character_voice','colloquial_dialogue',
               'conflict_escalation','information_release','subtext']
        available={f'01_craft_elements/{n}.md':rule('适用于本场关系对抗。',f'可识别的真实规则正文：{n}。') for n in names}
        available['00_general_rules/facts.md']=rule('基础共读。')
        writer_inputs=[];route_attempts=[]
        def fake_api(stage,label,system,user,**kwargs):
            if stage=='route_ids_v3':
                catalog=json.loads(user)['catalog'];route_attempts.append(1)
                ids=[x['id'] for x in catalog if not x['mandatory']]
                if len(route_attempts)==1:ids[0]='00_general_rules/action_and_props.md'
                return json.dumps({'selected_ids':ids})
            self.assertEqual(stage,'reconstruct')
            writer_inputs.append(json.loads(kwargs['history'][1]['content']))
            engine.API_LOCAL.last={'request_sha256':'offline','call_dir':'offline'}
            return json.dumps({'episodes':[{'episode':1,'script':'第1集\n'+'▲人物把决定落实到新的行动上。\n'*12}]},ensure_ascii=False)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);out=root/'round_01'
            with patch.object(engine,'DATA',root/'data'),patch.object(engine,'RUN',root),patch.object(engine,'api',side_effect=fake_api):
                engine.write(engine.ep_path('甲','outline',1),'当事人在争执中隐瞒自己的真实目的。')
                loaded=engine.route('甲',1,1,available,out/'甲/route.json')
                engine.forward_work({'title':'甲'},1,1,loaded,out,{'甲':[{'episode':1,'outline':'双方发生争执。'}]})
            actual={x['path']:x['content'] for x in writer_inputs[0]['loaded_skills']}
            self.assertEqual(actual,available)
            self.assertEqual(len(route_attempts),2)
            trace=engine.read_json(out/'甲/reads/ep001.json')
            self.assertEqual({x['path'] for x in trace['loaded_skills']},set(available))
            self.assertFalse(trace['original_in_writer_input'])
            self.assertFalse(trace['loss_in_writer_input'])


class FrozenLibraryChecks(unittest.TestCase):
    def test_both_real_pools_resolve_all_valid_ids_without_missing_bodies(self):
        exp=engine.ROOT/'evaluations/flash_three_libraries_20261130'
        frozen=json.loads((exp/'libraries_frozen_stage2.json').read_text(encoding='utf-8'))
        for label,pool in frozen['libraries'].items():
            available=engine.cards(exp/pool['path'])
            self.assertEqual(len(available),pool['cards'])
            self.assertEqual({p:hashlib.sha256(t.encode('utf-8')).hexdigest() for p,t in available.items()},pool['files'])
            catalog=make_catalog(available,engine.memory.parse_entry)
            loaded,trace=resolve_selection({'selected_ids':[x['id'] for x in catalog]},available,catalog)
            self.assertEqual(loaded,available,label)
            self.assertEqual(len(trace['loaded']),pool['cards'])

    def test_all_65_sources_have_traceable_targets(self):
        exp=engine.ROOT/'evaluations/flash_three_libraries_20261130'
        provenance=json.loads((exp/'libraries/combined_candidate_v1/来源映射.json').read_text(encoding='utf-8'))
        self.assertEqual(len(provenance['source_to_targets']),65)
        targets={c['target_path'] for c in provenance['cards']}
        for source,rows in provenance['source_to_targets'].items():
            self.assertTrue(rows,source)
            self.assertTrue(set(rows)<=targets,source)


if __name__=='__main__':unittest.main()
