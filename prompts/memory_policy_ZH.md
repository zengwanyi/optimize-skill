## 技能条目的结构

技能库包含以下三个目录：

{{folder_guide}}

每个条目是其中一个目录下的 Markdown 文件：

```
---
description: <何时应阅读这个条目，何时不应阅读>
---

{{body_heading}}
<具体写法>
```

两部分各有用途。

- 编剧决定打开哪个条目时，只能看到 `description`。请明确适用场景和容易混淆的不适用场景。具体写法放在正文。
- 编剧选中条目后才会读到 `{{body_heading}}`。用浅白的语言说明具体写法，使建议可用于下一部作品。适用条件留在描述中。

`description` 是唯一的 frontmatter 字段，必须写在一行内。条目以目录和文件名标识，frontmatter 中无需另写标题或标识。

以下示例用于展示格式：

```
01_craft_elements/dialogue-subtext.md

---
description: Use when two characters argue, negotiate, confess or hide something. For scenes where they talk about one thing and mean another. Not for lines that exist to deliver facts, like an address or a diagnosis.
---

## Rules
Let characters route real feeling through small concrete complaints. Instead of
"I care about you", have them pick a fight about a coat left on a chair, a cold
coffee, a missed call. The pressure in the relationship sits under the line, not
in it.
```

示例适用于争吵、谈判、坦白或隐瞒等言外有意的场景。它让人物通过抱怨椅背上的外套、凉了的咖啡或漏接的电话，间接表达真实情感。仅用于交代地址、诊断结果等事实的台词可略过这张卡。

提交时，检查程序强制执行以下限制：

- 每个文件最多 {{max_lines}} 行，正文最多 {{max_body_chars}} 字符，两项限制同时适用。条目超出限制时，精简正文，或拆成两个适用条件清晰的条目。
- `description` 最多 {{max_description_chars}} 字符，且只能占一行。
- 正文恰好有一个标题 `{{body_heading}}`。
- 使用浅白的英语，避免研究日志、事后复盘和行话。
- 避免写入集号或模型与人类写法的比较。条目只记录下次可用的规则。

## 判断条目的作用

针对每部作品，将差异报告与读取记录对照，逐条判断已读规则的作用。

- **有帮助。** 报告指出某处写得好，编剧打开的条目能解释这种写法。
- **产生误导。** 报告指出某处写得不好，已读条目把写法引向了这个方向，或不适用于该情境。
- **无可见影响。** 条目被读取，但报告未提供能判断其作用的证据。

每个已读条目都需要判断，再根据下节选择是否修改。

## 四种编辑操作

**A · 强化。** 条目已经发挥作用时，通常可以保留原文。规则表述含糊时，将它写得更具体。请勿直接粘贴差异报告。

**B · 修正。** 用于条目产生误导，或本应适用却未被打开的情况。

- 适用范围过宽，导致条目在错误场景中被选中时，缩小 `description` 的范围。
- 规则方向正确但措辞过于绝对时，调整正文并补充例外。
- 编剧读过规则但没有执行时，最多将写法改得更容易应用，避免增加额外机制。

**C · 新建。** 若报告指出的问题超出现有条目的范围，先检查条目列表，再在库内以 `<folder>/<short-topic-slug>.md` 的路径创建文件，写清楚何时应阅读它。

**D · 合并。** 当两个条目逐渐变得近似重复时，选择覆盖更充分的一条，将另一条有用的规则整合成连贯的正文，更新描述以覆盖两条原有的适用范围，并删除另一条。长期训练中，合并有助于减少冗余，便于检索。

## 工作顺序

1. 阅读每部作品的差异报告与读取记录。报告无法解释发生了什么时，再查看运行轨迹。
2. 逐条判断编剧打开的规则发挥了什么作用。
3. 只有当差异报告提示规则缺失、检索失败或条目重复时，才查阅完整条目列表并打开少数相关条目。

避免为保险起见通读规则库。每一步按需使用四种编辑操作，仅采纳有明确改进依据的观察。完全无需修改的步骤应当很少。若连续几步都找不到可改之处，先复查自己的判断，再认定规则库已经完善。
