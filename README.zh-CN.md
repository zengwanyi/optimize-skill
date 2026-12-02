<h1 align="center">optimize-skill</h1>

<p align="center">让你的智能体成为任何领域的真正专家。</p>

<p align="center">
  <a href="https://skilltraining-project.github.io/#method"><img src="docs/assets/teaser.gif" width="960" alt="22 秒的方法动画：人类剧本被压缩成大纲，剧本智能体据此重建，损失智能体找出差距，反向智能体把差距写成技能卡，结构分数随之上升。"></a>
</p>

<p align="center">
  <a href="https://skilltraining-project.github.io/">🌐 项目主页</a> ·
  <a href="https://skilltraining-project.github.io/assets/paper.pdf?v=473e0fa1818b">📄 PDF</a> ·
  <a href="https://arxiv.org/abs/2607.27557">📑 arXiv</a> ·
  <a href="#news">📰 新闻</a> ·
  <a href="#快速开始">🚀 快速开始</a> ·
  <a href="#论文实验结果">📊 实验结果</a> ·
  <a href="docs/guide.zh-CN.md">📖 使用指南</a> ·
  <a href="#引用">📝 引用</a>
</p>

<p align="center">
  <a href="https://arxiv.org/abs/2607.27557"><img src="https://img.shields.io/badge/arXiv-2607.27557-b31b1b?style=flat&logo=arxiv&logoColor=white" alt="arXiv 2607.27557"></a>
  <a href="https://github.com/skilltraining-project/skill-training/actions/workflows/test.yml"><img src="https://github.com/skilltraining-project/skill-training/actions/workflows/test.yml/badge.svg" alt="离线测试"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3e55a5?style=flat" alt="Python 3.10 及以上"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-PolyForm%20Noncommercial-3e55a5?style=flat" alt="PolyForm 非商业许可"></a>
  <a href="https://github.com/skilltraining-project/skill-training/stargazers"><img src="https://img.shields.io/github/stars/skilltraining-project/skill-training?style=flat&color=3e55a5" alt="GitHub 收藏数"></a>
</p>

<p align="center"><a href="README.md">English</a> · 简体中文</p>

**Skill Training 让智能体从人类已经完成的作品里学会专业手艺，模型权重全程不动。** 它先把专业剧本压缩成大纲，让智能体照着大纲重写，再把草稿和原稿之间的差距整理成可以直接阅读的技能。

- **不要标注，也不要奖励。** 人类作品本身就是老师。训练不需要新的人工标注、偏好数据或外部奖励模型。
- **技能看得懂、改得动。** 智能体学到的是一套简短的 Markdown 技能卡，每次更新都是一次 Git 提交，可以查看、回退和复用。
- **效果可测，还能迁移。** 在一批专业短剧作品上训练后，技能库在数百集没见过的作品上，六项写作指标全部提升；75 次盲评中赢下 49 次，也能帮助其他模型写得更好。

### 一条不同的路线

**微调要改模型，手写技能要靠专家。Skill Training 让智能体通过重建人类作品，自己写出技能。**

| 做法 | 能用于<br>闭源模型 | 不用<br>GPU 训练 | 看得懂<br>改得动 | 换模型<br>还能用 | 不用专家<br>手写技能 | 不需要<br>成败信号 | 从自己的<br>尝试中学 |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| 微调（SFT、LoRA） | ✗ | ✗ | ✗ | ✗ | ✓ | ✓ | ✗ |
| 专家手写技能 | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✗ |
| 从成功轨迹提炼技能 | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ |
| 从优秀样例总结规则 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ |
| **Skill Training（本文方法）** | **✓** | **✓** | **✓** | **✓** | **✓** | **✓** | **✓** |

<a id="news"></a>

## 新闻

