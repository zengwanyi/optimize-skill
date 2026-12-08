# 使用说明

所有命令在项目根目录执行。模型和训练参数编辑 `config/model.py`，密钥、接口地址和实际模型名称映射编辑本地 `config/model_api.py`。

## 数据与提纲

已有分集直接放入 `data/作品名/ep01.txt` 等文件。PDF 或普通长剧本也可先整理：

```bash
python -m skilltrain prepare --text 原稿.txt --work data/作品名 --episodes 20
```

自动分集依据场景边界，处理后应核对集数和边界。已有分集的原稿无需重新切分。PDF 输入使用 `--pdf`，并需要安装 `pdftotext`。

```bash
python -m skilltrain outline --work data/作品名
```

输出默认位于 `output/dagang/作品名_new/`：

- `作品名_new.txt`：只有提纲。
- 事实表模式下的 `作品名_事实表.json`：截至最新已完成集的有效事实与认知边界。
- 事实表模式下的 `作品名_历史变更.jsonl`：失效、纠正和已解问题的历史。
- `.记录/`：逐集生成请求、模型回复和程序检查记录。
- `生成配置.json`、`生成状态.json`：实际配置、输入校验和进度。

支持对按 `EP 1`、`EP 2` 等分集的合并 TXT 使用 `--source 文件.txt`。此方式只生成输出文件；`--work` 方式还会在整部成功后写入作品目录的 `story.md`，供训练和重构使用。更新已有不同内容的 `story.md` 时先归档旧文件。

默认 heavy 模式每次接收本集原稿，并缓存返回的 Chapter 章节。选择 diffuse_fact 后，模型只接收当前集、上一集和此前有效事实。观众认知与角色认知分别记录，未揭露秘密保留为问题。生成后只进行原有结构、行号及状态检查，不再额外调用模型核查。事实表压缩交由模型按提示词完成，程序不截断、不改写事实表。

相同配置、提示词和输入可续跑；发生变化时使用新的 `--out` 目录。事实表模式下失败回复保留，续跑从上一版模型回复继续修订。

## 训练

训练前为每部作品完成 `outline --work`。多部作品重复传入 `--work`，共同更新一个技能库：

```bash
python -m skilltrain train --work data/作品甲 --work data/作品乙 \
  --work data/作品丙 --work data/作品丁 --require-all-works --run-id experiment01
```

训练内部顺序为：依据提纲和当前技能重构 → 对照原稿分析差异 → 合并多部剧的共同反馈 → 更新共享技能卡。每个 step 处理每部作品相同的集数区间；每个 epoch 从第一段重新开始。

`TRAIN` 中默认 `steps=4`、`episodes_per_step=5`、`epochs=1`、`group_size=4`、`workers=4`。这适用于4部各20集的作品、每轮4次共享更新。集数不满整步时，当前代码不会自动处理尾部，需先调整每步集数或实现尾集调度。

相同参数与运行编号可续跑；模型、语言、数据等关键配置变化时需要新编号。训练不会重新生成提纲。`--require-all-works` 要求当前批次所有作品成功后再更新技能；`--no-backward` 可冻结技能，`--init-pool` 可指定已有技能库作为起点。

输出位于 `runs/<运行编号>/`。最终技能库在 `memory/`，各步重构稿和技能变更分别保留。`steps` 和 `epochs` 控制更新次数，不是大模型权重训练参数。

## 重构与评估

```bash
python -m skilltrain forward --work data/作品名 --pool runs/experiment01/memory \
  --out output/作品名 --first 1 --last 20
```

`--no-skill` 可代替 `--pool`，用于生成无技能对照。重构只读取提纲及指定技能，不读取原稿、差异报告或其他训练重构稿。

```bash
python -m skilltrain evaluate --before output/无技能/scripts \
  --after output/有技能/scripts --outline data/作品名/story.md \
  --run output/作品名/evaluate --first 1 --last 20
```

评估对同一集随机安排匿名标签，并分别以 AB、BA 顺序比较；核对原文引证和评分范围，输出逐集分数、整体偏好及汇总。`--prepare-only` 只冻结输入，不发起评估。`EVALUATE` 单独选择评估模型，复用相应提供商的密钥和接口地址。

## 提示词与配置

| 文件或配置 | 用途 |
|---|---|
| `prompts/short_drama/diffuse_heavy.md` | 默认逐集大纲 |
| `prompts/short_drama/screenplay.md` | 重构阶段的剧本规范与 JSON 交付协议 |
| `prompts/short_drama/diffuse_fact.md` | 压缩提纲与事实表更新 |
| `prompts/short_drama/forward.md` | 使用技能重构 |
| `prompts/short_drama/forward_no_skill.md` | 无技能重构 |
| `prompts/short_drama/loss.md` | 原稿与重构的差异反馈 |
| `prompts/short_drama/reduce.md` | 合并多部作品的反馈 |
| `prompts/short_drama/backward.md` | 根据反馈更新技能 |
| `prompts/short_drama/memory_policy.md` | 技能卡格式和容量限制 |
| `prompts/short_drama/evaluate.md` | AB盲评规则和评分格式 |
| `PROMPTS` | 上述各角色使用的提示词文件名 |
| `TRAIN` | 整个训练循环的共享模型、调度及超时 |
| `OUTLINE`、`REWRITE`、`EVALUATE` | 三个独立阶段的运行参数 |

`DEFAULT` 提供 DeepSeek 的默认值，`OPENAI` 控制 OpenAI 默认推理级别与预算。各阶段配置在下一次启动时读取，显式命令行参数优先。`max_tokens` 是回复上限，正文目标长度由提示词和检查规则控制。运行记录只保存公开参数。

章节标题统一为 `# Chapter N: 中文标题`，剧本文件首行为 `EP N`，技能卡正文标题为 `## Rules`，正文和说明使用中文。

事实表的压缩规则写在 `prompts/short_drama/diffuse_fact.md`：当前事实与未解问题合计目标5—8条、最多10条，内容较少时允许更少，每条40字以内，不靠补写或猜测凑数。

所有活动提示词通过 `config/model.py` 的 `PROMPTS` 选择，训练与独立重构共享 `forward`/`forward_no_skill` 的选择。文件名不带 `.md`；模板应保留原有变量和输出结构。heavy/light 输出 Chapter 文本，diffuse_fact 输出含事实表的 JSON。训练、提纲和评估记录包含选用的模板名与内容摘要，变化后使用新的运行编号或输出目录。核查提示词仍不参与调用。
