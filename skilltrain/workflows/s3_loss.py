#!/usr/bin/env python3
"""Step 3 -- the loss.

Put the model's screenplay next to the human original and write up how they
differ. Both were made from the same story, so plot is not the subject. Craft is.

This is the one place where the answer key is opened. The report that comes out
is the training signal -- a paragraph of prose instead of a number, but playing
the same role: it says what to change, and it is the only thing the optimizer
is allowed to learn from.

    python -m skilltrain loss --work data/example --first 1 --last 5 \\
        --scripts runs/<id>/epoch_00/step_00/example/scripts \\
        --out runs/<id>/loss/epoch_00/step_00/example.md
"""

from __future__ import annotations

from pathlib import Path

from skilltrain import dataset, prompts
from skilltrain.agent import AgentError, run_text


def read_scripts(scripts_dir: Path, first: int, last: int) -> str:
    parts = []
    for n in range(first, last + 1):
        path = scripts_dir / f"ep{n:02d}.txt"
        if path.exists():
            parts.append(f"=== 模型重构稿 第{n}集 ===\n\n{path.read_text(encoding='utf-8')}")
    return "\n\n".join(parts)


def run(*, work: dataset.Work, scripts_dir: Path, report_path: Path,
        first: int, last: int, model: str = "deepseek_flash", timeout: int = 1800) -> Path:
    """Write the difference report for episodes `first..last`."""
    human = work.human_text(first, last)
    if not human.strip():
        raise SystemExit(f"no human episodes {first}-{last} in {work.human_dir}")
    written = read_scripts(scripts_dir, first, last)
    if not written.strip():
        # Comparing a screenplay against nothing produces a confident report
        # about a gap that does not exist, and that report is the training signal.
        raise SystemExit(f"no model episodes {first}-{last} in {scripts_dir}")

    fields = dict(work=work.name, episode_range=f"{first}-{last}",
                  model_scripts=written)
    prompt = prompts.render_selected("loss", human_scripts=human, **fields)

    report_path.parent.mkdir(parents=True, exist_ok=True)
    # Archive the prompt with the human screenplay left out. Keeping a verbatim
    # copy of the answer key inside the run directory is how a later epoch's
    # closed-book writer would find it.
    report_path.with_name(f"{report_path.stem}_prompt.md").write_text(
        prompts.render_selected("loss", human_scripts="[归档中已省略人类原稿]", **fields),
        encoding="utf-8")

    print(f"[loss] {work.name} ep{first:02d}-{last:02d}, "
          f"prompt {len(prompt):,} chars", flush=True)
    try:
        report = run_text(prompt, model=model, timeout=timeout)
    except AgentError as e:
        raise SystemExit(f"[loss] failed: {e}") from e

    report_path.write_text(report + "\n", encoding="utf-8")
    print(f"[loss] wrote {report_path} ({report_path.stat().st_size:,} bytes)", flush=True)
    return report_path
