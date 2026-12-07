# 中文剧本 DeepSeek 训练代码

2026-12-03起，当前入口的大纲、剧本及其余角色提示词按[中文短剧提示词配置](prompt-settings.zh-CN.md)运行，并适配screenplay的number/text返回格式。下文导入清单与原始检查结果记录的是导入时状态，历史快照保持原样。

`training_deepseek/` 从本地剧本训练项目导入，保留全部 57 个 Python 源码文件及其原有目录结构，没有修改训练逻辑。它独立于仓库根目录的 `skilltrain/` 实现。

## 代码入口

| 位置 | 用途 |
| --- | --- |
| `training_deepseek/train_deepseek.py` | 四部剧本、五轮共享技能库训练和断点续跑 |
| `prompts/short_drama/` | 当前统一提示词；API适配在`api/`，`training_deepseek/prompts/`保留独立部署兼容副本 |
| `training_deepseek/skill_routing.py` | 技能卡检索和读取记录 |
| `training_deepseek/prepare_flash_comparison.py`、`build_combined_library.py` | 三组实验准备和四题材技能库合并 |
| `training_deepseek/run_flash_*.py` | Flash 大纲、事实校验及三组写作实验 |
| `training_deepseek/heldout_ab.py`、`*review*.py`、`*analysis*.py` | 留出集、盲评、揭盲与统计分析 |
| `training_deepseek/reports/skill_training_20261201/*.py` | 实验报告、图表及 PDF 生成 |
| `training_deepseek/checks/` | 训练适配器的离线检查 |
| `training_deepseek/upstream/skill-training-main/` | 适配器实际使用的原始上游源码、提示词及校验器 |
| `training_deepseek/versions/`、`runs/` 中的源码 | 历史实现、配置和训练时的源码快照 |

同时保留最终训练技能卡、实验冻结技能库、来源映射和离线检查所需的库快照。`SOURCE_MANIFEST.json` 记录导入文件及原始 SHA256，便于核对源码是否完整。

此目录的 Git 属性禁止自动转换换行符，以保留源码和冻结文件的原始字节及校验值。

## 环境与运行

训练和离线检查只使用 Python 标准库，建议 Python 3.10 及以上，并安装 Git。绘图和报告脚本另需 `matplotlib`、`numpy`、`PyMuPDF`、`Pillow`；PDF 导出还依赖 Pandoc 和 XeLaTeX。部分历史报告脚本保留了原机的字体、工具和截图绝对路径，运行前需要按本机环境调整。

训练脚本从 `training_deepseek/` 的上一级，也就是仓库根目录，读取原稿和原始上游 ZIP。请将四份原稿按 `manifest.json` 中的文件名放到仓库根目录，并提供原实验使用的 `skill-training-main.zip`。三组实验还需要其脚本 `WORKS`、`ARCHIVES` 中列出的测试原稿及三个原始技能库 ZIP。

PowerShell 示例：

```powershell
$env:DEEPSEEK_API_KEY = '<你的 DeepSeek API 密钥>'
cd training_deepseek
python -X utf8 train_deepseek.py prepare
python -X utf8 train_deepseek.py diffuse
python -X utf8 train_deepseek.py train
python -X utf8 train_deepseek.py verify
```

`diffuse`、`train` 和 `smoke` 会调用模型并产生费用。Flash 实验读取进程环境变量 `EVAL_API_KEY`，默认模型、服务地址及参数保持导入时的设置，使用前请自行确认服务可用性。历史配置用于追溯原实验；更改模型、提示词或原稿时需要新建运行目录，不能复用原运行配置。

密钥通过进程环境变量提供。原实现保留了读取本地 `20261120.txt` 的兼容逻辑，该文件不上传。

## 离线检查

在仓库根目录运行：

```powershell
python -X utf8 -m unittest discover -s training_deepseek/checks -p 'test_*.py'
python -X utf8 -m unittest discover -s tests
```

适配器的 55 项检查中，`test_original_test_sources_have_ten_episodes` 需要仓库根目录存在 `家的真谛_1-10集_S本_20260917-143416.docx` 和 `东北婆婆，笑护全家_1-10集_S本_20260930-211226.docx`。其余检查使用模拟请求或随代码保留的技能库，不调用付费模型。

本次导入在 Windows、Python 3.11 下使用本地原稿验证，适配器 55 项检查全部通过。原仓库根目录的检查运行 76 项，其中 3 项在 Windows 下报错：两个测试依赖 Unix 的 `fcntl`，一个测试假定路径分隔符为 `/`。这些问题位于原有代码，本次导入没有修改它们。

## 本次导入范围

本次上传源码、提示词、配置、历史源码快照和技能库。原始剧本、分集正文、调用请求与回复、生成剧本、完整运行记录、盲评分组映射、密钥和嵌套 Git 历史留在本地。报告生成脚本需要对应的本地实验产物才能重新生成完整报告。
