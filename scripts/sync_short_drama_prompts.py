"""Check current API adapters and standalone copies; --write refreshes them."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from skilltrain import memory, prompts
CURRENT = ROOT / 'prompts/short_drama'
ADAPTERS = ('outline', 'reconstruct', 'compare', 'compare_batch', 'reduce_work',
            'reduce_batch', 'route', 'route_ids_v3', 'update', 'writer_context')


def derived_adapters():
    """Render machine-interface versions from the current method templates."""
    comparison = (CURRENT/'loss.md').read_text(encoding='utf-8').split('## 输出', 1)[0]
    comparison = prompts._SLOT.sub(lambda m: {'work':'输入指定的作品',
        'episode_range':'输入指定的范围'}[m[1]], comparison)
    comparison += '\n输入JSON提供作品、集号、对应原稿、重构稿及实际载入卡片。originals或human_reference是原稿，drafts或reconstruction是重构稿。不得引用别集或不存在的原句。\n'
    batch = comparison + '''
逐集覆盖输入的全部请求集数。每项引文必须逐字连续存在于对应集文本中，最多60汉字，不改标点、不拼接或添加省略号；一方无对应句时用空字符串并解释缺少的功能，两方不能同时为空。
写作技法比较、剧情或大纲约束问题、有效写法分开记录。不将约束问题学成技法，读过卡片不自动证明因果作用。
为适配批处理，只输出以下JSON，不要Markdown代码围栏或额外说明；内容使用简体中文：
{"episodes":[{"episode":1,"findings":[{"aspect":"实际观察到的技法","human_quote":"原稿逐字短引","model_quote":"重构稿逐字短引","analysis":"双方实际决策、差异、作用及原因","boundary":"适用条件和例外"}],"constraint_issues":["剧情或大纲约束问题"],"positives":["有效写法及可能作用"]}],"work_summary":"本轮作品中可由逐集证据支持的观察"}
'''
    reduction = prompts.render('reduce', prompt_dir=CURRENT, n='若干',
                               reports_section='报告见本次输入JSON，各结论须注明来源作品。')
    single = '本调用先归并同一作品的逐集差异报告，供后续跨作品分析；单作品内重复不是跨作品证据。\n\n' + reduction
    single += '\n只有一部作品时，保留其具体观察和可迁移条件，不据此宣称通用规律。只输出中文Markdown归并报告。\n'
    policy = prompts.render('memory_policy', prompt_dir=CURRENT,
                            folder_guide=memory.folder_guide(), body_heading=memory.BODY_HEADING,
                            max_lines=memory.MAX_LINES, max_body_chars=memory.MAX_BODY_CHARS,
                            max_description_chars=memory.MAX_DESCRIPTION_CHARS)
    return {
        'compare':comparison + '\n只输出简体中文Markdown报告，保留双方逐字短引及具体差异，单段引文最多60汉字。\n',
        'compare_batch':batch, 'reduce_work':single,
        'reduce_batch':reduction + '\n按输入works中的报告逐一归因；保留来源，不虚构未提供的作品或证据。\n',
        'update':prompts.render('update_ZH', prompt_dir=CURRENT, memory_policy=policy),
    }


def copies():
    for name in ADAPTERS:
        yield CURRENT / 'api' / f'{name}.txt', ROOT / 'training_deepseek/prompts' / f'{name}.txt'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='Refresh API adapters and standalone copies')
    args = parser.parse_args()
    stale = []
    # These aliases are exact copies, including the supplied screenplay bytes.
    for role, adapter in (('diffuse_heavy', 'outline'), ('screenplay', 'reconstruct'),
                          ('writer_context_ZH', 'writer_context')):
        source, target = CURRENT/f'{role}.md', CURRENT/'api'/f'{adapter}.txt'
        data = source.read_bytes()
        if target.is_file() and target.read_bytes() == data:
            continue
        if args.write:
            target.write_bytes(data)
        else:
            stale.append(str(target.relative_to(ROOT)))
    for name, text in derived_adapters().items():
        target = CURRENT/'api'/f'{name}.txt'
        if target.is_file() and target.read_text(encoding='utf-8') == text:
            continue
        if args.write:
            target.write_text(text, encoding='utf-8')
        else:
            stale.append(str(target.relative_to(ROOT)))
    for source, target in copies():
        data = source.read_bytes()
        if target.is_file() and target.read_bytes() == data:
            continue
        if args.write:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        else:
            stale.append(str(target.relative_to(ROOT)))
    if stale:
        raise SystemExit('Stale prompt copies (run with --write):\n' + '\n'.join(stale))
    print('Prompt copies synchronized.' if args.write else 'All prompt copies match the current set.')


if __name__ == '__main__':
    main()
