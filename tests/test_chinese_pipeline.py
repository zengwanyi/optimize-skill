"""中文章节、技能卡和全中文提示词的兼容性检查。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from skilltrain import dataset,memory,prompts
from skilltrain.workflows import s1_diffuse,s2_forward

class TestChinesePipeline(unittest.TestCase):
    def test_flat_source_blocks_episodes_but_allows_sibling_outline(self):
        folder = Path(tempfile.mkdtemp(prefix="skilltrain-flat-source-"))
        work = folder / "作品"
        work.mkdir()
        source = work / "ep01.txt"
        source.write_text("EP 1\n原稿")
        story = work / "story.md"
        story.write_text("# Chapter 1:开场\n大纲。")
        out = folder / "rewritten"
        with patch.object(s2_forward, "run", return_value=True) as forward:
            with self.assertRaises(SystemExit) as done:
                s2_forward.main(["--work", str(work), "--out", str(out),
                                 "--no-skill", "--first", "1", "--last", "1"])
        self.assertEqual(done.exception.code, 0)
        blocked = forward.call_args.kwargs["off_limits"]
        self.assertEqual(blocked, [source.resolve()])
        trace = folder / "reads.txt"
        trace.write_text(str(story) + "\n")
        self.assertTrue(s2_forward.check_closed_book(trace, blocked))
        trace.write_text(str(source) + "\n")
        self.assertFalse(s2_forward.check_closed_book(trace, blocked))

    def test_chapter_headers_select_correct_range_and_detect_duplicates(self):
        folder=Path(tempfile.mkdtemp(prefix='skilltrain-chinese-'))
        story=folder/'story.md';story.write_text('# Chapter 1:开场\n甲。\n\n# Chapter 2:冲突\n乙。\n')
        self.assertEqual(dataset.CHAPTER.findall(story.read_text()),['1','2'])
        self.assertEqual(s1_diffuse.HEADING.match(story.read_text()).group(1),'1')
        self.assertNotIn('甲。',dataset.chapters_from(story,2,2))
        story.write_text('# Chapter 1: 开场\n甲。\n\n# Chapter 1: Old\n乙。\n')
        with self.assertRaises(SystemExit):dataset.chapters_from(story,1,1)

    def test_old_chinese_header_cache_requires_explicit_regeneration(self):
        root = Path(tempfile.mkdtemp(prefix="chapter-cache-"))
        source = root / "ep01.txt"
        source.write_text("EP 1\n原稿")
        cached = root / ".cache/heavy/ch01.md"
        cached.parent.mkdir(parents=True)
        cached.write_text("# 第1章：旧缓存\n旧提纲")
        with patch.object(s1_diffuse, "run_text") as api:
            with self.assertRaisesRegex(s1_diffuse.AgentError, "--force"):
                s1_diffuse.diffuse_episode(dataset.load(root), 1, source,
                                          noise="heavy", model="deepseek_flash", timeout=10)
        api.assert_not_called()

    def test_cards_require_rules_header_with_chinese_body(self):
        folder=Path(tempfile.mkdtemp(prefix='skilltrain-chinese-card-'))/'01_craft_elements';folder.mkdir()
        p=folder/'动作明确.md'
        p.write_text('---\ndescription: 动作主体与目标不清时读取。\n---\n\n## Rules\n明确人物对谁或什么做了什么。\n')
        self.assertEqual(memory.lint_entry(p),[])
        self.assertEqual(memory.BODY_HEADING,'## Rules')
        p.write_text(p.read_text().replace('## Rules', '## 规则'))
        self.assertTrue(memory.lint_entry(p))

    def test_prompts_require_chinese_and_do_not_inject_unrelated_foreign_settings(self):
        heavy=prompts.render('diffuse_heavy',episode_number=3,screenplay='原稿')
        self.assertIn('# Chapter 3:',heavy);self.assertIn('简体中文',heavy)
        for name in ['forward','forward_zh','forward_no_skill','forward_zh_no_skill']:
            text=(prompts.PROMPT_DIR/(name+'.md')).read_text()
            self.assertIn('简体中文',text)
            self.assertNotIn('哈尔姆斯塔德',text)
            self.assertNotIn('Runa',text)
        for name in ['loss','reduce','backward','memory_policy']:
            self.assertIn('简体中文',(prompts.PROMPT_DIR/(name+'.md')).read_text())

if __name__=='__main__':unittest.main()
