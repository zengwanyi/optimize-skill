#!/usr/bin/env python3
"""Step 2 -- forward pass.

Give the writer the noised story and the memory pool, and ask for screenplays.
This is a closed-book exam: the human original is never shown, never mentioned,
and never reachable from the run directory the agent is pointed at. The only way
to write well is to have learned how.

The agent sees every memory entry's description and opens the ones it judges
relevant. Which ones it opened is recorded, and that record is what makes credit
assignment possible two steps later -- a rule can only be blamed for a screenplay
it was actually present for.

    python -m skilltrain forward --work data/example --out runs/demo/epoch_00/step_00/example \\
        --pool runs/demo/memory --first 1 --last 5
"""

from __future__ import annotations

import argparse
from config import model as model_config
from config.model_api import get_stage_api, use_model_api
from collections.abc import Sequence
from pathlib import Path

from skilltrain import dataset, memory, prompts
from skilltrain.agent import AgentError, run_agent
import json
from skilltrain.files import archive


def save_episodes(answer: str, targets: dict[int, Path]) -> None:
    try:
        rows = json.loads(answer)["episodes"]
        episodes = {}
        if not isinstance(rows, list):
            raise ValueError("episodes must be an array")
        for row in rows:
            number, text = row["number"], row["text"]
            if type(number) is not int or number in episodes or not isinstance(text, str) or not text.strip():
                raise ValueError("invalid or duplicate episode")
            episodes[number] = text
        if episodes.keys() != targets.keys():
            raise ValueError("episode numbers differ from requested range")
    except (ValueError, KeyError, TypeError) as exc:
        raise AgentError(f"无效分集 JSON: {exc}") from exc
    for number, path in targets.items():
        path.write_text(episodes[number], encoding="utf-8")


def run(*, work: dataset.Work, out_dir: Path, pool: Path | None, first: int, last: int,
        model: str = "deepseek_flash", timeout: int = 2400, retries: int = 2,
        language: str = "zh",
        story_path: Path | None = None,
        off_limits: Sequence[Path] | None = None) -> bool:
    """Write episodes `first..last`. True when every file landed.

    `story_path` overrides where the noised story is read from. The training
    loop points it at the run's own copy, so the only story path the agent ever
    sees is inside the run directory, nowhere near the human screenplay.
    `off_limits` are files or directories the agent must not read from. Opening one fails
    the pass.
    """
    if language not in ("en", "zh"):
        raise ValueError("language must be en or zh")
    story_path = story_path or work.story_path
    scripts_dir = out_dir / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    wanted = [scripts_dir / f"ep{n:02d}.txt" for n in range(first, last + 1)]
    # Archive anything a previous attempt left behind, so a file existing
    # afterwards is evidence that this attempt wrote it. Otherwise a stale
    # episode satisfies the retry check and the agent gets no second chance.
    for path in wanted:
        archive(path)

    role = "forward_no_skill" if pool is None else "forward"
    targets = dict(zip(range(first, last + 1), wanted))
    prompt = prompts.render_selected(
        role,
        episode_range=f"{first}-{last}",
        episode_count=last - first + 1,
        pool_dir=pool,
        memory_headers=memory.headers(pool) if pool is not None else "",
        output_paths="\n".join(f"- {p}" for p in wanted),
        story_path=story_path,
        chapters=dataset.chapters_from(story_path, first, last),
    )

    print(f"[forward] {work.name} ep{first:02d}-{last:02d}", flush=True)
    rc = run_agent(role="forward", prompt=prompt, workdir=out_dir, out_dir=out_dir,
              model=model, timeout=timeout, expect=wanted, retries=retries,
              deliver=(lambda answer: save_episodes(answer, targets)) if prompts.uses_screenplay_spec(role) else None,
              read_paths=[story_path] + ([pool] if pool is not None else []), write_paths=wanted,
              off_limits=off_limits or ())

    written = [p for p in wanted if p.exists()]
    print(f"[forward] {len(written)}/{len(wanted)} episodes written", flush=True)
    if not check_closed_book(out_dir / "forward_reads.txt", off_limits or ()):
        return False
    return rc == 0 and all(p.stat().st_size > 0 for p in written) and len(written) == len(wanted)


def check_closed_book(reads_path: Path, off_limits: Sequence[Path]) -> bool:
    """Fail the pass if the writer opened anything it was told to stay out of.

    The API worker restricts file access to explicitly supplied paths. This
    trace check independently rejects attempts to read the answer key. A pass
    that saw the answer fails rather than silently scoring well.
    """
    if not reads_path.exists():
        return True
    # Compare resolved and unresolved forms on both sides. A read trace holds
    # whatever path the agent typed, and on macOS `/var` is a symlink to
    # `/private/var`, so string-matching one form against the other misses.
    banned = {form for p in off_limits
              for form in (str(Path(p)), str(Path(p).resolve()))}

    def forbidden(line: str) -> bool:
        if not line.strip():
            return False
        forms = {line, str(Path(line).resolve())}
        return (any(Path(f) == Path(b) or Path(b) in Path(f).parents for f in forms for b in banned)
                or any(marker in line for marker in ("loss_report", "loss_prompt", "/loss/")))

    caught = [line for line in reads_path.read_text(encoding="utf-8").splitlines()
              if forbidden(line)]
    if caught:
        print("[forward] FAILED: the writer opened material it was not supposed "
              "to see, so this pass is not a closed-book result:", flush=True)
        for line in caught:
            print(f"  {line}", flush=True)
    return not caught


def is_done(out_dir: Path, first: int, last: int) -> bool:
    """A forward pass counts as finished only with its read trace.

    Without the trace there is no record of which rules were in context, so the
    optimizer could never attribute anything to this work. A half-finished pass
    is worth less than no pass at all.
    """
    scripts = all((out_dir / "scripts" / f"ep{n:02d}.txt").exists()
                  for n in range(first, last + 1))
    return scripts and (out_dir / "forward_reads.txt").exists()


def main(argv: list[str] | None = None) -> None:
    defaults = model_config.get("rewrite")
    parser = argparse.ArgumentParser(
        prog="python -m skilltrain forward", description=__doc__.split("\n")[2])
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    skills = parser.add_mutually_exclusive_group(required=True)
    skills.add_argument("--pool", type=Path)
    skills.add_argument("--no-skill", action="store_true", help="reconstruct without skill instructions or access")
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--last", type=int, required=True)
    parser.add_argument("--model", default=defaults["model"],
                        help="model selector: deepseek_flash (default), deepseek_v4_pro, GPT_6.1_sol")
    parser.add_argument("--language", choices=("en", "zh"), default=defaults["language"],
                        help="screenplay language; zh uses Chinese writing instructions")
    parser.add_argument("--timeout", type=int, default=defaults["timeout"])
    args = parser.parse_args(argv)
    effective = model_config.get("rewrite", {key: getattr(args, key, value) for key, value in defaults.items()})
    work = dataset.load(args.work)
    model_config.save_snapshot(args.out / "model_config.json", "rewrite", get_stage_api("rewrite", args.model), effective)
    api = get_stage_api("rewrite", args.model)
    with use_model_api(api):
        ok = run(work=work, out_dir=args.out.resolve(), pool=args.pool.resolve() if args.pool else None,
                 first=args.first, last=args.last, model=args.model,
                 timeout=args.timeout, retries=defaults["retries"], language=args.language, off_limits=list(work.human_episodes().values()))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
