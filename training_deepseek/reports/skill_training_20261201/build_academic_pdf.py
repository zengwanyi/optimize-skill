"""Export the in-place Markdown report to a typeset, vector-figure PDF."""
from pathlib import Path
import json
import re
import subprocess
import fitz
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent
REPORT = OUT / '2026-12-01--skill-training--r01--failure-analysis.md'
PANDOC = Path(r'C:\Users\22917\AppData\Local\Microsoft\WinGet\Packages\JohnMacFarlane.Pandoc_Microsoft.Winget.Source_8wekyb3d8bbwe\pandoc-3.10\pandoc.EXE')
XELATEX = Path(r'D:\22917\bishe\texlive\2024\bin\windows\xelatex.EXE')
BUILD = OUT / 'academic-build'
QA = OUT / 'qa-render'


def main():
    BUILD.mkdir(exist_ok=True)
    QA.mkdir(exist_ok=True)
    report = REPORT.read_text(encoding='utf-8')
    body = report.split('---', 2)[2].strip()
    body = re.sub(r'^# .*\n\n\*\*.*?\*\*\n\n', '', body, count=1)
    body = re.sub(r'(analysis-output/figures/cs-fig[^)]+)\.png', r'\1.pdf', body)
    # The ratio sign lacks a bold Times glyph; an ASCII colon has the same meaning.
    body = body.replace('\u2236', ':')
    source = BUILD / 'report-typeset-input.md'
    source.write_text(body, encoding='utf-8')
    metadata = BUILD / 'typesetting.yaml'
    metadata.write_text('''title: "中文短剧技能库的训练与评估"
subtitle: "基于 Skill Training 的双实验探索性研究"
date: "2026年12月1日"
documentclass: ctexart
classoption:
  - UTF8
  - zihao=5
papersize: a4
geometry:
  - top=20mm
  - bottom=20mm
  - left=22mm
  - right=22mm
mainfont: Times New Roman
sansfont: Arial
monofont: Consolas
CJKmainfont: SimSun
CJKsansfont: Microsoft YaHei
linestretch: 1.12
colorlinks: true
linkcolor: MidnightBlue
urlcolor: MidnightBlue
header-includes:
  - \\usepackage{float}
  - \\usepackage{caption}
  - \\usepackage{fancyhdr}
  - \\floatplacement{figure}{H}
  - \\captionsetup{font=small,labelfont=bf,labelsep=quad}
  - \\captionsetup[figure]{labelformat=empty}
  - \\setlength{\\intextsep}{9pt}
  - \\setlength{\\parskip}{3pt}
  - \\setlength{\\headheight}{15pt}
  - \\pagestyle{fancy}
  - \\fancyhf{}
  - \\fancyhead[L]{\\small 中文短剧技能库的训练与评估}
  - \\fancyhead[R]{\\small 技术报告 · 2026}
  - \\fancyfoot[C]{\\small \\thepage}
  - \\ctexset{section={format=\\large\\bfseries,beforeskip=12pt,afterskip=6pt},subsection={format=\\normalsize\\bfseries,beforeskip=9pt,afterskip=4pt}}
  - \\widowpenalty=10000
  - \\clubpenalty=10000
  - \\interlinepenalty=10000
  - \\raggedbottom
  - \\makeatletter
  - \\renewcommand{\\maketitle}{\\begin{center}{\\LARGE\\bfseries\\@title\\par}\\vspace{0.5em}{\\small\\@date\\par}\\end{center}\\vspace{0.5em}}
  - \\makeatother
''', encoding='utf-8')
    pdf = OUT / '中文短剧技能库实验报告.pdf'
    command = [str(PANDOC), str(source), '--from=markdown+tex_math_dollars',
               '--pdf-engine=' + str(XELATEX), '--metadata-file=' + str(metadata),
               '--resource-path=' + str(OUT), '--shift-heading-level-by=-1',
               '-o', str(pdf)]
    result = subprocess.run(command, cwd=OUT, capture_output=True, text=True,
                            encoding='utf-8', errors='replace', timeout=240)
    (BUILD / 'pandoc.log').write_text(result.stdout + result.stderr, encoding='utf-8')
    if result.returncode:
        raise RuntimeError((result.stdout + result.stderr)[-7000:])
    doc = fitz.open(pdf)
    texts = []
    thumbs = []
    for i, page in enumerate(doc):
        texts.append(page.get_text())
        pix = page.get_pixmap(matrix=fitz.Matrix(1.3, 1.3), alpha=False)
        path = QA / f'page-{i+1:02}.png'
        pix.save(path)
        thumb = Image.open(path)
        thumb.thumbnail((390, 560))
        thumbs.append(thumb.copy())
    cols = 3
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new('RGB', (cols*420, rows*595), '#DDE2E6')
    draw = ImageDraw.Draw(sheet)
    for i, thumb in enumerate(thumbs):
        x = (i % cols)*420 + 15
        y = (i // cols)*595 + 25
        sheet.paste(thumb, (x, y))
        draw.text((x, y-17), f'Page {i+1}', fill='#152536')
    sheet.save(QA / 'contact-sheet.png')
    (QA / 'extracted-text.txt').write_text('\n\n'.join(texts), encoding='utf-8')
    qa = {'pages': len(doc), 'page_text_lengths': list(map(len, texts)),
          'pdf': pdf.name, 'vector_figures': 5,
          'text_has_replacement_character': '\ufffd' in ''.join(texts),
          'tex_warnings': result.stderr.strip()}
    (QA / 'pdf-checks.json').write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(qa, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
