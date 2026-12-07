# 当前中文短剧提示词

当前版本统一放在 **`prompts/short_drama/`**。日常查看、修改提示词使用这个目录；`prompt_set.json`记录角色、来源与摘要，实际入口按固定文件读取，不通过修改JSON动态切换。

| 角色 | 本目录中的文件 | 约定 |
|---|---|---|
| 提取大纲 | `diffuse_heavy.md` | 已确认的heavy事实约束版；保留原heavy要求及新增通用事实约束，校验值见prompt_set.json |
| 剧本规范 | `screenplay.md` | 用户提供的screenplay原文件，字节不变；JSON使用episodes中的number/text |
| 重构上下文 | `forward.md`、`writer_context_ZH.md` | 原方法的技能检索与闭卷边界，剧本格式由screenplay统一规定 |
| 对照原稿 | `loss.md` | 原loss提示词的中文翻译；比较具体技法，剧情约束和资料问题单列 |
| 归并反馈 | `reduce.md` | 原reduce提示词的中文翻译；区分通用、题材、单故事现象 |
| 更新技能 | `backward.md`、`memory_policy.md` | 原优化流程及技能卡约束的中文翻译 |
| 纯API更新 | `update_ZH.md` | 同一优化逻辑；模型返回JSON方案，由调用方检查、写文件和提交 |
| API适配 | `api/*.txt` | 中文方法及执行器所需JSON协议；大纲与剧本分别与上面的文件字节一致 |

原方法的上游源码保存在`training_deepseek/upstream/skill-training-main/`。旧对比版本和重复翻译稿已清理；机器协议所需的目录名、description字段与`## Rules`保持原样。主入口可通过`--noise light`选择仍受支持的light模式。

## 入口与兼容

- `python -m skilltrain`默认读取`prompts/short_drama/`。
- `scripts/prepare_rural.py`使用当前大纲；`scripts/train_rural.py`从`api/`冻结新运行的模板。
- `training_deepseek/train_deepseek.py`在本仓库读取同一个`api/`；独立导出training_deepseek时回退到其本地`prompts/`。
- 新建的对比实验与中文训练冻结整个提示词目录，避免只复制forward后丢失screenplay、上下文或路由模板。原有实验使用原快照，不覆盖旧配置。
- 写作响应使用`number/text`；读取器同时兼容历史`episode/script`。新输出以`第X集`开头，旧对比运行继续使用其原来的`EP n`格式。
- Windows使用本地文件锁，其他平台使用flock；进程退出或文件关闭时释放锁。

默认forward使用JSON重构，由调用方分集保存。只提供冻结大纲、选中技能卡和本轮自身输出；场次、出场人物、动作行、VO/OS、字幕、音效、闪回及转场遵守screenplay规范。

`training_deepseek/prompts/*.txt`保留执行器仍需使用的接口副本。其余旧路径副本已经删除；日常只修改`prompts/short_drama/`。更新并检查API适配与执行器副本：

```powershell
python scripts/sync_short_drama_prompts.py --write
python scripts/sync_short_drama_prompts.py
```

新提示词使用新运行目录；旧大纲缓存需要显式重新生成，例如：

```powershell
python -m skilltrain diffuse --work data/作品目录 --noise heavy --force
python scripts/train_rural.py --run-id 新运行编号
```

## 本地检查

```powershell
python -X utf8 -m unittest discover -s tests
python -X utf8 -m unittest discover -s training_deepseek/checks -p 'test_*.py'
git diff --check
```

私有原稿不随仓库分发。需要运行两部留出原稿的实文件检查时，先指定它们所在的目录：

```powershell
$env:SKILLTRAIN_SCREENPLAY_DIR = 'D:\Desktop\剧本'
python -X utf8 -m unittest discover -s training_deepseek/checks -p 'test_*.py'
```

未提供私有原稿时，该实文件检查会明确显示跳过；合成输入的DOCX提取、集号顺序及其他离线测试仍运行。本次配置与兼容修复不启动付费生成或新训练。
