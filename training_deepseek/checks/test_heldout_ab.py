import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import heldout_ab as e


class BlindExperimentChecks(unittest.TestCase):
    def test_original_test_sources_have_ten_episodes(self):
        missing = [str(path) for _, path in e.WORKS if not path.is_file()]
        if missing:
            self.skipTest('Private corpus unavailable; set SKILLTRAIN_SCREENPLAY_DIR. Missing: ' + ', '.join(missing))
        for _, path in e.WORKS:
            self.assertEqual([n for n, _ in e.extract_docx(path)], list(range(1, 11)))

    def test_docx_episode_extraction_and_invalid_order_without_private_corpus(self):
        ns = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'synthetic.docx'
            for ids in (list(range(1, 11)), [1, 2, 2] + list(range(4, 11))):
                doc = ET.Element(ns + 'document')
                body = ET.SubElement(doc, ns + 'body')
                for n in ids:
                    for text in (f'第{n}集', '▲甲拿出账本。\n甲：先把账算清楚。'*4):
                        paragraph = ET.SubElement(body, ns + 'p')
                        ET.SubElement(ET.SubElement(paragraph, ns + 'r'), ns + 't').text = text
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr('word/document.xml', ET.tostring(doc, encoding='utf-8'))
                if len(set(ids)) == 10:
                    self.assertEqual([n for n, _ in e.extract_docx(path)], ids)
                else:
                    with self.assertRaisesRegex(ValueError, 'exactly episodes'):
                        e.extract_docx(path)

    def test_commitment_changes_when_salt_or_allocation_changes(self):
        key = {'salt': 'one', 'allocations': {'test': {'A': 'skills', 'B': 'empty'}}}
        changed = {'salt': 'two', 'allocations': key['allocations']}
        self.assertNotEqual(e.commitment(key), e.commitment(changed))

    def test_negative_balance_blocks_before_any_generation(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(e, 'EXP', Path(temp)), \
             patch.object(e, 'balance', return_value={'is_available': False,
                'balance_infos': [{'currency': 'CNY', 'total_balance': '-0.56'}]}):
            with self.assertRaisesRegex(RuntimeError, '余额不足'):
                e.ensure_balance()
            self.assertEqual(e.read(Path(temp)/'status.json')['phase'], 'blocked_balance')

    def test_public_package_has_four_scripts_and_no_allocation_key(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            private, public = root/'private', root/'public'
            protocol = root/'protocol.md'
            protocol.write_text('固定标准。', encoding='utf-8')
            manifest = {'works': [{'title': '甲'}, {'title': '乙'}]}
            frozen = {t: [{'episode': n, 'outline': '共同事件。'} for n in range(1, 11)] for t in ('甲', '乙')}
            jobs = []
            for title in ('甲', '乙'):
                for label in ('A', 'B'):
                    job_id = title + label
                    jobs.append({'title': title, 'label': label, 'id': job_id})
                    p = private/'jobs'/job_id/'heldout_eval'/title/'scripts'
                    p.mkdir(parents=True)
                    for n in range(1, 11):
                        (p/f'ep{n:03}.txt').write_text(f'第{n}集\n甲：先把事情说清楚。\n▲甲取出账本。\n', encoding='utf-8')
            key = {'salt': 'secret-not-for-public', 'jobs': jobs, 'review_first': {t: ['A']*5+['B']*5 for t in ('甲','乙')}}
            public.mkdir()
            (public/'分组承诺.json').write_text('{}', encoding='utf-8')
            with patch.object(e, 'EXP', root), patch.object(e, 'PRIVATE', private), \
                 patch.object(e, 'PUBLIC', public), patch.object(e, 'PROTOCOL', protocol):
                e.package_materials(manifest, frozen, key)
            package = root/'四份匿名剧本_AB.zip'
            with zipfile.ZipFile(package) as z:
                self.assertEqual(len([n for n in z.namelist() if n.endswith('.txt')]), 4)
                self.assertFalse(any('private' in n or '映射' in n for n in z.namelist()))
                for name in z.namelist():
                    self.assertNotIn(b'secret-not-for-public', z.read(name))
            hashes = e.read(public/'文件校验值.json')
            self.assertTrue(all(e.sha((public/name).read_bytes()) == digest for name, digest in hashes.items()))

    def test_chinese_statistics_are_explicit_character_counts(self):
        value = e.text_metrics('第1集\n甲：先算账。\n乙：别急。\n▲甲拿出账本。\n甲（VO）：我不能再让。')
        self.assertEqual(value['longest_dialogue_volley'], 2)
        self.assertEqual(value['voice_over_cues'], 1)
        self.assertIn('mean_dialogue_han_characters', value)


if __name__ == '__main__':
    unittest.main()
