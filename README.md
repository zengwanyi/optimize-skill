<h1 align="center">optimize-skill</h1>

<p align="center">Let your agent become a real expert in any domain.</p>

<p align="center">
  <a href="https://skilltraining-project.github.io/#method"><img src="docs/assets/teaser.gif" width="960" alt="A 22-second animation of the loop: a human screenplay is corrupted into an outline, the script agent reconstructs it, the loss agent finds the gaps, and the backward agent turns them into skill cards while the structure score climbs."></a>
</p>

<p align="center">
  <a href="https://skilltraining-project.github.io/">🌐 Project page</a> ·
  <a href="https://skilltraining-project.github.io/assets/paper.pdf?v=473e0fa1818b">📄 PDF</a> ·
  <a href="https://arxiv.org/abs/2607.27557">📑 arXiv</a> ·
  <a href="#news">📰 News</a> ·
  <a href="#quick-start">🚀 Quick start</a> ·
  <a href="#results-from-the-paper">📊 Results</a> ·
  <a href="docs/guide.md">📖 Guide</a> ·
  <a href="#citation">📝 Citation</a>
</p>

<p align="center">
  <a href="https://arxiv.org/abs/2607.27557"><img src="https://img.shields.io/badge/arXiv-2607.27557-b31b1b?style=flat&logo=arxiv&logoColor=white" alt="arXiv 2607.27557"></a>
  <a href="https://github.com/skilltraining-project/skill-training/actions/workflows/test.yml"><img src="https://github.com/skilltraining-project/skill-training/actions/workflows/test.yml/badge.svg" alt="Offline tests"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3e55a5?style=flat" alt="Python 3.10 or newer"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-PolyForm%20Noncommercial-3e55a5?style=flat" alt="PolyForm Noncommercial license"></a>
  <a href="https://github.com/skilltraining-project/skill-training/stargazers"><img src="https://img.shields.io/github/stars/skilltraining-project/skill-training?style=flat&color=3e55a5" alt="GitHub stars"></a>
</p>

<p align="center">English · <a href="README.zh-CN.md">简体中文</a></p>

**Skill Training teaches an agent professional craft from finished human work, with the model weights frozen.** It corrupts a professional screenplay into an outline, asks the agent to rebuild it, and turns the gap between the draft and the original into readable skills.

- **No labels, no rewards.** The human artifact is its own teacher. Training needs no new annotations, preference data, or external reward model.
- **Skills you can read and edit.** What the agent learns is a library of small Markdown cards, and every update is a Git commit you can inspect, revert, or reuse.
- **Measurable gains that transfer.** Trained on a corpus of professional short-drama works, the library improves all six measured writing behaviors on hundreds of episodes from unseen works, wins 49 of 75 blind reader judgments, and also helps other models.

### A different route to domain expertise

**Fine-tuning changes the model. Hand-written skills need experts. Skill Training lets the agent write its own skills by rebuilding finished human work.**

| Approach | Works with<br>closed models | No GPU<br>training | Readable &<br>editable | Survives a<br>model upgrade | No experts<br>writing skills | No success<br>signal needed | Learns from its<br>own attempts |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| Fine-tuning (SFT, LoRA) | ✗ | ✗ | ✗ | ✗ | ✓ | ✓ | ✗ |
| Hand-written skills | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✗ |
| Skills from successful runs | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ |
| Rules summarized from examples | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ |
| **Skill Training (ours)** | **✓** | **✓** | **✓** | **✓** | **✓** | **✓** | **✓** |

<a id="news"></a>

## News

