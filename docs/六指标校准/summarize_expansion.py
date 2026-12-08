"""Report expansion and pooled results, with episode and work resampling."""
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean


def load(folder, expected):
    rows = json.loads((folder / "manifest.json").read_text())
    groups = {"M": {}, "O": {}}
    assert len(rows) == expected * 2
    for index, row in enumerate(rows, 1):
        record = json.loads((folder / f"{index:03}.json").read_text())
        key = row["title"], row["episode"]
        assert key == (record["title"], record["episode"])
        assert record["source_sha256"] == row["sha256"]
        assert key not in groups[row["arm"]]
        groups[row["arm"]][key] = record
    assert len(groups["M"]) == expected and groups["M"].keys() == groups["O"].keys()
    return groups


def rate(record, key):
    return {"yes": 1, "no": 0, "na": None}[record["judge"][key]["verdict"]]


metrics = [
    ("不可拍摄动作行／集", lambda r: len(r["unfilmable"]), False),
    ("刺激表达／集", lambda r: sum(len(h[1]) for h in r["stimulus"]), False),
    ("冲突／千词", lambda r: 1000 * len(r["judge"]["conflicts"]) / r["words"], False),
    ("硬切结尾率", lambda r: rate(r, "hard_cut"), True),
    ("开场冲突率", lambda r: rate(r, "cold_open"), True),
    ("道具使用率", lambda r: rate(r, "prop"), True),
]


def percentile(estimates, scale):
    if not estimates:
        return "—"
    estimates.sort()
    return f"[{scale * estimates[249]:+.3f}, {scale * estimates[9750]:+.3f}]"


def table(groups):
    lines = [
        "| 指标 | 开源组 | 训练组 | 配对差 | 逐集 95% 区间 | 按作品 95% 区间 | 有效配对 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, measure, binary in metrics:
        values = {a: {k: measure(r) for k, r in g.items()} for a, g in groups.items()}
        valid = [[v for v in values[a].values() if v is not None] for a in ("O", "M")]
        per_work = defaultdict(list)
        for key in sorted(groups["M"]):
            m, o = (values[a][key] for a in ("M", "O"))
            if m is not None and o is not None:
                per_work[key[0]].append(m-o)
        episodes = [d for values in per_work.values() for d in values]
        works = [(sum(v), len(v)) for v in per_work.values()]
        rng = random.Random(20261207)
        episode_estimates = []
        work_estimates = []
        for _ in range(10000 if episodes else 0):
            episode_estimates.append(mean(rng.choices(episodes, k=len(episodes))))
            draw = rng.choices(works, k=len(works))
            work_estimates.append(sum(v for v, _ in draw) / sum(n for _, n in draw))
        scale = 100 if binary else 1
        groups_display = [f"{mean(v):.1%} ({sum(v)}/{len(v)})" if binary and v
                          else f"{mean(v):.3f}" if v else "—" for v in valid]
        label = name + ("（差值单位为百分点）" if binary else "")
        delta = f"{scale * mean(episodes):+.3f}" if episodes else "—"
        lines.append(f"| {label} | {' | '.join(groups_display)} | {delta} | "
                     f"{percentile(episode_estimates, scale)} | {percentile(work_estimates, scale)} | {len(episodes)} |")
    return lines


if __name__ == "__main__":
    root = Path("runs/table2_expansion/scores")
    new = load(root, 100)
    old = load(Path("runs/table2_scores"), 50)
    assert old["M"].keys().isdisjoint(new["M"])
    combined = {a: old[a] | new[a] for a in ("M", "O")}
    lines = [
        "# 扩样六指标对比", "",
        "配对差为训练组减开源组。比率先按各组的有效集计算。配对差仅纳入两组均有效的同集。",
        "区间均重抽 10,000 次。逐集区间重抽配对集，按作品区间重抽整部作品并保留其内部的同集配对。", "",
        "## 新增 10 部 · 100 对", "", *table(new), "",
        "## 合并 15 部 · 150 对", "", *table(combined), "",
        "沿用冻结的刺激表达与动作行计数口径。动作行词表存在已知漏检。"
    ]
    (root / "扩样六指标结果.md").write_text("\n".join(lines) + "\n")
