import argparse
import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path
import jieba
from config import model_api
from skilltrain import agent

base = Path(__file__).resolve().parent
words = json.loads((base / "词表.json").read_text())
def pattern(entries):
    return re.compile("|".join(map(re.escape, sorted(entries, key=lambda x: (-len(x), x)))))
mental = pattern(words["不可拍摄心理描述"])
stimulus = pattern([w for k, v in words.items() if k != "不可拍摄心理描述" for w in v])
def classify(s):
    s = s.strip()
    if not s or re.match(r"^(?:#|EP\s*\d|第[零一二三四五六七八九十百\d]+集|\d+[-－—]\d+|出场人物[:：]|人物[:：]|镜头语言[:：]|.{1,4}段[:：]|【)", s):
        return None
    if s.startswith("▲"):
        return "动作",s[1:].strip()
    speaker, sep, body = s.partition("：")
    if sep and len(speaker)<32:
        return "对白",body
    return "动作",s

assert classify('▲ 她心想明天再来。')[0] == classify('她推开门。')[0] == '动作'
assert classify('小林：我意识到了。')[0]=='对白' and classify('## EP001-SC001 内 · 家') is None
assert mental.findall(classify('▲ 她心想明天再来。')[1]) == ['心想']
assert classify('小林：她心想明天再来。')[0] == '对白'
assert not mental.search(classify('▲ 她推门离开。')[1])
assert stimulus.findall('啪的一声，啪') == ['啪的一声','啪']

def merge_stimulus(bodies, annotations):
    by_line = {}
    for item in annotations:
        number, quote = item["line"], item["quote"]
        body = bodies.get(number, "")
        matches = list(re.finditer(re.escape(quote), body)) if quote else []
        if len(matches) != 1 or not item["reason"].strip():
            raise ValueError("语境引文须唯一匹配正文并附依据")
        if item["category"] not in {"idiom_exclusion", "humiliation", "threat"}:
            raise ValueError("未知语境类别")
        by_line.setdefault(number, []).append((item["category"], matches[0].span()))

    hits = []
    for number, body in bodies.items():
        labels = by_line.get(number, [])
        excluded = [m.span() for m in re.finditer(r"打死(?:也|都)不", body)]
        excluded.extend(span for kind, span in labels if kind == "idiom_exclusion")
        spans = [span for kind, span in labels if kind in {"humiliation", "threat"}]
        for match in stimulus.finditer(body):
            if not any(a <= match.start() and match.end() <= b for a, b in excluded):
                spans.append(match.span())
        merged = []
        for start, end in sorted(spans):
            if merged and start < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        if merged:
            hits.append([number, [body[a:b] for a, b in merged], body])
    return hits


def run(title,n):
    path=Path("data/rural/works")/title/"human"/f"ep{n:02}.txt"
    return evaluate(path, base/f"{title}-{n}.v6.json", title, n, api)

def evaluate(path, archive, title, n, api):
    lines={}; bodies={}; flags=[]; count=0
    for i,s in enumerate(path.read_text().splitlines(),1):
        parsed=classify(s)
        if parsed is None: continue
        kind,body=parsed
        lines[i]=s.strip()
        bodies[i]=body
        count+=sum(bool(re.search(r'\w',w)) for w in jieba.cut(body,HMM=False))
        if kind=='动作' and mental.search(body): flags.append([i,mental.findall(body),s])
    prompt=(base/'匿名评委.md').read_text()+'\n'+'\n'.join(f'{i} {s}' for i,s in lines.items())
    if archive.exists():
        cached=json.loads(archive.read_text())
        if cached["source_sha256"]==hashlib.sha256(path.read_bytes()).hexdigest() and cached["source"]==str(path):return cached
    prompt += "\n校验要求：引文逐字复制原文且带正确行号。语境引文在该行动作或对白正文中须精确且只出现一次。冲突证据行必须在起止行内。只输出 JSON。"
    with model_api.use_model_api(api):
        raw=agent.run_text(prompt,model='deepseek_flash',min_chars=10)
    archive.with_suffix(".raw").write_text(raw)
    parsed=json.loads(re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$','',raw.strip()))
    for key in ['hard_cut','cold_open','prop']:
        assert parsed[key]['verdict'] in ('yes','no','na')
    for item in [*parsed['conflicts'],parsed['hard_cut'],parsed['cold_open'],parsed['prop']]:
        q = item["quote"]
        if q and q not in lines.get(item["line"], ""):
            matches = [i for i, text in lines.items() if q in text]
            if len(matches) == 1:
                item["line"] = matches[0]
        assert q and q in lines.get(item["line"], ""), ("证据引文无法定位", title, n)
    for event in parsed["conflicts"]:
        start, end = event["start_line"], event["end_line"]
        assert start in lines and end in lines and start <= event["line"] <= end
        assert event["goal"].strip() and event["distinction"].strip()
    hits = merge_stimulus(bodies, parsed["stimulus_context"])
    record=dict(title=title,episode=n,source=str(path),source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),words=count,unfilmable=flags,stimulus=hits,judge=parsed)
    archive.write_text(json.dumps(record,ensure_ascii=False,indent=2));return record

if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    import random

    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--expansion", action="store_true")
    args = parser.parse_args()
    freeze = json.loads((base / "评分口径冻结.json").read_text())
    for name, digest in freeze["files"].items():
        assert hashlib.sha256((base / name).read_bytes()).hexdigest() == digest, name
    assert jieba.__version__ == freeze["jieba_version"]
    assert hashlib.sha256((Path(jieba.__file__).parent / "dict.txt").read_bytes()).hexdigest() == freeze["dictionary_sha256"]
    root = Path("runs/table2_expansion/scripts" if args.expansion else "runs/table2_scripts")
    expected_pairs = 100 if args.expansion else 50
    rows = json.loads((root / "manifest.json").read_text())
    pairs = {(r["title"], r["episode"]) for r in rows}
    assert len(rows) == 2 * expected_pairs and len(pairs) == expected_pairs
    assert {(r["arm"],r["title"],r["episode"]) for r in rows} == {(a,t,n) for t,n in pairs for a in ("M","O")}
    for row in rows:
        assert hashlib.sha256((root / row["path"]).read_bytes()).hexdigest() == row["sha256"]
    if args.check:
        print(f"{len(rows)} scripts and frozen inputs verified")
        raise SystemExit
    random.Random(20261207).shuffle(rows)
    output = root.parent / ("scores" if args.expansion else "table2_scores")
    output.mkdir(exist_ok=True)
    model_api.DEEPSEEK_BASE_URL = "https://api.moyi-api.com/v1"
    model_api.DEEPSEEK_API_KEY = Path(".secrets/moyi.key").read_text().strip()
    api = replace(model_api.get_model_api("deepseek_flash"), thinking="disabled",temperature=0)

    def assess(task):
        index, row = task
        return evaluate(root / row["path"], output / f"{index:03}.json", row["title"], row["episode"], api)

    errors = []
    with ThreadPoolExecutor(max_workers=8 if args.expansion else 4) as executor:
        from concurrent.futures import as_completed
        jobs = {executor.submit(assess, (i, row)): i for i, row in enumerate(rows, 1)}
        for job in as_completed(jobs):
            try:
                job.result()
            except (ValueError, KeyError, AssertionError, agent.AgentError) as exc:
                errors.append(jobs[job])
                print(f"评分 {jobs[job]} 待复核 ({type(exc).__name__})", flush=True)
    if errors:
        raise SystemExit(f"{len(errors)} 份待完成")
    (output / "manifest.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
