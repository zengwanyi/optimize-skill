# 当前使用的中文短剧提示词

这里是新运行统一读取的提示词目录。修改当前提示词请编辑这里。

| 文件 | 用途 |
|---|---|
| `diffuse_heavy.md` | 固定的大纲提示词：第三组 heavy 中文适配版加通用事实约束，与已确认的 facts_v1 一致 |
| `diffuse_light.md` | 轻度加噪备选，主入口通过 `--noise light` 选择 |
| `screenplay.md` | 用户提供的剧本生成规范，原文件字节保持不变 |
| `forward.md`、`writer_context_ZH.md` | 技能检索、冻结大纲、闭卷写作及输出协议 |
| `loss.md` | 对照原稿与重构稿 |
| `reduce.md` | 归并比较结果 |
| `backward.md`、`memory_policy.md` | 更新技能及技能卡规则 |
| `update_ZH.md` | 同一更新方法的纯 API 版本 |
| `api/*.txt` | 训练执行器使用的完整接口适配模板 |
| `prompt_set.json` | 角色、来源和校验值记录；不负责动态选择提示词 |

大纲和剧本在主流程与 API 适配目录中各有一个入口文件，它们分别保持字节一致。API 的其他模板保留执行器要求的 JSON 字段，同时使用中文翻译的方法与短剧格式。

当前大纲及用户提供的screenplay均在`prompt_set.json`中记录校验值。原方法的上游源码保留在`../../training_deepseek/upstream/skill-training-main/`。

`../../training_deepseek/prompts/`保留执行器仍需使用的接口副本。当前仓库中的主运行入口读取本目录；单独导出training_deepseek时使用其本地副本。修改后在仓库根目录执行：

```powershell
python scripts/sync_short_drama_prompts.py --write
python scripts/sync_short_drama_prompts.py
```

旧对照实验、淘汰的提示词和重复翻译稿已清理。奶奶剧本当前选定的大纲保存在`../../runs/current_nainai/大纲.md`。新实验需要新的运行目录。详细说明见 [提示词配置](../../docs/prompt-settings.zh-CN.md)。
