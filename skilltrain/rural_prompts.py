"""Adapters for the Chinese rural training prompts and their output formats."""

import json
import re
from pathlib import Path

from skilltrain import memory, prompts
from skilltrain.agent import AgentError, run_text as agent_text

NAMES = (
    "outline", "reconstruct", "compare", "compare_batch", "reduce_work",
    "reduce_batch", "route", "route_ids_v3", "update",
    "writer_context",
)


def enabled():
    return (prompts.PROMPT_DIR / "reconstruct.txt").is_file()


def render(name, *, prompt_dir=None, **inputs):
    folder = prompt_dir if prompt_dir is not None else prompts.PROMPT_DIR
    source = folder / f"{name}.txt"
    if name == "reconstruct" and not source.is_file() and (folder / "screenplay.md").is_file():
        source = folder / "screenplay.md"
    if not source.is_file():
        source = folder / "api" / f"{name}.txt"
    if not source.is_file():
        source = prompts.DEFAULT_PROMPT_DIR / "api" / f"{name}.txt"
    template = source.read_text(encoding="utf-8")
    standalone_outline = name == "outline" and "{{screenplay}}" in template
    values = dict(inputs)
    if "episode" in values:
        values.setdefault("episode_number", values["episode"])
    missing = set(prompts._SLOT.findall(template)) - set(values)
    if missing:
        raise KeyError(f"{source} needs {sorted(missing)}")
    template = prompts._SLOT.sub(lambda match: str(values[match[1]]), template)
    if name == "reconstruct":
        choices = (folder / "writer_context.txt", folder / "writer_context_ZH.md")
        context = next((path for path in choices if path.is_file()), None)
        if context:
            template += "\n\n" + context.read_text(encoding="utf-8")
    if standalone_outline:
        return template.rstrip() + "\n"
    return template.rstrip() + "\n\n输入数据（JSON）\n" + json.dumps(inputs, ensure_ascii=False)


def run_text(prompt, **options):
    return agent_text(prompt, allow_tools=False, **options)


def ask_json(prompt, *, model, timeout, validate, retries=2):
    for _ in range(retries + 1):
        try:
            response = run_text(prompt, model=model, timeout=timeout, min_chars=2)
            return validate(json.loads(response))
        except (AgentError, ValueError, TypeError, KeyError) as error:
            last_error = error
    raise AgentError(f"中文模板响应校验失败：{last_error}")


def episodes(response, first, last):
    rows = response["episodes"]
    if not isinstance(rows, list) or [row["episode"] for row in rows] != list(range(first, last + 1)):
        raise ValueError("返回集号与请求不一致")
    return rows


def screenplay_episodes(response, first, last):
    """Accept the supplied screenplay contract and old saved writer responses."""
    rows = response["episodes"]
    if not isinstance(rows, list):
        raise ValueError("episodes须为数组")
    normalized = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("每集须为对象")
        if "number" in row or "text" in row:
            number, text = row["number"], row["text"]
            if "episode" in row or "script" in row:
                raise ValueError("不能混用两套剧本字段")
        else:
            number, text = row["episode"], row["script"]
        if type(number) is not int or not isinstance(text, str) or not text.strip():
            raise ValueError("集号须为整数，剧本正文不能为空")
        if not re.match(rf"^第\s*0*{number}\s*集(?:\s|$)", text.strip()):
            raise ValueError("剧本须以对应的第X集开头")
        normalized.append({"episode": number, "script": text})
    if [row["episode"] for row in normalized] != list(range(first, last + 1)):
        raise ValueError("返回集号与请求不一致")
    return normalized


