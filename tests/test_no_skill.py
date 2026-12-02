"""No-skill reconstruction must omit both learned instructions and file access."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from skilltrain import dataset
from skilltrain.workflows import s2_forward

class TestNoSkill(unittest.TestCase):
    def test_writer_gets_only_outline_and_own_output(self):
        root=Path(tempfile.mkdtemp(prefix='skilltrain-no-skill-'))
        (root/'ep01.txt').write_text('EP 1\n原稿对白')
        (root/'story.md').write_text('# Chapter 1: Arrival\n一个人来到门前。')
        out=root/'baseline'
        def fake(**kwargs):
            self.assertEqual(kwargs['read_paths'],[(root/'story.md').resolve()])
            self.assertNotIn('## 技能库',kwargs['prompt'])
            self.assertNotIn('00_general_rules',kwargs['prompt'])
            self.assertNotIn('只依据提纲和技能卡',kwargs['prompt'])
            for file in kwargs['expect']:file.write_text('EP 1\n第一集\n他走到门前。')
            (out/'forward_reads.txt').write_text(str(root/'story.md')+'\n')
            return 0
        with patch.object(s2_forward,'run_agent',side_effect=fake),patch.object(s2_forward.memory,'headers') as headers:
            self.assertTrue(s2_forward.run(work=dataset.load(root),out_dir=out,pool=None,
                first=1,last=1,language='zh',off_limits=[root/'ep01.txt']))
        headers.assert_not_called()
