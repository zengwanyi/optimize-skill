import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run_flash_upstream_diffuse as r


class UpstreamFlashDiffuseTests(unittest.TestCase):
    def test_actual_upstream_function_renders_unmodified_template_with_source_only(self):
        with tempfile.TemporaryDirectory() as directory:
            work=r.dataset.Work(Path(directory));work.human_dir.mkdir()
            source='第一集\n秦岚：我是霍云亭的母亲。\n柳如烟：我不相信。\n'
            path=work.human_dir/'ep01.txt';path.write_bytes(source.encode())
            answer='# Chapter 1: A Mistaken Wedding Identity\n\nThe bride rejects the mother’s claim.'
            with patch.object(r.s1_diffuse,'run_text',return_value=answer) as model:
                chapter=r.s1_diffuse.diffuse_episode(work,1,path,noise='heavy',model=r.MODEL,timeout=1800)
                expected=r.prompts.render('diffuse_heavy',episode_number=1,screenplay=source)
                self.assertEqual(model.call_args.args[0],expected)
                self.assertIn('Write everything in English',expected)
                self.assertIn('500-1200 words',expected)
                self.assertNotIn('codex_factual_correction',expected)
                self.assertEqual(chapter,answer)

    def test_original_chapter_parser_rejects_twelve_when_asking_for_one(self):
        with tempfile.TemporaryDirectory() as directory:
            work=r.dataset.Work(Path(directory));work.human_dir.mkdir();path=work.human_dir/'ep01.txt'
            path.write_text('原稿',encoding='utf-8')
            with patch.object(r.s1_diffuse,'run_text',return_value='# Chapter 12: Wrong Episode\n\nStory.'):
                with self.assertRaises(r.AgentError):
                    r.s1_diffuse.diffuse_episode(work,1,path,noise='heavy',model=r.MODEL,timeout=1800)

    def test_actual_upstream_validator_rejects_screenplay_markup(self):
        with tempfile.TemporaryDirectory() as directory:
            work=r.dataset.Work(Path(directory));work.human_dir.mkdir();path=work.human_dir/'ep01.txt'
            path.write_text('原稿',encoding='utf-8')
            with patch.object(r.s1_diffuse,'run_text',return_value='# Chapter 1: Wedding\n\nINT. HALL'):
                with self.assertRaisesRegex(r.AgentError,'markup'):
                    r.s1_diffuse.diffuse_episode(work,1,path,noise='heavy',model=r.MODEL,timeout=1800)

    def test_literal_original_story_assembly_keeps_all_episode_bodies(self):
        with tempfile.TemporaryDirectory() as directory:
            work=r.dataset.Work(Path(directory));work.human_dir.mkdir()
            for n in range(1,3):(work.human_dir/f'ep{n:02}.txt').write_text(str(n),encoding='utf-8')
            values=['# Chapter 1: First\n\nFirst events.','# Chapter 2: Second\n\nLast events.']
            with patch.object(r.s1_diffuse,'run_text',side_effect=values):
                r.s1_diffuse.run(work,noise='heavy',model=r.MODEL,workers=1)
            self.assertEqual(r.dataset.chapters_from(work.story_path,1,2),'\n\n---\n\n'.join(values))
            with patch.object(r.s1_diffuse,'run_text') as model:
                r.s1_diffuse.run(work,noise='heavy',model=r.MODEL,workers=1)
                model.assert_not_called()
            self.assertEqual(r.dataset.chapters_from(work.story_path,1,2),'\n\n---\n\n'.join(values))

    def test_transport_rejects_wrong_mode_model_and_extra_review_context(self):
        prompt='exact original prompt'
        request={'model':r.MODEL,'thinking':{'type':'disabled'},'messages':[{'role':'system','content':r.SYSTEM},{'role':'user','content':prompt}]}
        meta={'model':'deepseek-v4.1-flash-1017','reasoning_content_empty':True}
        r.validate_api_response(prompt,request,meta)
        bad=copy.deepcopy(request);bad['thinking']['type']='enabled'
        with self.assertRaisesRegex(ValueError,'mode'):r.validate_api_response(prompt,bad,meta)
        bad=copy.deepcopy(request);bad['messages'].append({'role':'user','content':'Codex corrections'})
        with self.assertRaisesRegex(ValueError,'Non-upstream'):r.validate_api_response(prompt,bad,meta)
        bad=copy.deepcopy(meta);bad['model']='deepseek-v4-pro'
        with self.assertRaisesRegex(ValueError,'different model'):r.validate_api_response(prompt,request,bad)


if __name__=='__main__':unittest.main()
