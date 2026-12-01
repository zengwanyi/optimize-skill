"""Train a separate Chinese skill library from the frozen five-episode work."""
from pathlib import Path
import sys
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skilltrain import prompts
from skilltrain.workflows import s5_train

LANGUAGE_POLICY = '''
## 中文任务要求
本次训练材料是中文灵异短剧。所有生成剧本、差异报告、归并反馈与技能正文使用简体中文。
技能卡的 YAML 字段名 description 和正文标题 ## Rules 保留原格式，description 的值使用中文；目录名和工具协议保持原约定。
剧本保留 EP n 首行，场景标题保留 INT./EXT. 标记，人物、对白、动作与场景名称使用中文。
学习可迁移的写作方法，不记录本作品的人名、具体事件、集号或独有设定。
区分通用技巧与灵异短剧类型规则；不要把参考原稿的每个习惯都视为正确规范。
保持金额、结算条件、人物关系与知情顺序，不擅自补写关键事实。
中文对白须自然，不模仿英文短句节奏；旁白、内心独白、屏幕字幕按剧情需要使用，不一律禁止。
只使用当前任务明确提供的输入、当前训练产物及本次技能库；不得读取其他实验的技能库、剧本或评审。
'''


def main():
    if os.environ.get('ANTHROPIC_BASE_URL', '').rstrip('/') != 'https://api.deepseek.com/anthropic':
        raise SystemExit('Set ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic in this terminal.')
    if not os.environ.get('ANTHROPIC_AUTH_TOKEN'):
        raise SystemExit('Set ANTHROPIC_AUTH_TOKEN to your DeepSeek key in this terminal.')
    run = ROOT / 'runs/zh-memory-deepseek'
    prompt_dir = run / 'training_prompts'
    if not prompt_dir.exists():
        prompt_dir.mkdir(parents=True)
        for source in (ROOT / 'prompts').glob('*.md'):
            (prompt_dir / source.name).write_text(source.read_text() + '\n' + LANGUAGE_POLICY)
    # Reuse these exact prompt snapshots when resuming.
    prompts.PROMPT_DIR = prompt_dir
    s5_train.main(['--work', str(ROOT / 'data/zh-transfer'),
                   '--runs-dir', str(ROOT / 'runs'), '--run-id', 'zh-memory-deepseek',
                   '--steps', '5', '--episodes-per-step', '1', '--epochs', '1',
                   '--workers', '1', '--model', 'deepseek-flash[1m]'])


if __name__ == '__main__':
    main()
