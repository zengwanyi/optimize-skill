{{screenplay_spec}}

## 本次重构任务

本次共 {{episode_count}} 集，覆盖第 {{episode_range}} 集。每章对应一集，不合并章节或挪用其他集的事件。补回大纲删掉的对白、动作和节奏决策，把故事写成正在发生的戏。

## 技能库与检索

技能库位置：`{{pool_dir}}/`。以下只列条目的路径和description，正文须在选中后读取。
每次读取全部 `00_general_rules/`；其余两个目录只选当前故事真正需要的条目，全部读取或一条不读都不能代替适用性判断。空库时独立创作。

{{memory_headers}}

## 输入边界与交稿

这是闭卷（closed-book）重构，只能使用提供的大纲、实际载入技能卡和本轮自身剧本，不得寻找或读取人类原稿及差异报告。
全剧冻结大纲位置 `{{story_path}}` 只供核对连续性，不得提前使用后集事件和秘密。
调用方将按下列路径保存各集text，路径不属于剧本正文：

{{output_paths}}

回复严格使用screenplay规范的JSON：episodes中每项包含number和text；实际文件由调用方保存。不要把路径、运行记录、说明或JSON再写入text。

## 第 {{episode_range}} 集大纲

{{chapters}}
