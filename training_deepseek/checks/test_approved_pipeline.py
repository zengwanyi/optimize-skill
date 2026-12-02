"""Offline checks for corpus coverage, closed-book inputs, caching and evidence."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import train_deepseek as t


class PipelineChecks(unittest.TestCase):
    def setUp(self):
        t.ABORT.clear()

    def test_five_segments_cover_every_episode_once(self):
        for total in (64, 68, 84):
            chunks = t.ranges(total)
            self.assertEqual(len(chunks), 5)
            self.assertEqual([n for a, b in chunks for n in range(a, b + 1)], list(range(1, total + 1)))
            self.assertLessEqual(max(b-a for a, b in chunks) - min(b-a for a, b in chunks), 1)

    def test_chinese_and_arabic_episode_numbers(self):
        self.assertEqual([t.number(n) for n in ('01', '十一', '六十八', '八十四')], [1, 11, 68, 84])

    def test_factual_phone_label_is_allowed_but_spoken_quote_is_not(self):
        self.assertEqual(t.dialogue_quotes('手机显示“老大”来电，随后接听。'), [])
        self.assertEqual(t.dialogue_quotes('来到标有“A”字的项目建筑前。'), [])
        self.assertEqual(t.dialogue_quotes('给孩子定名，兄妹想了带“知”字的名字。'), [])
        self.assertEqual(t.dialogue_quotes('他气愤地说“快把钱还来”，随后离开。'), ['快把钱还来'])
        self.assertEqual(t.dialogue_quotes('来到“项目A”前。', '▲ 建筑门口挂着项目A标记。\n张三：就是这里。'), [])

    def test_comparison_rejects_fabricated_or_wrong_episode_quote(self):
        obj = {'episodes': [{'episode': 1, 'findings': [{'human_quote': '根本不存在',
                'model_quote': '先算清楚', 'analysis': '说明实际差别', 'boundary': '利益争执'}]}]}
        with self.assertRaisesRegex(ValueError, 'not found verbatim'):
            t.validate_comparison(obj, [1], {1: '他要求先还医药费。'}, {1: '先算清楚，再说别的。'})

    def test_comparison_accepts_literal_evidence(self):
        obj = {'episodes': [{'episode': 1, 'findings': [{'human_quote': '先还医药费',
                'model_quote': '先算清楚', 'analysis': '说明双方实际决策', 'boundary': '适用于利益争执'}]}]}
        self.assertEqual(len(t.validate_comparison(obj, [1], {1: '先还医药费。'}, {1: '先算清楚。'})), 1)

    def test_writer_rejects_missing_and_out_of_order_episodes(self):
        with self.assertRaises(ValueError):
            t.validate_scripts({'episodes': [{'episode': 2, 'script': '第2集\n' + '动作。'*50}]}, [1, 2])

    def test_evidence_candidates_are_literal_source_spans(self):
        source = '张三（皱眉）：先算清楚。\n▲他拿出账本。\n张三：再说别的。'
        choices = t.quote_choices('张三：先算清楚。', source)
        self.assertTrue(choices)
        self.assertTrue(all(t.compact(c['text']) in t.compact(source) for c in choices))

    def test_critic_selects_exact_evidence_without_host_rewriting_analysis(self):
        source = '张三（皱眉）：先算清楚。'
        report = {'episodes': [{'episode': 1, 'findings': [{'aspect': '利益诉求',
            'human_quote': '张三：先算清楚。', 'model_quote': '先还钱。',
            'analysis': '原分析', 'boundary': '原边界'}]}]}
        def fake_api(*args, **kwargs):
            job = json.loads(args[3])['jobs'][0]
            option = next(c['id'] for c in job['choices']['human_quote'] if c['text'] == source)
            return json.dumps({'repairs': [{'job_id': job['job_id'], 'selections': {'human_quote': option},
                'analysis': '由比较模型核对后的分析',
                'boundary': '利益争执', 'drop': False, 'reason': '原文明确表达先核算的诉求。'}]}, ensure_ascii=False)
        with tempfile.TemporaryDirectory() as temp, patch.object(t, 'api', side_effect=fake_api), patch.object(t, 'RUN', Path(temp)):
            result = t.repair_comparison_quotes(report, [1], {1: source}, {1: '李四：先还钱。'}, '甲', Path(temp)/'round_01')
        self.assertEqual(result['episodes'][0]['findings'][0]['human_quote'], source)
        self.assertEqual(result['episodes'][0]['findings'][0]['analysis'], '由比较模型核对后的分析')

    def test_sequential_writer_carries_only_own_current_round_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            history_seen = []
            frozen = {'测试作品': [{'episode': n, 'outline': '人物发生事件。'} for n in range(1, 6)]}
            def fake_api(stage, label, system, user, **kw):
                self.assertEqual(stage, 'reconstruct')
                history_seen.append(json.loads(json.dumps(kw['history'])))
                target = json.loads(user)['episodes']
                t.API_LOCAL.last = {'request_sha256': 'fake', 'call_dir': 'fake'}
                return json.dumps({'episodes': [{'episode': n, 'script': f'第{n}集\n' + '▲人物继续推动事件。\n'*20} for n in target]}, ensure_ascii=False)
            with patch.object(t, 'RUN', run), patch.object(t, 'api', side_effect=fake_api), patch.object(t, 'prompt', return_value='写作指令'):
                t.forward_work({'title': '测试作品'}, 1, 5, {}, run/'round_01', frozen)
            self.assertEqual(len(history_seen), 2)
            self.assertEqual([r['episode'] for r in json.loads(history_seen[1][-1]['content'])['episodes']], [1, 2, 3])
            initial = json.loads(history_seen[0][1]['content'])
            self.assertEqual(set(initial), {'work', 'round', 'episode_range', 'frozen_story_outlines', 'loaded_skills'})
            self.assertEqual(len(list((run/'round_01/测试作品/scripts').glob('*.txt'))), 5)

    def test_exact_cache_reused_and_changed_context_not_reused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            response = {'id': 'offline', 'model': t.MODEL, 'usage': {'prompt_tokens': 1, 'completion_tokens': 1},
                'choices': [{'message': {'content': 'OK'}, 'finish_reason': 'stop'}]}
            with patch.object(t, 'ROOT', root), patch.object(t, 'RUN', root/'run'), \
                 patch.dict(t.os.environ, {'DEEPSEEK_API_KEY': 'offline-test-only'}), \
                 patch.object(t, 'http_open', side_effect=lambda *a, **k: io.StringIO(json.dumps(response))) as network:
                self.assertEqual(t.api('smoke', 'test', 'system', 'question', max_tokens=16), 'OK')
                self.assertEqual(t.api('smoke', 'test', 'system', 'question', max_tokens=16), 'OK')
                self.assertEqual(network.call_count, 1)
                t.api('smoke', 'test', 'system', 'different question', max_tokens=16)
                self.assertEqual(network.call_count, 2)
                t.api('smoke', 'test', 'system', 'question', max_tokens=16,
                      history=[{'role': 'system', 'content': 'changed context'}])
                self.assertEqual(network.call_count, 3)

    def test_general_card_needs_evidence_from_two_works(self):
        change = {'upserts': [{'path': '01_craft_elements/pressure.md',
            'content': '---\ndescription: 适用于利益争执。\n---\n\n## Rules\n先明确诉求，再展示阻碍。\n',
            'evidence': [{'work': '甲', 'episodes': [1], 'finding': '双方争执有明确对象。'}]}]}
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, 'Insufficient cross-work'):
                t.validate_change(change, {}, {'甲': [1, 3]}, Path(temp)/'candidate')

    def test_safe_underscore_filename_accepted_and_nested_path_rejected(self):
        change = {'upserts': [{'path': '01_craft_elements/conflict_escalation.md',
            'content': '---\ndescription: 适用于利益争执。\n---\n\n## Rules\n先明确诉求，再展示阻碍。\n',
            'evidence': [{'work': '甲', 'episodes': [1], 'finding': '明确诉求。'},
                         {'work': '乙', 'episodes': [1], 'finding': '展示阻碍。'}]}]}
        with tempfile.TemporaryDirectory() as temp:
            result = t.validate_change(change, {}, {'甲': [1, 3], '乙': [1, 3]}, Path(temp)/'candidate')
            self.assertIn('01_craft_elements/conflict_escalation.md', result)
            change['upserts'][0]['path'] = '01_craft_elements/../bad.md'
            with self.assertRaisesRegex(ValueError, 'Invalid card path'):
                t.validate_change(change, {}, {'甲': [1, 3], '乙': [1, 3]}, Path(temp)/'bad')

    def test_frozen_input_rejects_changed_outline(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(t, 'DATA', root/'data'), patch.object(t, 'RUN', root/'run'):
                human = t.ep_path('甲', 'human', 1)
                outline = t.ep_path('甲', 'outline', 1)
                t.write(human, '原始资料\n')
                t.write(outline, '事件大纲\n')
                t.write_json(root/'data/甲/outline_meta/ep001.json', {
                    'outline_sha256': t.digest('事件大纲\n'), 'source_sha256': t.digest('原始资料\n')})
                manifest = {'works': [{'title': '甲', 'episode_count': 1}]}
                t.freeze_outlines(manifest)
                t.write(outline, '改变后的大纲\n')
                with self.assertRaisesRegex(ValueError, 'provenance mismatch'):
                    t.freeze_outlines(manifest)

    def test_router_rejects_partial_unknown_selection_and_retries_exact_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cards = {'00_general_rules/real.md': '---\ndescription: 基础规则。\n---\n\n## Rules\n检查目标。',
                     '01_craft_elements/subtext.md': '---\ndescription: 人物争执。\n---\n\n## Rules\n通过具体诉求表达。'}
            attempts=[]
            def fake_api(stage,label,system,user,**kwargs):
                self.assertEqual(stage,'route_ids_v3')
                payload=json.loads(user)
                known=next(c['id'] for c in payload['catalog'] if c['path']=='01_craft_elements/subtext.md')
                attempts.append(payload)
                return json.dumps({'selected_ids': ['00_general_rules/imaginary.md',known] if len(attempts)==1 else [known],
                                   'reason':'选择相关规则。'})
            with patch.object(t, 'DATA', root/'data'), patch.object(t, 'api', side_effect=fake_api):
                t.write(t.ep_path('甲', 'outline', 1), '人物争执。')
                result = t.route('甲', 1, 1, cards, root/'round_01/甲/route.json')
            self.assertEqual(set(result), set(cards))
            trace = t.read_json(root/'round_01/甲/route.json')
            self.assertEqual(len(attempts),2)
            self.assertIn('Unresolved card IDs',attempts[1]['previous_selection_error'])
            self.assertEqual(trace['unavailable_requested'], [])
            self.assertTrue(trace['all_requested_ids_resolved'])
            self.assertEqual(trace['successful_attempt'],1)
            self.assertEqual([x['path'] for x in trace['loaded']], list(result))


if __name__ == '__main__':
    unittest.main()
