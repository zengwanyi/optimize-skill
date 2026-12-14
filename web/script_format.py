"""Dialogue cues used by the studio's generated scripts."""
import re

DIALOGUE_RULE = '人物对白单独成行，在说话人物名前加一个实心小三角，例如「▲ 周明远（低声）：妈，我回来了。」场标和出场人物表保持原格式。'
CUE = re.compile(r'^(?P<indent>[^\S\n]*)(?P<mark>▲[ \t]*)?(?P<name>[\u3400-\u9fffA-Za-z][\u3400-\u9fffA-Za-z0-9·]{0,15})(?:[ \t]*[（(][^()（）\n]+[）)])?[ \t]*[：:]')
LABELS = {'出场人物','出场','人物','角色','场景','场次','地点','时间','镜头','镜头语言','字幕','音效','动作','剧名','集名','道具','转场','画面','场景描述'}

def dialogue_marks(text, *, for_scoring=False):
    lines = []
    for line in text.split('\n'):
        cue = CUE.match(line)
        if cue and cue['name'] not in LABELS:
            if for_scoring and cue['mark']:
                line = cue['indent'] + line[cue.start('name'):]
            elif not for_scoring and not cue['mark']:
                line = cue['indent'] + '▲ ' + line[cue.start('name'):]
        lines.append(line)
    return '\n'.join(lines)
