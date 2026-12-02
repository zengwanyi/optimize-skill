# 中文剧本技能优化

从剧本生成提纲，用多部剧本共同更新一个 Markdown 技能库，再应用技能重构剧本，并用模型进行 AB 盲评。训练更新的是技能卡，不修改大模型权重。

## 配置

首次使用，将 `config/model_api.example.py` 复制为 `config/model_api.py`，填写 API 密钥和接口地址。已有本地配置可继续使用。

直接编辑 [config/model.py](config/model.py) 控制运行参数，无需配置终端环境变量：

| 配置 | 用途 |
|---|---|
| `TRAIN` | 训练模型、thinking、输出上限、steps、每步集数、epochs、分组和并发数 |
| `OUTLINE` | 提纲模型、thinking、输出上限、超时和重试 |
| `REWRITE` | 独立重构的模型、输出上限、超时和重试 |
| `EVALUATE` | 独立评估模型、输出上限、超时和重试 |
| `OPENAI` | OpenAI 默认推理级别和预算 |

提示词名称统一在 `config/model.py` 的 `PROMPTS` 中选择，填写 `prompts/` 下不带 `.md` 的文件名。包括提纲、有技能/无技能重构、差异分析、反馈合并、技能更新、技能格式约束和 AB 评估。正文在对应 Markdown 文件中修改；替换模板时保留原有变量与输出结构。运行记录保存选中模板的名称和内容摘要。

提纲默认使用 DeepSeek Flash，关闭 thinking；训练默认使用 Flash，开启 thinking。显式命令行参数覆盖对应默认值。运行结果保存公开配置，不保存密钥。

## 主要流程

原稿按集放在 `data/作品名/ep01.txt`、`ep02.txt` 等文件中，然后生成提纲：

```bash
python -m skilltrain outline --work data/作品名
```

每集按顺序读取本集原稿、上一集原稿与上一集结束时的事实表，使用 `prompts/diffuse_fact.md`；不再调用模型核查提示词。事实表压缩由提示词要求模型完成：事实与未解问题合计目标5—8条、最多10条，每条40字内。提纲正文最多300字，与事实表、历史变更一起保存在 `output/dagang/作品名_new/`。整部完成后导出 `data/作品名/story.md`，供训练和重构读取。事实表及原稿不交给重构模型。

多部作品共同训练一个技能库：

```bash
python -m skilltrain train --work data/作品甲 --work data/作品乙 \
  --work data/作品丙 --work data/作品丁 --require-all-works
```

默认每部20集、每步5集、4步、1个 epoch；每步合并4部剧的反馈，再更新共享技能库。调整集数时同步修改 `config/model.py`。当前实现只处理完整的每步集数区间，尾部不足一整步时需单独处理。训练完成后，技能库位于 `runs/<运行编号>/memory/`。

用最终技能库重构作品：

```bash
python -m skilltrain forward --work data/作品名 --pool runs/运行编号/memory \
  --out output/作品名 --first 1 --last 20
```

使用 `--no-skill` 代替 `--pool` 可生成无技能对照。剧本写入输出目录的 `scripts/`，提示词和调用记录保存在同一输出目录。

AB 盲评：

```bash
python -m skilltrain evaluate --before output/无技能/scripts \
  --after output/有技能/scripts --outline data/作品名/story.md \
  --run output/作品名/evaluate --first 1 --last 20
```

评估会冻结匿名输入、交换 A/B 顺序、核对评分与原文引证，并保存逐集结果和汇总。评估需单独启动。

## 项目结构

```text
config/                 运行配置、密钥模板与本地接口配置
prompts/                当前流程实际使用的提示词
skilltrain/             API 调用、数据管理、技能管理和工作流
  workflows/            整理数据、提纲、重构及训练内部步骤
  evaluate.py           通用 AB 盲评
tests/                  离线回归检查
docs/guide.md           使用说明
data/、test/            本地剧本（不上传）
output/、runs/          本地结果与技能库（不上传）
```

重构提示词只有 `forward.md` 与 `forward_no_skill.md`，分别用于有技能和无技能场景。差异分析、反馈归并和技能更新仍是训练内部必需步骤。

Python 3.10+，核心流程只用标准库。PDF 提取文字时另外需要 Poppler 的 `pdftotext`。在本机使用 Conda 的 `python`。

```bash
python -m unittest discover -s tests
```

测试不调用真实模型。更多参数见 `python -m skilltrain <命令> --help` 和[使用说明](docs/guide.md)。项目沿用 [Skill Training](https://github.com/skilltraining-project/skill-training) 的方法，许可见 [LICENSE](LICENSE)。
