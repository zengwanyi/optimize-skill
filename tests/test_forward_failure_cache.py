"""Failed tool agents must not become successful caches just by writing files."""
import json
from pathlib import Path
import tempfile
import unittest
from skilltrain.workflows import s2_forward


class FailedCacheTests(unittest.TestCase):
    def test_failed_or_incomplete_trace_is_not_done(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'scripts').mkdir()
            (root/'scripts/ep01.txt').write_text('EP 1\npartially finished')
            (root/'forward_reads.txt').write_text('')
            log=root/'forward.jsonl'
            log.write_text(json.dumps({'type':'system','subtype':'init'})+'\n')
            self.assertFalse(s2_forward.is_done(root,1,1))
            log.write_text(json.dumps({'type':'result','is_error':True})+'\n')
            self.assertFalse(s2_forward.is_done(root,1,1))
            log.write_text(json.dumps({'type':'result','is_error':False})+'\n')
            self.assertTrue(s2_forward.is_done(root,1,1))
