# Usage guide

Run commands from the project root. Run settings live in [`config/model.py`](../config/model.py); local credentials and endpoints live in [`config/model_api.py`](../config/model_api.py).

## Prepare source episodes

```text
data/<text-name>/
├── ep01.txt
├── ep02.txt
├── story.md
└── .cache/heavy/ch01.md
```

Place existing episode TXT files directly in the work directory, without a `human/` subdirectory. The first line of each episode is `EP n`. Extract Word documents to TXT first. Long TXT and PDF inputs can be split at scene boundaries:

```bash
python -m skilltrain prepare --text /path/to/example.txt --episodes 20
python -m skilltrain diffuse --work data/example --noise heavy
```

Without `--work`, preparation writes to `data/<source filename without extension>/`. Check the episode boundaries before training. Re-splitting archives old episode files, outlines and caches, preserving source documents and unrelated files. `diffuse --only 1` only writes the chapter cache; omit `--only` to assemble `story.md`. `--force` regenerates selected outlines.

## Train

```bash
python -m skilltrain train --work data/example \
  --run-id demo --steps 4 --episodes-per-step 5 --epochs 1
```

Repeat `--work` for multiple works. Each step reconstructs episodes, produces loss feedback, reduces grouped feedback, and updates one shared skill library. `--workers` and `--group-size` default to 4. `--group-size 0` groups all works together. `--require-all-works` stops before updating if any work fails.

The writer can access only the outline, skill library and its own outputs. Source episodes and loss reports are blocked. Loss feedback remains part of training. Independent judge scripts are available and do not run automatically during training.

## Output locations

Runs default to `runs/<run-id>/`; override the parent with `--runs-dir`.

| Path within a run | Contents |
| --- | --- |
| `memory/` | Cumulative skill cards and independent Git history |
| `input/<work>.md` | Frozen training outline |
| `config.json` | Run settings |
| `loss/epoch_XX/step_XX/` | Per-work loss reports, prompt records and grouped feedback |
| `epoch_XX/step_XX/<work>/scripts/epNN.txt` | Reconstructed episodes |
| `epoch_XX/step_XX/<work>/forward*` | Prompt, JSONL log, trajectory and read trace |
| `epoch_XX/step_XX/backward/gNN/` | Update inputs, logs, before/after snapshots, patch, lint report and completion commit |

Reconstruction scripts are generated before the corresponding skill update. They are not a complete rewrite using the final library. To generate that rewrite after training:

```bash
python -m skilltrain forward --work data/example \
  --pool runs/demo/memory --out output/example --first 1 --last 20
```

The rewritten scripts are `output/example/scripts/epNN.txt`; prompts and logs live beside `scripts/`. The skill library remains at `runs/demo/memory/`. Use `--no-skill` instead of `--pool` to generate without skills. Neither command performs scoring.

## Skills, resuming and configuration

Skill cards live in `00_general_rules/`, `01_craft_elements/`, and `02_genre_specifics/`. Each Markdown card starts with YAML `description`, followed by `## Rules`. Defaults limit cards to 50 lines, 4800 body characters and 800 description characters. Completion requires linting and a Git commit.

Re-run the same training command to resume. Changed pinned settings require a different run ID. `--init-pool` copies a seed library; `--no-backward` freezes it. Model selectors include `deepseek_flash`, `deepseek_v4_pro`, and `GPT_6.1_sol`; choose one with `--model`. Training uses the training profile from the API configuration.

Supported commands are `prepare`, `diffuse`, `forward`, `loss`, `backward`, and `train`. Use `python -m skilltrain <command> --help` for individual options. Templates live in `prompts/`.

## Offline checks and archives

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Tests mock model calls and retain fixtures in the system temporary directory. Normal Python execution may create `__pycache__`. Reruns archive replaced artifacts as `.name.archive-<identifier>` rather than automatically deleting them.

## Optional judges

`judge_example.py`, `judge_chinese.py`, and `judge_rural_first10.py` retain the upstream names and blind-scoring logic from [zengwanyi/optimize-skill](https://github.com/zengwanyi/optimize-skill). They use `EVALUATE["model"]` in `config/model.py` and the corresponding local provider configuration.

```bash
python scripts/judge_example.py --before output/empty/scripts --after output/trained/scripts \
  --outline data/example/story.md --run runs/judge-example --first 1 --last 20
```

`--prepare-only` freezes inputs without calling a model. The other two judges retain their upstream historical experiment layouts. Judging is opt-in and never starts automatically after training. Outline headers use `# Chapter N:`, and skill bodies use `## Rules`; Chinese prose is supported.