def forward(*, pool, story_path, out_dir, wanted, first, last, model, timeout, retries,
            prompt_dir=None):
    from skilltrain.dataset import chapters_from

    current = chapters_from(story_path, first, last)
    cards = {p.relative_to(pool).as_posix(): p for p in memory.entries(pool)}
    catalog = [
        {"id": f"SC-{index:04d}", "path": path,
         "description": memory.parse_entry(card.read_text(encoding="utf-8"))[0]["description"],
         "mandatory": path.startswith("00_general_rules/")}
        for index, (path, card) in enumerate(cards.items(), 1)
    ]
    # The single-episode route returns paths. The batch route returns catalog IDs.
    route_name, field, key = ("route", "selected", "path") if first == last else (
        "route_ids_v3", "selected_ids", "id")
    lookup = {entry[key]: entry["path"] for entry in catalog}

    def select(response):
        values = response[field]
        if not isinstance(values, list) or any(value not in lookup for value in values):
            raise ValueError("检索结果包含未知技能卡")
        return {lookup[value] for value in values}

    selected = ask_json(render(route_name, prompt_dir=prompt_dir, outline=current, catalog=catalog),
                        model=model, timeout=timeout, validate=select, retries=retries) if catalog else set()
    selected.update(entry["path"] for entry in catalog if entry["mandatory"])
    loaded = {path: cards[path].read_text(encoding="utf-8") for path in sorted(selected)}
    prompt = render("reconstruct", prompt_dir=prompt_dir, first=first, last=last, outline=current,
                    full_outline=story_path.read_text(encoding="utf-8"), skills=loaded)
    (out_dir / "forward_prompt.md").write_text(prompt, encoding="utf-8")

    def scripts(response):
        result = [row["script"] for row in screenplay_episodes(response, first, last)]
        if any(not isinstance(script, str) or not script.strip() for script in result):
            raise ValueError("重构稿为空")
        return result

    result = ask_json(prompt, model=model, timeout=timeout, validate=scripts, retries=retries)
    for path, content in zip(wanted, result):
        path.write_text(content.strip() + "\n", encoding="utf-8")
    (out_dir / "forward_reads.txt").write_text(
        "".join(f"{cards[path]}\n" for path in loaded), encoding="utf-8")
    return True


CARD_PATH = re.compile(r"(?:00_general_rules|01_craft_elements|02_genre_specifics)/[a-z0-9]+(?:-[a-z0-9]+)*\.md")


def update(*, pool, samples, summary, out_dir, subject, body, model, timeout, retries):
    cards = {p.relative_to(pool).as_posix(): p.read_text(encoding="utf-8")
             for p in memory.entries(pool)}
    reports = [
        {"work": sample["work"], "first": sample["first"], "last": sample["last"],
         "report": Path(sample["loss_report"]).read_text(encoding="utf-8"),
         "loaded_cards": Path(sample["reads"]).read_text(encoding="utf-8").splitlines()}
        for sample in samples
    ]
    prompt = render("update", reports=reports, cards=cards,
                    summary=summary.read_text(encoding="utf-8") if summary else "")
    (out_dir / "backward_prompt.md").write_text(prompt, encoding="utf-8")

    def changes(response):
        upserts, deletes = response["upserts"], response["deletes"]
        if not isinstance(upserts, list) or not isinstance(deletes, list):
            raise ValueError("更新与删除必须是列表")
        paths = [item["path"] for item in upserts + deletes]
        if len(paths) != len(set(paths)) or any(not CARD_PATH.fullmatch(path) for path in paths):
            raise ValueError("技能卡路径非法或重复")
        if any(item["path"] not in cards for item in deletes):
            raise ValueError("删除的卡片不存在")
        if any(not isinstance(item["content"], str) or not item["content"].strip()
               or not item.get("evidence") for item in upserts):
            raise ValueError("技能卡内容或证据为空")
        return response

    response = ask_json(prompt, model=model, timeout=timeout, validate=changes, retries=retries)
    (out_dir / "update.json").write_text(json.dumps(response, ensure_ascii=False, indent=2), encoding="utf-8")
    for item in response["upserts"]:
        (pool / item["path"]).write_text(item["content"].rstrip() + "\n", encoding="utf-8")
    for item in response["deletes"]:
        (pool / item["path"]).unlink()
    if memory.lint(pool, out_dir / "lint_report.txt"):
        return 1
    added = memory.git(pool, "add", "--", *memory.FOLDER_NAMES)
    if added.returncode:
        return added.returncode
    return memory.git(pool, "commit", "--allow-empty", "-m", subject, "-m", body).returncode
