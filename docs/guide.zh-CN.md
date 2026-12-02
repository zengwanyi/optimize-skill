# 使用指南

所有命令在项目根目录运行。运行参数编辑 [`config/model.py`](../config/model.py)，密钥和接口地址填写在 [`config/model_api.py`](../config/model_api.py)。

## 准备原稿

每部作品直接使用以下目录，不创建 `human/` 子目录：

```text
data/<文本名>/
├── ep01.txt              分集原稿，第一行是 EP 1
├── ep02.txt
├── story.md              全部集数的大纲
└── .cache/heavy/ch01.md   逐集大纲缓存
```

已有分集 TXT 时直接放入作品目录。长篇 TXT 或 PDF 可以切分；Word 原稿需先提取为 TXT：

```bash
python -m skilltrain prepare --text /path/to/example.txt --episodes 20
# 默认写入 data/example/；也可显式指定 --work data/作品名
python -m skilltrain diffuse --work data/example --noise heavy
```

`prepare` 按场景切分，分集边界应人工核对。重分集时旧 epNN.txt 逐个归档，同目录的大纲与缓存也归档，原始文档及其他文件保留。`diffuse --only 1` 只处理指定集的缓存，不生成完整 `story.md`；`--force` 重新生成选定大纲。

## 开始训练

```bash
python -m skilltrain train --work data/example \
  --run-id demo --steps 4 --episodes-per-step 5 --epochs 1
```

多作品训练重复传入 `--work`。同一步先并行重构各作品，再分别生成差异反馈，按组归并后依次更新共享技能库。`--workers` 和 `--group-size` 默认均为 4；`--group-size 0` 将全部作品放入一组。`--require-all-works` 要求该步全部作品成功后才更新技能。

写作模型只读取大纲、当前技能和自己的输出，原稿文件与差异报告不允许读取。训练所需的 `loss` 差异反馈保留，用于技能更新；judge 作为独立脚本按需运行，不在训练中自动执行。

## 剧本与技能的保存位置

默认保存于 `runs/<run-id>/`，可通过 `--runs-dir` 更换根目录：

```text
runs/demo/
├── config.json
├── lint_report.txt
├── memory/                         累计技能库，含独立 Git 历史
├── input/example.md                本次训练使用的大纲副本
├── loss/epoch_00/step_00/           差异反馈与多作品归并反馈
└── epoch_00/step_00/
    ├── example/
    │   ├── scripts/ep01.txt         本步重构剧本
    │   ├── forward_prompt.md
    │   ├── forward.jsonl
    │   ├── forward_trajectory.md
    │   └── forward_reads.txt
    └── backward/g01/
        ├── batch.json
        ├── backward_prompt.md
        ├── backward.jsonl
        ├── backward_trajectory.md
        ├── backward_reads.txt
        ├── memory_before/
        ├── memory_after/
        ├── memory.patch
        ├── lint_report.txt
        └── commit.txt
```

`memory/` 是训练完成后使用的技能库。每步 `scripts/` 是更新该步技能前生成的重构稿；即使取最后一轮，也不是全部使用最终技能库重写的结果。

如需用最终技能库改写整部作品，训练结束后单独运行：

```bash
python -m skilltrain forward --work data/example \
  --pool runs/demo/memory --out output/example --first 1 --last 20
```

最终改写稿位于 `output/example/scripts/ep01.txt` 等；提示词、调用记录、执行轨迹与读取记录位于 `output/example/`。这一步只读取技能，不更新技能。`--no-skill` 可代替 `--pool` 生成空库稿，不自动执行打分。

## 技能库

卡片按 `00_general_rules/`、`01_craft_elements/`、`02_genre_specifics/` 分类。每张 Markdown 卡片以 YAML `description` 开头，正文统一使用 `## Rules`。默认最多 50 行、正文 4800 字符、描述 800 字符。更新通过格式检查并提交后才写入 `commit.txt`。

## 续跑与模型配置

相同参数重跑训练命令即可续跑。作品、模型、语言、初始技能库等配置不符时拒绝续跑，应换 `--run-id`。`--init-pool` 复制现有技能库作为起点，`--no-backward` 冻结技能，不更新卡片。

