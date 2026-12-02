"""验证配置选中的模板进入实际生成、训练和评估请求。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from config import model as settings
from skilltrain import prompts, evaluate
from skilltrain.workflows import s1_outline, s4_backward
from tests.test_compact_outline import sample


class PromptSelectionTests(unittest.TestCase):
    def templates(self):
        folder=Path(tempfile.mkdtemp(prefix='selected-prompts-'))
        choices={}
        for role,name in settings.PROMPTS.items():
            new=role+'_chosen'
            (folder/(new+'.md')).write_text((prompts.PROMPT_DIR/(name+'.md')).read_text()+f'\nSELECTED_{role}\n')
            choices[role]=new
        return folder,choices

    def test_outline_selection_controls_request_and_cache_identity(self):
        folder,choices=self.templates();out=folder/'output'
        with patch.dict(settings.PROMPTS,choices),patch.object(prompts,'PROMPT_DIR',folder), \
                patch.object(s1_outline.agent,'run_text',return_value=json.dumps(sample(),ensure_ascii=False)) as call:
            s1_outline.run({1:'EP 1\n顾安保管钥匙。'},'样例',out)
            self.assertIn('SELECTED_outline',call.call_args.args[0])
            config=json.loads((out/'生成配置.json').read_text())
            self.assertEqual(config['prompt'],'outline_chosen')
            with patch.dict(settings.PROMPTS,{'outline':'forward_chosen'}),self.assertRaisesRegex(ValueError,'不同配置'):
                s1_outline.run({1:'EP 1\n顾安保管钥匙。'},'样例',out)

    def test_training_selects_forward_loss_backward_and_memory_policy(self):
        # Reuse the end-to-end fake API scenario; only the chosen files differ.
        from tests.test_deepseek import TestAgentAndTraining
        folder,choices=self.templates();case=TestAgentAndTraining();case.setUp()
        with patch.dict(settings.PROMPTS,choices),patch.object(prompts,'PROMPT_DIR',folder):
            case._training_cycle('deepseek_flash',language='zh')
        run=case.root/'runs/demo'
        for role,path in {
            'forward':run/'epoch_00/step_00/example/forward_prompt.md',
            'loss':run/'loss/epoch_00/step_00/example_prompt.md',
            'backward':run/'epoch_00/step_00/backward/g01/backward_prompt.md',
        }.items():
            self.assertIn('SELECTED_'+role,path.read_text())
        self.assertIn('SELECTED_memory_policy',(run/'epoch_00/step_00/backward/g01/backward_prompt.md').read_text())
        self.assertEqual(json.loads((run/'config.json').read_text())['prompts']['loss']['name'],'loss_chosen')

    def test_reduce_uses_selected_template(self):
        folder,choices=self.templates();report=folder/'loss.txt';report.write_text('差异反馈')
        with patch.dict(settings.PROMPTS,choices),patch.object(prompts,'PROMPT_DIR',folder), \
                patch.object(s4_backward,'run_text',return_value='共同反馈') as call:
            s4_backward.reduce(samples=[{'work':'甲','first':1,'last':1,'loss_report':str(report)}],out_path=folder/'summary.txt')
        self.assertIn('SELECTED_reduce',call.call_args.args[0])

    def test_evaluation_uses_selected_prompt_for_both_orders(self):
        folder,choices=self.templates()
        for arm in ['before','after']:
            (folder/arm).mkdir();(folder/arm/'ep01.txt').write_text('原文一 原文二')
        story=folder/'story.md';story.write_text('# Chapter 1: 开场\n故事提纲')
        scores={k:3 for k in ['voice','dialogue','pacing','fidelity','overall']}
        evidence=[{'quote':q,'reason':'说明'} for q in ['原文一','原文二']]
        reply=json.dumps({'scores':{'A':scores,'B':scores},'evidence':{'A':evidence,'B':evidence},'winner':'tie','reason':'相同'})
        with patch.dict(settings.PROMPTS,choices),patch.object(prompts,'PROMPT_DIR',folder), \
                patch.dict(settings.EVALUATE,{'model':'deepseek_flash'}), \
                patch.object(evaluate.agent,'run_text',return_value=reply) as call:
            evaluate.main(['--before',str(folder/'before'),'--after',str(folder/'after'),
                           '--outline',str(story),'--run',str(folder/'run'),'--first','1','--last','1'])
        self.assertEqual(call.call_count,2)
        for item in call.call_args_list:self.assertIn('SELECTED_evaluate',item.args[0])

    def test_unknown_file_and_wrong_template_variables_fail_early(self):
        with patch.dict(settings.PROMPTS,{'outline':'missing_template'}),self.assertRaisesRegex(ValueError,'不存在'):
            prompts.selected('outline')
        with patch.dict(settings.PROMPTS,{'outline':'../outside'}),self.assertRaises(ValueError):
            prompts.selected('outline')
        with self.assertRaises(KeyError):prompts.render_selected('forward')


if __name__=='__main__':unittest.main()
