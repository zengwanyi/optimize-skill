"""Verify selected prompts reach real workflow boundaries without model calls."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from skilltrain import dataset, memory, prompts, rural_prompts
from skilltrain.workflows import s1_diffuse, s2_forward

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('configured_training', ROOT/'training_deepseek/train_deepseek.py')
training = importlib.util.module_from_spec(spec)
spec.loader.exec_module(training)


def script(n=1):
    return (f'第{n}集\n\n{n}-1 客厅-内-日\n出场人物：甲、乙\n'
            '▲ 甲将收据放到桌上，乙核对收据后归还钥匙。\n'
            '甲：东西已经交清，我明天就走。\n乙：路上小心。\n'
            '▲ 甲收起收据走向门口，乙留在桌旁。\n')


class PromptConfigurationTests(unittest.TestCase):
    def test_all_current_entry_points_read_the_canonical_folder(self):
        self.assertEqual(prompts.DEFAULT_PROMPT_DIR, ROOT/'prompts/short_drama')
        self.assertEqual(training.prompt_dir(), prompts.DEFAULT_PROMPT_DIR/'api')
        for role in ('diffuse_heavy', 'diffuse_light', 'forward', 'loss', 'reduce',
                     'backward', 'memory_policy', 'screenplay', 'writer_context_ZH', 'update_ZH'):
            self.assertTrue((prompts.DEFAULT_PROMPT_DIR/f'{role}.md').is_file())
        for name in rural_prompts.NAMES:
            self.assertEqual((prompts.DEFAULT_PROMPT_DIR/'api'/f'{name}.txt').read_bytes(),
                             (ROOT/'training_deepseek/prompts'/f'{name}.txt').read_bytes())

    def test_standalone_deepseek_export_retains_local_prompt_loading(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)/'export'
            (folder/'prompts').mkdir(parents=True)
            (folder/'prompts/reconstruct.txt').write_text('独立部署规范', encoding='utf-8')
            with patch.object(training, 'ROOT', folder):
                self.assertEqual(training.prompt('reconstruct'), '独立部署规范')

    def test_explicit_snapshot_retains_its_own_spec_and_context(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)/'frozen'
            prompts.snapshot(folder)
            (folder/'screenplay.md').write_text('FROZEN_SCREENPLAY', encoding='utf-8')
            (folder/'writer_context_ZH.md').write_text('FROZEN_CONTEXT', encoding='utf-8')
            result = rural_prompts.render('reconstruct', prompt_dir=folder, first=1, last=1)
            self.assertIn('FROZEN_SCREENPLAY', result)
            self.assertIn('FROZEN_CONTEXT', result)
            self.assertNotIn('中文短剧剧本生成规范', result)

    def test_historical_exported_forward_template_keeps_working(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder/'forward_template.md').write_text('旧版 {{chapters}}', encoding='utf-8')
            self.assertEqual(prompts.render('forward', prompt_dir=folder, chapters='剧情'), '旧版 剧情')

    def test_outline_template_is_fixed_across_entry_points(self):
        chosen = (prompts.DEFAULT_PROMPT_DIR/'diffuse_heavy.md').read_bytes()
        manifest = json.loads((prompts.DEFAULT_PROMPT_DIR/'prompt_set.json').read_text(encoding='utf-8'))
        self.assertEqual(hashlib.sha256(chosen).hexdigest(), manifest['outline_sha256'])
        for name in ('prompts/short_drama/api/outline.txt',
                     'training_deepseek/prompts/outline.txt'):
            self.assertEqual((ROOT/name).read_bytes(), chosen)
        with patch.object(prompts, 'PROMPT_DIR', prompts.DEFAULT_PROMPT_DIR/'api'):
            rendered = rural_prompts.render('outline', episode=6, screenplay='SOURCE_ONLY_ONCE')
        self.assertNotIn('{{', rendered)
        self.assertEqual(rendered.count('SOURCE_ONLY_ONCE'), 1)
        self.assertIn('# Chapter 6:', rendered)

    def test_supplied_screenplay_is_copied_unchanged_and_included(self):
        content = (prompts.DEFAULT_PROMPT_DIR/'screenplay.md').read_bytes()
        manifest = json.loads((prompts.DEFAULT_PROMPT_DIR/'prompt_set.json').read_text(encoding='utf-8'))
        self.assertEqual(hashlib.sha256(content).hexdigest(), manifest['screenplay_sha256'])
        for name in ('prompts/short_drama/api/reconstruct.txt', 'training_deepseek/prompts/reconstruct.txt'):
            self.assertEqual((ROOT/name).read_bytes(), content)
        text = prompts.render('forward', episode_range='1-1', episode_count=1, pool_dir='/pool',
                              memory_headers='空库', output_paths='/out/ep01.txt',
                              story_path='/input/story.md', chapters='原始大纲')
        self.assertIn((prompts.DEFAULT_PROMPT_DIR/'screenplay.md').read_text(encoding='utf-8'), text)
        self.assertNotIn('Write everything in English', text)
        self.assertNotIn('EP <n>', text)
        self.assertIn('closed-book', text)

    def test_translated_stages_have_no_english_output_requirement(self):
        for role in ('loss', 'reduce', 'backward', 'memory_policy'):
            text = (prompts.DEFAULT_PROMPT_DIR/f'{role}.md').read_text(encoding='utf-8')
            for phrase in ('输出英文', '使用浅白的英语', 'written in English'):
                self.assertNotIn(phrase, text)
        for name in rural_prompts.NAMES:
            self.assertEqual((prompts.DEFAULT_PROMPT_DIR/'api'/f'{name}.txt').read_bytes(),
                             (ROOT/'training_deepseek/prompts'/f'{name}.txt').read_bytes())

    def test_old_snapshot_does_not_gain_new_writer_context(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder/'reconstruct.txt').write_text('历史写作规范', encoding='utf-8')
            with patch.object(prompts, 'PROMPT_DIR', folder):
                rendered = rural_prompts.render('reconstruct', first=1, last=1)
        self.assertTrue(rendered.startswith('历史写作规范'))
        self.assertNotIn('closed-book', rendered)


class WriterContractTests(unittest.TestCase):
    def test_both_readers_accept_number_text_and_legacy_responses(self):
        for value in ({'episodes':[{'number':1, 'text':script()}]},
                      {'episodes':[{'episode':1, 'script':script()}]}):
            self.assertEqual(rural_prompts.screenplay_episodes(value, 1, 1)[0]['script'], script())
            self.assertEqual(training.validate_scripts(value, [1])[0]['script'], script())

    def test_missing_duplicate_boolean_and_mixed_episode_fields_fail(self):
        bad = [
            {'episodes':[]},
            {'episodes':[{'number':1, 'text':script()}, {'number':1, 'text':script()}]},
            {'episodes':[{'number':True, 'text':script()}]},
            {'episodes':[{'number':1, 'text':script(), 'episode':1, 'script':script()}]},
            {'episodes':[{'number':2, 'text':script(2)}]},
        ]
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises((ValueError, KeyError)):
                    rural_prompts.screenplay_episodes(value, 1, 1)
                with self.assertRaises((ValueError, KeyError)):
                    training.validate_scripts(value, [1])

    def test_default_forward_saves_canonical_response_and_keeps_reference_out(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            work = dataset.Work(base/'work')
            work.human_dir.mkdir(parents=True)
            (work.human_dir/'ep01.txt').write_text('SECRET_HUMAN_REFERENCE', encoding='utf-8')
            work.story_path.write_text('# Chapter 1: 交接\n甲乙交接物品。', encoding='utf-8')
            pool = base/'pool'
            for name in memory.FOLDER_NAMES:
                (pool/name).mkdir(parents=True)
            response = json.dumps({'episodes':[{'number':1, 'text':script()}]}, ensure_ascii=False)
            with patch.object(rural_prompts, 'agent_text', return_value=response) as model:
                self.assertTrue(s2_forward.run(work=work, out_dir=base/'out', pool=pool,
                                               first=1, last=1, model='offline'))
            self.assertEqual(model.call_count, 1)
            prompt = model.call_args.args[0]
            self.assertIn('中文短剧剧本生成规范', prompt)
            self.assertIn('出场人物', prompt)
            self.assertNotIn('SECRET_HUMAN_REFERENCE', prompt)
            self.assertNotIn(str(work.human_dir), prompt)
            self.assertFalse(model.call_args.kwargs['allow_tools'])
            self.assertEqual((base/'out/scripts/ep01.txt').read_text(encoding='utf-8'), script())
            self.assertTrue((base/'out/forward_reads.txt').is_file())

    def test_training_outline_renders_heavy_and_stores_body_without_duplicate_heading(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            body = '甲乙交接物品后各自离开，凭据由甲保存，事情暂时告一段落。'
            with patch.object(training, 'DATA', base/'data'), patch.object(training, 'RUN', base/'run'), \
                 patch.object(training, 'api', return_value='# Chapter 6: 交接\n\n'+body) as model:
                training.write(training.ep_path('作品', 'human', 6), '第六集\nSOURCE_ONLY_ONCE')
                self.assertEqual(training.outline('作品', 6), body)
                sent = model.call_args.args[3]
                self.assertIn('补充事实约束', sent)
                self.assertNotIn('{{', sent)
                self.assertEqual(sent.count('SOURCE_ONLY_ONCE'), 1)
                self.assertEqual(training.ep_path('作品', 'outline', 6).read_text(encoding='utf-8'), body+'\n')

    def test_default_diffuse_uses_fixed_template_and_validates_chapter(self):
        with tempfile.TemporaryDirectory() as directory:
            work = dataset.Work(Path(directory)/'work')
            work.human_dir.mkdir(parents=True)
            source = work.human_dir/'ep01.txt'
            source.write_text('第一集\n甲乙交接物品。', encoding='utf-8')
            with patch.object(s1_diffuse, 'run_text', return_value='# Chapter 1: 交接\n\n甲乙交接物品。') as model:
                s1_diffuse.diffuse_episode(work, 1, source, noise='heavy', model='offline', timeout=10)
            self.assertIn('补充事实约束', model.call_args.args[0])


if __name__ == '__main__':
    unittest.main()
