"""Aggregate the frozen Table 2 comparison by paired episodes."""
import json
import random
from pathlib import Path
from statistics import mean

root = Path("runs/table2_scores")
manifest = json.loads((root / "manifest.json").read_text())
groups = {"M": {}, "O": {}}
for number, row in enumerate(manifest, 1):
    item = json.loads((root / f"{number:03}.json").read_text())
    key = row["title"], row["episode"]
    assert key == (item["title"], item["episode"]) and row["sha256"] == item["source_sha256"]
    assert key not in groups[row["arm"]]
    groups[row["arm"]][key] = item
assert len(groups["M"]) == len(groups["O"]) == 50 and groups["M"].keys() == groups["O"].keys()


def rate(item, key):
    return {"yes": 1, "no": 0, "na": None}[item["judge"][key]["verdict"]]


metrics = [
    ("不可拍摄动作行／集 ↓", lambda r: len(r["unfilmable"]), False),
    ("刺激表达／集 ↑", lambda r: sum(len(h[1]) for h in r["stimulus"]), False),
    ("冲突／千词 ↑", lambda r: 1000 * len(r["judge"]["conflicts"]) / r["words"], False),
    ("硬切结尾率 ↑", lambda r: rate(r, "hard_cut"), True),
    ("开场冲突率 ↑", lambda r: rate(r, "cold_open"), True),
    ("道具使用率 ↑", lambda r: rate(r, "prop"), True),
]
rng = random.Random(20261207)
lines = [
    "# Table 2 六指标正式对比", "",
    "5 部作品各前 10 集，共 50 对。配对差为训练 memory 减开源 skill。",
    "组内比率按各组有效集计算，配对差仅纳入两组均有效的同集记录。区间采用 10,000 次逐集配对 bootstrap。", "",
    "| 指标 | 开源 skill | 训练 memory | 配对差 | 95% 区间 | 有效配对 |",
    "|---|---:|---:|---:|---:|---:|",
]
stats = []
for label, measure, binary in metrics:
    values = {arm: {key: measure(row) for key, row in group.items()} for arm, group in groups.items()}
    valid = {arm: [v for v in entries.values() if v is not None] for arm, entries in values.items()}
    differences = [values["M"][k] - values["O"][k] for k in sorted(groups["M"])
                   if values["M"][k] is not None and values["O"][k] is not None]
    sample = sorted(mean(rng.choices(differences, k=len(differences))) for _ in range(10000)) if differences else []
    interval = [sample[249], sample[9750]] if sample else []
    groups_display = [
        (f"{sum(valid[a])}/{len(valid[a])} ({mean(valid[a]):.1%})" if binary else f"{mean(valid[a]):.3f}")
        if valid[a] else "—" for a in ("O", "M")
    ]
    scale = 100 if binary else 1
    suffix = " pp" if binary else ""
    delta = f"{mean(differences)*scale:+.3f}{suffix}" if differences else "—"
    ci = f"[{interval[0]*scale:+.3f}, {interval[1]*scale:+.3f}]{suffix}" if interval else "—"
    lines.append(f"| {label} | {' | '.join(groups_display)} | {delta} | {ci} | {len(differences)} |")
    stats.append(dict(metric=label, groups={a: dict(mean=mean(v) if v else None, valid=len(v), na=50-len(v))
                                            for a, v in valid.items()}, paired=len(differences),
                      difference=mean(differences) if differences else None, interval=interval))
lines.extend(["", "刺激表达采用词表和语境评委合并计数。动作行沿用冻结词表，抽查已发现真实漏项。逐集区间没有针对同一作品内多集相关性调整。"])
(root / "六指标结果.md").write_text("\n".join(lines) + "\n")
(root / "summary.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n")
