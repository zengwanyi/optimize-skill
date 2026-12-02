"""集中配置的入口覆盖、请求参数、公开模板和提示词去重检查；不调用真实模型。"""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from config import model as settings
from config import model_api
from skilltrain import agent, prompts
from skilltrain.workflows import s5_train, s2_forward

ROOT = Path(__file__).resolve().parents[1]


class ModelConfigTests(unittest.TestCase):
    def work(self):
        root = Path(tempfile.mkdtemp(prefix="model-config-test-"))
        work = root / 'work'
        work.mkdir()
        (work / 'ep01.txt').write_text('EP 1\n原始剧本')
        (work / 'story.md').write_text('# Chapter 1: 开场\n故事提纲。')
        return root, work

    def test_training_reads_file_and_cli_override_reaches_all_stages(self):
        root, work = self.work()
        def check(run, works, args):
            self.assertEqual((args.steps, args.epochs, args.group_size), (3, 2, 0))
            api = model_api.get_model_api('deepseek_v4_pro')
            self.assertEqual((api.api_model, api.thinking, api.max_tokens), ('deepseek-v4-pro', 'disabled', 1234))
            self.assertEqual(run.config['parameters']['steps'], 3)
            self.assertEqual(run.config['parameters']['workers'], 1)
            self.assertNotIn('api_key', json.dumps(run.config))
        with patch.dict(settings.TRAIN, {'model':'deepseek_v4_pro', 'thinking':'disabled',
                         'max_tokens':1234, 'steps':2, 'epochs':2, 'group_size':0, 'workers':1}), \
                patch.object(s5_train, 'train', side_effect=check) as train:
            s5_train.main(['--work',str(work),'--steps','3','--runs-dir',str(root/'runs')])
            train.assert_called_once()
        self.assertNotEqual(model_api.get_model_api('deepseek_v4_pro').max_tokens, 1234)

    def test_rewrite_reads_independent_profile_and_saves_public_snapshot(self):
        root, work = self.work()
        def check(**kw):
            self.assertEqual(kw['model'], 'deepseek_v4_pro')
            self.assertEqual(kw['timeout'], 55)
            self.assertEqual(kw['retries'], 0)
            api = model_api.get_model_api(kw['model'])
            self.assertEqual((api.thinking, api.max_tokens), ('disabled', 4321))
            return True
        with patch.dict(settings.REWRITE, {'model':'deepseek_v4_pro','thinking':'disabled',
                         'max_tokens':4321,'timeout':55,'retries':0}), \
                patch.object(s2_forward,'run',side_effect=check):
            with self.assertRaises(SystemExit) as done:
                s2_forward.main(['--work',str(work),'--out',str(root/'output'),
                                 '--no-skill','--first','1','--last','1'])
            self.assertEqual(done.exception.code,0)
        snapshot=json.loads((root/'output/model_config.json').read_text())
        self.assertEqual(snapshot['api']['max_tokens'],4321)
        self.assertNotIn('api_key',json.dumps(snapshot))

    def test_invalid_values_are_rejected_before_training(self):
        for overrides in [{'epochs':0},{'workers':True},{'group_size':-1}, {'temperature':float('nan')}]:
            with self.subTest(overrides=overrides),self.assertRaises(ValueError):
                settings.get('train',overrides)
        root, work=self.work()
        with patch.object(s5_train,'train') as train,self.assertRaises(ValueError):
            s5_train.main(['--work',str(work),'--steps','0'])
        train.assert_not_called()

    def test_configured_http_parameters_are_not_just_saved_to_disk(self):
        reply=b'data: '+json.dumps({'choices':[{'index':0,'delta':{'content':'完成'},'finish_reason':'stop'}]}).encode()+b'\n\ndata: [DONE]\n\n'
        with patch.dict(settings.REWRITE, {'thinking':'disabled','max_tokens':987,'temperature':0.2}), \
                patch.object(model_api,'DEEPSEEK_API_KEY','fixture-only'), \
                patch('urllib.request.urlopen',return_value=io.BytesIO(reply)) as request:
            api=model_api.get_stage_api('rewrite')
            with model_api.use_model_api(api):
                agent.run_text('测试',model=api.api_model,min_chars=1,retries=0)
        payload=json.loads(request.call_args.args[0].data)
        self.assertEqual(payload['thinking'],{'type':'disabled'})
        self.assertEqual(payload['max_tokens'],987)
        self.assertEqual(payload['temperature'],0.2)

    def test_clean_checkout_template_loads_without_local_credentials(self):
        root=Path(tempfile.mkdtemp(prefix='model-config-template-'))
        package=root/'config';package.mkdir()
        for name in ['model.py','__init__.py']:
            (package/name).write_bytes((ROOT/'config'/name).read_bytes())
        (package/'model_api.py').write_bytes((ROOT/'config/model_api.example.py').read_bytes())
        script='from config.model_api import get_outline_api; a=get_outline_api(); assert not a.api_key; assert a.thinking=="disabled"; assert a.max_tokens==8192'
        subprocess.run([sys.executable,'-B','-c',script],cwd=root,env={**os.environ,'PYTHONPATH':str(root)},check=True,capture_output=True)

    def test_duplicate_templates_use_canonical_names(self):
        fields=dict(episode_count=1,episode_range='1-1',pool_dir='/p',memory_headers='',
                    output_paths='/out',story_path='/story',chapters='情节')
        self.assertFalse((prompts.PROMPT_DIR/'forward_zh.md').exists())
        self.assertFalse((prompts.PROMPT_DIR/'forward_zh_no_skill.md').exists())
        self.assertEqual(prompts.render('forward',**fields),prompts.render('forward_zh',**fields))
        self.assertEqual(prompts.render('forward_no_skill',**fields),prompts.render('forward_zh_no_skill',**fields))


if __name__=='__main__':unittest.main()