模型选择支持 `deepseek_flash`、`deepseek_v4_pro`、`GPT_6.1_sol`，通过 `--model` 指定。普通调用使用 API 配置中的常规设置，`train` 使用训练专用设置。密钥无需写入命令行或环境变量。

压缩提纲使用 `prompts/new.md`，通过 `outline` 入口逐集生成。它只读取当前集、上一集和截至上一集的事实表，不输入后续集数；每集正文通常150—250字，最多300字，当前事实最多20条。生成后按 `prompts/new_review.md` 由同模型核查事实与认知边界，再进行格式、行号和状态迁移校验。模型核查不能保证任意剧本完全不泄密。

```bash
python -m skilltrain outline --source test/旧站回执/旧站回执_4集测试剧本.txt --name 旧站回执
```

也可使用 `--work data/作品名` 读取分集数据。默认结果在 `output/dagang/作品名_new/`：`作品名_new.txt` 只含提纲，`作品名_事实表.json` 保存最新有效事实，`作品名_历史变更.jsonl` 单独归档历史。三者位于同一文件夹；逐集原始请求、回复和核查记录在其 `.记录/` 中。相同输入和提示词可续跑，改变输入或提示词需用新的 `--out`。

旧事实若需订正，必须在历史变更中显式标记“纠正”并提供原因和来源；程序会保留旧条目原文。通常的状态变化应归档旧编号并使用新编号。失败后重新运行会从上一次模型回复继续修订，保留此前失败记录。

该入口使用 `config/model.py` 的 `OUTLINE`：默认 Flash、thinking="disabled"、max_tokens=8192。生成和核查使用同一配置，超时、API重试次数、生成修订次数和是否核查也在此设置。`TRAIN` 独立控制训练模型与 steps、episodes_per_step、epochs、group_size、workers；显式命令行参数覆盖对应默认值。

可用入口：`prepare`、`diffuse`、`outline`、`forward`、`loss`、`backward`、`train`。各入口的参数见 `python -m skilltrain <命令> --help`。提示词位于 `prompts/`，其中 `loss.md`、`reduce.md` 和 `backward.md` 分别负责差异反馈、归并和技能更新。

## 自动化测试与归档

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

自动化测试模拟 API，不调用真实模型；测试临时文件保存在系统临时目录。正常 Python 运行可能生成 `__pycache__`。重跑产生的旧文件以 `.名称.archive-随机标识` 归档，不自动批量清除。

大纲标题格式统一为 `# Chapter 1: 中文标题`，技能卡正文标题统一为 `## Rules`；正文、description 值和评审理由继续使用中文。

## 独立 judge

保留自 [zengwanyi/optimize-skill](https://github.com/zengwanyi/optimize-skill) 的 `judge_example.py`、`judge_chinese.py`、`judge_rural_first10.py` 文件名与盲评、位置互换、引文校验和汇总逻辑。评审 API 使用本项目 `config/model.py` 的 `EVALUATE["model"]`，密钥和地址复用对应的 DeepSeek/OpenAI 配置；不需要另配环境变量密钥。

使用本项目改写稿时，可直接将两组 scripts 目录和共同大纲交给通用 judge：

```bash
python scripts/judge_example.py --before output/empty/scripts --after output/trained/scripts \
  --outline data/example/story.md --run runs/judge-example --first 1 --last 20
```

`--prepare-only` 只冻结输入和匿名映射，不调用模型。评审结果、原始文本回复和汇总保存在所选 `--run` 内；来源文件保持不变，输入改变时拒绝混用缓存。judge 不会在训练结束后自动启动。

`judge_chinese.py` 保留对方三次重复、每次五集的中文迁移测试目录约定；`judge_rural_first10.py --run <目录>` 保留对方两部作品各十集的冻结输入及盲评键约定。普通目录改写结果使用上面的通用 judge，不需要恢复这些历史实验目录。

旧的中文章节标题缓存不会直接复用；遇到提示时使用 `diffuse --force` 重新生成 Chapter 格式的大纲。

统一重构提示词只保留 `forward.md` 和 `forward_no_skill.md`；旧 `_zh` 模板名称由读取器兼容映射，项目内没有重复文件。运行参数修改后在下一次启动时读取。历史输出的配置不匹配时，应使用新的运行编号或输出目录。
