"""Offline checks for the fixed first-ten-episode comparison."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('rural_first10', ROOT / 'scripts/compare_rural_first10.py')
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


class FirstTenTests(unittest.TestCase):
    def test_new_comparison_uses_frozen_screenplay_json_without_tool_writer(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            compare.prompts.snapshot(run/'prompts')
            (run/'input').mkdir()
            (run/'input/one.md').write_text('\n'.join(f'# Chapter {n}: 交接\n甲乙交接物品。'
                                                     for n in range(1,11)), encoding='utf-8')
            for folder in compare.memory.FOLDER_NAMES:
                (run/'pools/empty'/folder).mkdir(parents=True)
            config = {'works':['one','two'], 'model':'mock', 'timeout':60,
                      'first_episode':1, 'last_episode':10, 'repeats':1,
                      'writer_format':'screenplay_json'}
            from skilltrain import rural_prompts
            result = json.dumps({'episodes':[{'number':n, 'text':f'第{n}集\n▲甲乙交接物品。'}
                                             for n in range(1,6)]}, ensure_ascii=False)
            with patch.object(compare, 'RUN', run):
                config['hashes'] = compare.input_hashes()
                with patch.object(compare, 'run_agent') as legacy, \
                     patch.object(rural_prompts, 'agent_text', return_value=result) as writer:
                    compare.generate(config, 'one', 'empty', 1, 5)
                    legacy.assert_not_called()
                    self.assertFalse(writer.call_args.kwargs['allow_tools'])
                output = run/'generated/one/empty/ep01-05'
                self.assertTrue((output/'completed.json').is_file())
                self.assertTrue((output/'scripts/ep01.txt').read_text(encoding='utf-8').startswith('第1集'))

    def test_episode_11_never_reaches_model(self):
        with patch.object(compare, 'run_agent') as worker:
            with self.assertRaises(ValueError):
                compare.generate({'works': ['one', 'two']}, 'one', 'empty', 11, 15)
            worker.assert_not_called()

    def test_exactly_40_scripts_20_blind_pairs_and_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            (run / 'prompts').mkdir()
            (run / 'input').mkdir()
            (run / 'prompts/forward.md').write_text('{{output_paths}}\n{{chapters}}')
            for name in ('one', 'two'):
                (run / 'input' / f'{name}.md').write_text('\n'.join(f'# Chapter {n}: 事件' for n in range(1, 11)))
            for arm in compare.ARMS:
                for folder in compare.memory.FOLDER_NAMES:
                    (run / 'pools' / arm / folder).mkdir(parents=True)
            config = {'works': ['one', 'two'], 'model': 'mock', 'timeout': 60,
                      'first_episode': 1, 'last_episode': 10, 'repeats': 1, 'blind_seed': 1}

            def fake_agent(**args):
                self.assertEqual(args['write_paths'], args['expect'])
                for p in args['expect']:
                    p.write_text(f'EP {int(p.stem[2:])}\n{p.parents[2].name}')
                (args['out_dir'] / 'forward_reads.txt').write_text('')
                return 0

            with patch.object(compare, 'RUN', run):
                config['hashes'] = compare.input_hashes()
                with patch.object(compare, 'run_agent', side_effect=fake_agent) as worker:
                    for _ in range(2):
                        for first, last in compare.BATCHES:
                            for name in config['works']:
                                for arm in compare.ARMS:
                                    compare.generate(config, name, arm, first, last)
                    self.assertEqual(worker.call_count, 8)
                scripts = list((run / 'generated').rglob('scripts/ep*.txt'))
                self.assertEqual(len(scripts), 40)
                self.assertTrue(all(1 <= int(p.stem[2:]) <= 10 for p in scripts))
                compare.export_blind(config)
                key = json.loads((run / 'blind-review-key.json').read_text())
                self.assertEqual(len(key), 20)
                self.assertEqual(sum(x['A'] == 'trained' for x in key.values()), 10)
                self.assertEqual(len(list((run / 'blind-review').rglob('*.txt'))), 40)
                for pair, labels in key.items():
                    for label, arm in labels.items():
                        self.assertIn(arm, (run / 'blind-review' / pair / f'{label}.txt').read_text())
                with self.assertRaises(ValueError):
                    compare.verify({**config, 'repeats': 3})
                (run / 'input/one.md').write_text('changed')
                with self.assertRaises(ValueError):
                    compare.verify(config)


if __name__ == '__main__':
    unittest.main()