- **2026-09-26** — 💻 **代码公开。** 参考实现已经开源，附带一个可以从头训练到尾的开放许可示例，见[快速开始](#快速开始)。
- **2026-07** — 📑 **论文挂上 arXiv。** 链接：[arXiv:2607.27557](https://arxiv.org/abs/2607.27557)。

## 项目介绍

专业作品里包含许多难以直接写成指令的经验。Skill Training 从已有的人类作品中学习这些经验。

做法很直接：先把专业剧本压缩成故事大纲，让智能体尝试重建剧本，再从它与原稿的差距中学习。训练得到的是一套外部**技能库**，由智能体写作前会阅读的 Markdown 文件组成。每次修改都保存在 Git 历史里，因此学到了什么、怎么改过，都可以查看、编辑和复用。

本仓库是论文 **Skill Training with Corruption and Reconstruction Loop** 的参考实现。

<p align="center">
  <a href="https://skilltraining-project.github.io/#method"><img src="docs/assets/framework.png" width="960" alt="把人类剧本压缩为大纲，借助技能库重建剧本，与原稿比较，再更新相关技能，形成循环。"></a>
</p>

| 环节 | 做什么 | 运行命令 |
| :--- | :--- | :--- |
| **加噪** | 保留故事大纲，去掉对白、动作和节奏等写作细节。 | [`python -m skilltrain diffuse`](skilltrain/workflows/s1_diffuse.py) |
| **重建** | 读取相关技能卡片，从大纲生成剧本。 | [`python -m skilltrain forward`](skilltrain/workflows/s2_forward.py) |
| **比较** | 对照生成稿与人类原稿，用文字指出差距。 | [`python -m skilltrain loss`](skilltrain/workflows/s3_loss.py) |
| **更新** | 根据反馈修改技能库。 | [`python -m skilltrain backward`](skilltrain/workflows/s4_backward.py) |

[`python -m skilltrain prepare`](skilltrain/workflows/s0_prepare_data.py) 负责准备数据；[`python -m skilltrain train`](skilltrain/workflows/s5_train.py) 串起训练循环、保存过程记录，并支持中断后继续运行。

## 论文实验结果

主实验用**一批专业短剧作品**训练，在**训练中未见过的作品的数百集**上评估 Claude Sonnet 4.6。论文的配对自助抽样分析表明，六项有明确优化方向的指标均较空技能库显著改善。

| 写作行为 | 空技能库 | 训练后技能库 | 人类原稿 |
| :--- | ---: | ---: | ---: |
| 每集不可拍摄的动作描述行数 ↓ | 1.2 | **0.2** | 0.4 |
| 每集刺激词数量 ↑ | 3.3 | **6.3** | 9.2 |
| 每千词剧情冲突数量 ↑ | 2.10 | **3.69** | 3.47 |
| 硬切结尾比例 ↑ | 34% | **67%** | 62% |
| 冷开场比例 ↑ | 52% | **74%** | 59% |
| 道具参与情节比例 ↑ | 46% | **58%** | 57% |

这些指标描述具体写作行为，不等同于整体质量。另一项盲评中，训练版在 **75 次判断中获胜 49 次**，空库版获胜 17 次，平局 9 次。评估包含 15 对剧集和五位读者，其中三位是外部短剧从业者，两位是论文作者。

### 随着训练，技能如何变化

在 174 次技能更新中，结构分数在第一轮训练快速提高，第三轮趋于稳定，接近 0.75。与此同时，技能库的更新从大量新增规则，逐渐转向修改已有规则。

<p align="center">
  <a href="https://skilltraining-project.github.io/#training"><img src="docs/assets/training-curve.png" width="960" alt="训练曲线：留出集上的结构分数随三轮训练提高，技能库逐渐从新增规则转向修改已有规则。"></a>
</p>

每个训练快照都在相同的 **同一批留出剧本**上评估，取自每部未见作品的开头几集。结构分数由四项标准化的结构指标取平均得到，空库分数为零。阴影表示 95% 自助抽样区间，虚线为人类原稿参照。

<details>
<summary><strong>跨模型迁移：一个模型学到的技能，也能帮助另一个模型</strong></summary>

Sonnet 学到的技能库也能改善 Kimi K2.6 和 Claude Opus 4.8。使用 Sonnet 的技能库时，Opus 在六项有方向指标中的五项上显著优于使用自己的技能库，硬切结尾是例外。这组实验中的技能库均用**五部作品**训练。

<p align="center">
  <img src="docs/assets/transfer.png" width="960" alt="Sonnet 4.6、Kimi K2.6 和 Opus 4.8 在空库、迁入 Sonnet 技能库和各自技能库下的实验结果。">
</p>

</details>

以上图表与数字来自[论文](https://skilltraining-project.github.io/assets/paper.pdf?v=473e0fa1818b)。本仓库提供精简的参考实现和一份开放许可示例，不包含论文使用的专有短剧语料。下面的示例用于跑通流程，不能单独复现论文的完整实验。

## 快速开始

### 1. 准备环境与模型 API

此本地版本支持**直接调用 DeepSeek / OpenAI API**，默认 DeepSeek，不再需要 Claude Code。论文结果仍是作者使用原模型得到的结果，不代表 DeepSeek 版本已复现相同指标。

需要 Python 3.10+、Git 和 DeepSeek API Key。框架仅使用 Python 标准库，不需要安装第三方 Python 包或 GPU。请在当前修改后的仓库根目录运行；本机应使用 Conda 的 `python`，系统 `python3` 版本过旧。

首次克隆后先复制配置示例，再填写本地密钥（`config/model_api.py` 不上传 Git）：

```bash
cp config/model_api.example.py config/model_api.py
```

编辑本地 `config/model_api.py`：

```python
DEEPSEEK_API_KEY = "你的 API Key"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-flash"
```

不用配置终端环境变量。所有阶段默认使用 `model="deepseek_flash"`；指定 `model="deepseek_v4_pro"` 即选择 Pro，命令行对应 `--model deepseek_v4_pro`。这两个名称直接映射到官方 API 型号。旧名称 `model="deepseek"` 仍可用，只有它读取 `DEEPSEEK_MODEL`。

OpenAI 的 Key 在 [API Keys 页面](https://platform.openai.com/api-keys) 创建，填入同文件的 `GPT_6_1_SOL_API_KEY`。使用 `model="GPT_6.1_sol"` 或命令行 `--model GPT_6.1_sol` 切换接口，详细配置见[OpenAI 接口说明](docs/guide.zh-CN.md#openai-接口)。

密钥不写入训练配置或日志。可在 [DeepSeek 平台](https://platform.deepseek.com/)创建密钥，接口格式见 [官方文档](https://api-docs.deepseek.com/)。离线测试无需填写真实密钥：

```bash
python -m unittest discover tests
```

从 PDF 提取文字需要 `pdftotext`（Poppler）；已有分集 TXT 时可以跳过 PDF 提取。技能快照的差异比较使用 diff。离线测试不调用模型，测试目录保留以避免批量删除。


运行参数统一编辑 [`config/model.py`](config/model.py)，密钥和接口地址仍填写在本地 `config/model_api.py`。`TRAIN` 控制训练的模型、thinking、max_tokens、steps、episodes_per_step、epochs、group_size 和 workers；`OUTLINE` 控制提纲，`REWRITE` 控制重构，`EVALUATE` 控制独立评估，`LOSS`/`BACKWARD` 控制单独执行的差异分析和技能更新。训练内部各阶段始终共用 `TRAIN` 的模型配置。

```python
TRAIN = {
    **DEFAULT, "max_tokens": 32768,
    "steps": 4, "episodes_per_step": 5, "epochs": 1,
    "group_size": 4, "workers": 4, "language": "zh",
    "forward_timeout": 2400, "loss_timeout": 1800, "backward_timeout": 5400,
}
OUTLINE = {
    **DEFAULT, "thinking": "disabled", "timeout": 1800, "retries": 2,
    "attempts": 6, "review": True, "workers": 8, "noise": "heavy",
}
```

显式命令行参数优先于配置文件默认值。配置会在调用前校验，训练、提纲、重构和评估的输出中保留公开参数；密钥不会写入这些记录。`max_tokens` 是单次回复上限，不是正文目标字数。`OPENAI` 管理 OpenAI 默认推理级别和预算；`thinking` 用于 DeepSeek。`EVALUATE` 保留原有评估默认模型，可在此切换。

重构提示词统一维护 `prompts/forward.md` 和 `prompts/forward_no_skill.md`，两者分别用于有技能和无技能对照。旧 `_zh` 文件已移出项目，历史模板名称仍可作为兼容别名读取。

### 2. 准备原稿并生成大纲

将文本分集到 `data/<文本名>/ep01.txt`，不再创建 `human/` 子目录。已有分集可以直接放入该目录；Word 原稿需先提取为 TXT。

```bash
python -m skilltrain prepare --text /path/to/example.txt --work data/example --episodes 20
python -m skilltrain diffuse --work data/example --noise heavy
```

省略 `--work` 时，`prepare` 默认使用 `data/<源文件名（不含扩展名）>/`。

### 3. 开始训练，查看学到的技能

```bash
python -m skilltrain train --work data/example \
  --run-id demo --steps 4 --episodes-per-step 5

git -C runs/demo/memory log --oneline
git -C runs/demo/memory show HEAD
```

使用相同参数重跑训练命令即可续跑。新实验请换一个 `--run-id`。所有模型环节按 `--model deepseek` 或 `--model GPT_6.1_sol` 选择接口；生成与更新阶段通过本地 Read、List、Write、Delete 和 Git 函数工具操作限定路径，不提供任意 Shell。旧分集、重试输出和快照会归档保留，不递归删除。

多作品训练、单独运行各环节、冻结技能库的对照实验，以及配置说明，都在**[使用指南](docs/guide.zh-CN.md)**里。

## 仓库结构

```text
optimize-skill/
├── config/model.py                模型选择、训练与各阶段运行参数
├── config/model_api.py            本地密钥和接口地址（不提交）
├── skilltrain/              训练包与共用工具
│   ├── __main__.py         统一命令入口
│   ├── workflows/          按顺序编号的流程实现
│   └── …                   智能体调用、数据、记忆与轨迹工具
├── prompts/                七份可编辑的任务与训练模板
├── tests/                  离线检查
├── data/                   原稿与按文本名分组的分集、大纲
├── docs/                   使用指南与论文图片
└── pyproject.toml          项目配置
```

最终累计技能库位于 `runs/<run-id>/memory/`；训练重构稿位于 `runs/<run-id>/epoch_XX/step_XX/<作品名>/scripts/epNN.txt`。训练结束后如需使用最终技能库重新改写，可运行 `forward` 并通过 `--out` 指定输出目录；剧本保存为 `<out>/scripts/epNN.txt`。judge 作为独立脚本按需运行。

每次训练的产物保存在 `runs/<run-id>/`：生成的剧本、文字反馈、智能体的文件读取记录，以及自带 Git 历史的技能库。每个技能更新小步都保留修改前后的技能库、文件差异和完成后的提交记录。

**训练产物是可以直接阅读的文字。** 技能按通用规则、写作技巧和题材规则分类。格式检查器会限制每张卡片的长度，并在提交前检查内容格式。详见[技能卡片格式与训练产物](docs/guide.zh-CN.md#技能库)。

## 引用

```bibtex
@misc{li2026skilltraining,
  title         = {Skill Training with Corruption and Reconstruction Loop},
  author        = {Li, Mo and Yin, Zixin and Wu, Qihao and Cao, Ting
                   and Liu, Yunxin and Shum, Heung-Yeung},
  year          = {2026},
  eprint        = {2607.27557},
  archivePrefix = {arXiv},
  primaryClass  = {cs.CL},
  url           = {https://arxiv.org/abs/2607.27557}
}
```

## 联系与许可

使用问题和缺陷反馈可以[提交 Issue](https://github.com/skilltraining-project/skill-training/issues)。研究交流请联系 **Mo Li**：[limo.research@gmail.com](mailto:limo.research@gmail.com)。

代码采用 **[PolyForm 非商业许可 1.0.0](LICENSE)**，研究、教学和个人使用均可免费使用。**如需商用，请联系作者** [limo.research@gmail.com](mailto:limo.research@gmail.com)。下载的示例剧本单独采用 [CC BY-SA 3.0 许可](data/README.md)，请保留对应署名。

## 相关工作

[NeurIPS 2026] [Learning to Commit](https://github.com/LearningToCommit/LearningToCommit) 从历史代码提交中学习项目特有的编程技能，同样不更新模型权重。

大纲标题格式统一为 `# Chapter 1: 中文标题`，技能卡正文标题统一为 `## Rules`；正文、description 值和评审理由继续使用中文。
