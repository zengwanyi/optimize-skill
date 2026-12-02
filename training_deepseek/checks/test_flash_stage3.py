import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run_flash_stage3 as s


class FlashOutlineChecks(unittest.TestCase):
    def test_pro_return_cannot_pass_as_flash(self):
        with patch.object(s,'ORIGINAL_API',return_value='OK'),patch.object(s,'last_meta',return_value={'model':'deepseek-v4-pro'}):
            with self.assertRaisesRegex(ValueError,'did not return a Flash'):
                s.checked_api('probe')

    def test_actual_flash_checkpoint_cannot_change_mid_run(self):
        with patch.object(s,'ORIGINAL_API',return_value='OK'),patch.object(s,'last_meta',return_value={'model':'deepseek-flash-other'}),patch.object(s,'EXPECTED_MODEL','deepseek-flash-1017'):
            with self.assertRaisesRegex(ValueError,'changed during'):
                s.checked_api('outline')

    def test_two_explicit_october_17_response_spellings_are_accepted(self):
        for model in s.FLASH_1017_RESPONSE_IDS:
            with patch.object(s,'ORIGINAL_API',return_value='OK'),patch.object(s,'last_meta',return_value={'model':model}):
                self.assertEqual(s.checked_api('outline'),'OK')

    def test_september_10_checkpoint_is_rejected(self):
        with patch.object(s,'ORIGINAL_API',return_value='OK'),patch.object(s,'last_meta',return_value={'model':'deepseek-v4-1-flash-260910'}):
            with self.assertRaisesRegex(ValueError,'changed during'):
                s.checked_api('outline')

    def test_freeze_requires_review_of_all_forty_episodes(self):
        manifest={'works':[{'title':t,'episode_count':10} for t in ['甲','乙','丙','丁']]}
        rows=[{'work':t,'episode':n} for t in ['甲','乙','丙','丁'] for n in range(1,11)][:-1]
        with patch.object(s,'read',return_value={'reviewer':'Codex','episodes':rows}),patch.object(s.engine,'freeze_outlines') as freeze:
            with self.assertRaisesRegex(ValueError,'cover 40 episodes'):s.freeze(manifest)
            freeze.assert_not_called()

    def test_complete_coverage_does_not_override_a_failed_factual_review(self):
        manifest={'works':[{'title':t,'episode_count':10} for t in ['甲','乙','丙','丁']]}
        rows=[{'work':t,'episode':n,'status':'failed_after_two_corrections'} for t in ['甲','乙','丙','丁'] for n in range(1,11)]
        with patch.object(s,'read',return_value={'reviewer':'Codex','episodes':rows}),patch.object(s.engine,'freeze_outlines') as freeze:
            with self.assertRaisesRegex(ValueError,'Unresolved factual correction'):s.freeze(manifest)
            freeze.assert_not_called()

    def test_utf8_lf_write_matches_exact_body_hash(self):
        text='第1集\n\n人物确认条件。\n'
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'outline.txt';s.write(path,text)
            self.assertEqual(path.read_bytes(),text.encode('utf-8'))
            self.assertEqual(s.sha(path.read_bytes()),hashlib.sha256(text.encode()).hexdigest())

    def test_character_name_used_as_company_name_fact_is_not_spoken_dialogue(self):
        source='秦岚：集团用我的名字取的。\n霍云亭：秦岚二字取自哪里？'
        self.assertEqual(s.outline_dialogue_quotes('霍云亭问“秦岚”二字的来历。',source),[])

    def test_spoken_phrase_cannot_use_name_exception(self):
        source='甲：快还钱。'
        self.assertEqual(s.outline_dialogue_quotes('他喊“快还钱”，随后离开。',source),['快还钱'])

    def test_indirect_description_can_retain_factual_amount(self):
        result=json.dumps({'replacements':[{'original':'八十万','paraphrase':'他听到八十万的欠款数额'}]},ensure_ascii=False)
        with patch.object(s.engine,'api',return_value=result):
            self.assertEqual(s.paraphrase_outline_spans('她听到“八十万”。','甲：八十万。','甲',1),'她听到他听到八十万的欠款数额。')

    def test_single_character_is_not_a_copy_detector(self):
        result=json.dumps({'replacements':[{'original':'会','paraphrase':'他表示会与对方商量'}]},ensure_ascii=False)
        with patch.object(s.engine,'api',return_value=result):
            self.assertNotIn('“',s.paraphrase_outline_spans('他答“会”。','甲：会。','甲',1))

    def test_long_spoken_sentence_cannot_survive_in_paraphrase(self):
        result=json.dumps({'replacements':[{'original':'你赶快还钱','paraphrase':'他要求你赶快还钱'}]},ensure_ascii=False)
        with patch.object(s.engine,'api',return_value=result):
            with self.assertRaisesRegex(ValueError,'repair failed'):
                s.paraphrase_outline_spans('他说“你赶快还钱”。','甲：你赶快还钱。','甲',1)


if __name__=='__main__':unittest.main()
