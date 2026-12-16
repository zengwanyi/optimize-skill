import io, os, unittest
from pathlib import Path
from unittest.mock import patch


class StudioStoryboardTest(unittest.TestCase):
    def setUp(self):
        import sqlite3
        from web import server
        self.server = server
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        schema = Path(server.__file__).read_text().split('c.executescript("""')[-1].split('"""')[0]
        self.db.executescript(schema)
        self.db.execute("insert into episodes(id,email) values(1,'owner')")
        self.db.execute("insert into finals values(1,1,'第一场')")
        self.data = dict(ep=1, body='第一场', generate=True)

    @patch('skilltrain.agent._complete', autospec=True)
    @patch('web.board_table.messages', return_value=[{'content':'技能'}])
    def test_saved_and_scoped(self, prompt, complete):
        complete.return_value = {'message': {'content': '[[1,"全景","固定","镜一","无","2s","开场"]]'}}
        for _ in range(2):
            self.assertEqual(self.server.storyboard(self.db, 'owner', self.data)['rows'][0][3], '镜一')
        prompt.assert_called_once_with('第一场')
        complete.assert_called_once()
        with self.assertRaises(ValueError):
            self.server.storyboard(self.db, 'other', self.data)
        self.db.execute("update finals set body='新稿'")
        with self.assertRaises(ValueError):
            self.server.storyboard(self.db, 'owner', self.data)
        result = self.server.storyboard(self.db, 'owner', dict(ep=1, body='新稿'))
        self.assertEqual(result['rows'], [])

    @patch.dict(os.environ, {}, clear=True)
    @patch('web.board_table.messages', return_value=[{'content':'技能'}])
    @patch('skilltrain.agent._complete', autospec=True)
    def test_project_api_without_writer(self, complete, prompt):
        from skilltrain.agent import AgentError
        complete.side_effect = AgentError("finish_reason='length'")
        with self.assertRaisesRegex(ValueError, '输出上限'):
            self.server.storyboard(self.db, 'owner', self.data)
        self.assertEqual(complete.call_args.kwargs['model'], 'deepseek_flash')
        self.assertFalse(self.server.board_jobs)

    def test_unconfirmed_blocked(self):
        self.db.execute('delete from finals')
        self.db.execute("insert into working values(1,'第一场',1)")
        self.db.execute("insert into drafts values(1,1,'open','完成','第一场')")
        with self.assertRaises(ValueError):
            self.server.storyboard(self.db,'owner',self.data)

    def test_workbook(self):
        import zipfile
        from web.board_table import HEADERS, excel, parse
        rows = parse('[[1,"特写","固定","=1+1","无","2s","开场"]]')
        with zipfile.ZipFile(io.BytesIO(excel(rows))) as z:
            xml = z.read('xl/worksheets/sheet1.xml')
            self.assertNotIn(b'<f>',xml)
            self.assertIn(b'A1:G2',xml)
            for header in HEADERS:
                self.assertIn(header.encode(),z.read('xl/sharedStrings.xml'))