- **2026-09-26** — 💻 **Code released.** The reference implementation is public, with an openly licensed example you can train end to end. See [Quick start](#quick-start).
- **2026-07** — 📑 **Preprint on arXiv.** Read it at [arXiv:2607.27557](https://arxiv.org/abs/2607.27557).

## Overview

Professional work contains skills that are difficult to explain as instructions. Skill Training learns those skills from existing human artifacts.

The idea is simple: compress a professional screenplay into a story outline, ask an agent to reconstruct it, and learn from the gap between its draft and the original. What improves is an external **skill library**: small Markdown files the agent reads before writing. Each update is recorded in Git, so the learned rules can be inspected, edited, and reused.

This repository is the reference implementation of **Skill Training with Corruption and Reconstruction Loop**.

<p align="center">
  <a href="https://skilltraining-project.github.io/#method"><img src="docs/assets/framework.png" width="960" alt="Corrupt a human screenplay into an outline, reconstruct it using a skill library, compare the result with the original, then update the relevant skills."></a>
</p>

| Stage | What happens | Entry point |
| :--- | :--- | :--- |
| **Corrupt** | Remove craft-level detail while preserving the story outline. | [`python -m skilltrain diffuse`](skilltrain/workflows/s1_diffuse.py) |
| **Reconstruct** | Generate a screenplay using relevant skill cards. | [`python -m skilltrain forward`](skilltrain/workflows/s2_forward.py) |
| **Compare** | Contrast the draft with the human original and describe the gaps. | [`python -m skilltrain loss`](skilltrain/workflows/s3_loss.py) |
| **Update** | Revise the skill library using the feedback. | [`python -m skilltrain backward`](skilltrain/workflows/s4_backward.py) |

[`python -m skilltrain prepare`](skilltrain/workflows/s0_prepare_data.py) prepares the source material. [`python -m skilltrain train`](skilltrain/workflows/s5_train.py) runs the training loop, saves its artifacts, and resumes interrupted runs.

## Results from the paper

The main experiment trains on **a corpus of professional short-drama works** and evaluates Claude Sonnet 4.6 on **hundreds of episodes from held-out works never seen in training**. All six metrics with a preferred direction improve significantly over the empty-library baseline in the paper’s paired bootstrap analysis.

| Writing behavior | Empty library | Trained library | Human reference |
| :--- | ---: | ---: | ---: |
| Unfilmable action lines per episode ↓ | 1.2 | **0.2** | 0.4 |
| Stimulus words per episode ↑ | 3.3 | **6.3** | 9.2 |
| Plot conflicts per 1,000 words ↑ | 2.10 | **3.69** | 3.47 |
| Hard-cut endings ↑ | 34% | **67%** | 62% |
| Cold opens ↑ | 52% | **74%** | 59% |
| Prop activation ↑ | 46% | **58%** | 57% |

These are specific writing behaviors, not a single measure of overall quality. In a separate blind preference study, readers favored trained-library scripts in **49 of 75 judgments**, with 17 baseline wins and 9 ties. The study used 15 episode pairs and five readers: three external practitioners and two paper authors.

### Learning over time

Across 174 skill-update steps, the structure score rises quickly in the first epoch and levels off near 0.75 in the third. The library’s updates gradually shift from adding rules to revising existing ones.

<p align="center">
  <a href="https://skilltraining-project.github.io/#training"><img src="docs/assets/training-curve.png" width="960" alt="Training curves: held-out structure score improves over three epochs, while skill-library updates shift from new rules to rewrites."></a>
</p>

Each snapshot is evaluated on the same **set of held-out episodes**, taken from the opening episodes of each unseen work. The structure score averages four standardized structure metrics with the empty library set to zero. Shading is the 95% bootstrap interval; the dashed line is the human reference.

<details>
<summary><strong>Cross-model transfer: skills learned by one model can guide another</strong></summary>

A Sonnet-trained library also improves Kimi K2.6 and Claude Opus 4.8. With Sonnet’s library, Opus scores significantly higher on five of six directional metrics than with its own library. Hard-cut endings are the exception. These libraries are trained on **five novels**.

<p align="center">
  <img src="docs/assets/transfer.png" width="960" alt="Cross-model results for Sonnet 4.6, Kimi K2.6, and Opus 4.8 with empty, transferred, and own-model skill libraries.">
</p>

</details>

The figures and numbers above are reported in the [paper](https://skilltraining-project.github.io/assets/paper.pdf?v=473e0fa1818b). This repository provides a compact reference implementation and an openly licensed example. The proprietary short-drama corpus is not distributed here; the example below does not reproduce the paper’s benchmark by itself.

## Quick start

### 1. Environment and DeepSeek API

This modified checkout calls **DeepSeek or OpenAI directly** (default: DeepSeek) and no longer needs Claude Code. The paper's reported results still refer to the authors' original models; they have not been reproduced with this backend.

Use Python 3.10+, Git and a DeepSeek API key. Only Python's standard library is needed; no GPU or third-party Python packages. Run from this modified checkout. On this machine use the Conda `python`, rather than the older system `python3`.

After cloning, copy the credential-free template, then edit the local configuration (which is ignored by Git):

```bash
cp config/model_api.example.py config/model_api.py
```

Edit `config/model_api.py`:

```python
DEEPSEEK_API_KEY = "your-api-key"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-flash"
```

No terminal environment variables are needed. Every stage defaults to `model="deepseek_flash"`; use `model="deepseek_v4_pro"` or `--model deepseek_v4_pro` to select Pro. These explicit selectors map directly to the official API model IDs. The legacy `model="deepseek"` selector still reads `DEEPSEEK_MODEL`.

Keys are excluded from run configuration and logs. Create a key at the [DeepSeek platform](https://platform.deepseek.com/) and see the [official API documentation](https://api-docs.deepseek.com/). Offline tests need no real key:

```bash
python -m unittest discover tests
```

PDF extraction needs Poppler's `pdftotext`; pre-split TXT inputs bypass extraction. Snapshot comparison also uses diff. Offline tests do not call models and retain their temporary artifacts instead of recursively deleting them.


Edit [`config/model.py`](config/model.py) for run parameters. Keep credentials and endpoint URLs in the local, ignored `config/model_api.py`. `TRAIN` controls the shared training model, thinking mode, token budget, steps, episodes per step, epochs, group size, workers and timeouts. `OUTLINE`, `REWRITE`, `EVALUATE`, `LOSS` and `BACKWARD` configure independent stages. All internal training stages inherit the shared `TRAIN` API profile.

Explicit CLI arguments override file defaults. Configuration is validated before model calls, and public effective settings are archived with outputs without credentials. `max_tokens` is a response ceiling, not a target text length. `OPENAI` configures default OpenAI reasoning and budgets; `thinking` is for DeepSeek. Change `EVALUATE.model` to choose the judge.

Reconstruction templates are maintained only as `prompts/forward.md` and `prompts/forward_no_skill.md` for the skill and no-skill conditions. Legacy `_zh` names remain reader aliases without duplicate files.

### 2. Prepare episodes and outlines

Episodes live directly at `data/<text-name>/ep01.txt`, without a `human/` subdirectory. Extract Word documents to TXT first, or place existing episode TXT files in the work directory.

```bash
python -m skilltrain prepare --text /path/to/example.txt --work data/example --episodes 20
python -m skilltrain diffuse --work data/example --noise heavy
```

Without `--work`, preparation uses `data/<source filename without extension>/`.

### 3. Train and inspect the learned skills

```bash
python -m skilltrain train --work data/example \
  --run-id demo --steps 4 --episodes-per-step 5

git -C runs/demo/memory log --oneline
git -C runs/demo/memory show HEAD
```

Re-run the same command to resume; use a new `--run-id` for a new experiment. All model stages support `--model deepseek` or `--model GPT_6.1_sol`. Agent stages use local Read, List, Write, Delete and Git functions with explicit path permissions and no arbitrary shell. Previous splits, retry outputs and snapshots are archived rather than recursively deleted.

For multi-work training, individual stages, frozen-library controls, and configuration, see the **[usage guide](docs/guide.md)**.

## Inside the repository

```text
optimize-skill/
├── config/model.py                Shared run and model settings
├── config/model_api.py            Local credentials and endpoints (ignored)
├── skilltrain/              Training package and shared utilities
│   ├── __main__.py         Unified command-line entry point
│   ├── workflows/          Ordered workflow implementations
│   └── …                   Agent runner, data, memory, and trace utilities
├── prompts/                Seven editable task and training templates
├── tests/                  Offline checks
├── data/                   Originals, episodes and outlines grouped by text name
├── docs/                   Usage guides and paper figures
└── pyproject.toml          Project metadata
```

Each run writes to `runs/<run-id>/`: generated scripts, loss reports, agent read traces, and a skill library with its own Git history. Each backward micro-step records the library before and after the update, its diff, and the completed commit.

**The learned artifact is readable text.** Skills are organized into general rules, craft techniques, and genre-specific rules. A format checker limits each card’s length and validates it before the update is committed. See [skill-card format and run artifacts](docs/guide.md#the-skill-library).

## Citation

```bibtex
@misc{li2026skilltraining,
  title         = {Skill Training with Corruption and Reconstruction Loop},
  author        = {Li, Mo and Yin, Zixin and Wu, Qihao and Cao, Ting
                   and Liu, Yunxin and Shum, Heung-Yeung},
  year          = {2026},
  eprint        = {2607.27557},
  archivePrefix = {arXiv},
  primaryClass  = {cs.CL},
  url           = {https://arxiv.org/abs/2607.27557}
}
```

## Contact and license

For questions and bug reports, [open an issue](https://github.com/skilltraining-project/skill-training/issues). For research inquiries, contact **Mo Li** at [limo.research@gmail.com](mailto:limo.research@gmail.com).

Code is released under the **[PolyForm Noncommercial License 1.0.0](LICENSE)**: free for research, teaching and personal use. **For commercial use, please contact the author** at [limo.research@gmail.com](mailto:limo.research@gmail.com). The downloaded example screenplay has its own [CC BY-SA 3.0 license and attribution](data/README.md).

## Related Work

[NeurIPS 2026] [Learning to Commit](https://github.com/LearningToCommit/LearningToCommit) learns repository-specific coding skills from commit history, without updating model weights.


### OpenAI configuration

Create a key at [OpenAI API Keys](https://platform.openai.com/api-keys) and put it in `GPT_6_1_SOL_API_KEY` in `config/model_api.py`. Set `GPT_6_1_SOL_MODEL` and `GPT_6_1_SOL_REASONING_EFFORT` for your account. Call `run_text(prompt, model="GPT_6.1_sol")` or use `--model GPT_6.1_sol` in any model workflow. The Responses transport uses only Python's standard library and supports text and bounded local function tools.

```bash
python -m skilltrain train --work data/example --model GPT_6.1_sol --run-id openai_trial
```

Use a separate evaluation directory or training run ID for a different provider. Keys are not included in logs or run metadata. See the [configuration guide](docs/guide.md#openai).

The cumulative skill library is stored at `runs/<run-id>/memory/`. Training reconstructions are stored at `runs/<run-id>/epoch_XX/step_XX/<work>/scripts/epNN.txt`. Run `forward --out <directory>` with the final library to generate a new rewrite at `<directory>/scripts/epNN.txt`. Independent judge scripts are available under scripts/ and run only when requested.
