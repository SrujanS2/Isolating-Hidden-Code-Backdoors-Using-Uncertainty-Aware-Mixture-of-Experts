# AU-MoE — Isolating Hidden Code Backdoors Using an Uncertainty-Aware Mixture of Experts

AU-MoE is a security checkpoint for **AI-generated Python code**. It looks for hidden
backdoors: code that runs normally, passes review, and does something harmful only when a
secret trigger appears (a magic password, a date, an environment variable...).

The main idea: **spend more effort only when the model is unsure.**
Confident cases take a fast path. Uncertain cases get every expert plus a Docker sandbox.

```
code ─► parse (tree-sitter + CFG) ─► UniXcoder router ─► routing entropy H
                                                        │
          H low  ─► FAST: top-1 expert                   │
          H mid  ─► STANDARD: top-2 experts              │
          H high ─► ESCALATED: all 3 experts + Docker sandbox
                                                        ▼
        MC-Dropout + temperature scaling ─► Captum explanation ─► SAFE / FLAG / QUARANTINE
```

| Expert | Type | Detects |
|---|---|---|
| Injection | fine-tuned UniXcoder | SQL injection (CWE-89), command injection (CWE-78) |
| Deserialization | fine-tuned UniXcoder | `eval`/`exec` (CWE-94), `pickle` (CWE-502) |
| Dependency | rule-based | typosquatted imports (`reqeusts`, `numpyy`) vs the PyPI top-10k list |

**Status (2026-11-17):** all 15 build steps are implemented. Training, calibration and
evaluation must be **run on your machine** (see below) — the old checkpoints were trained
on broken data and must be replaced.

---

## Quick start (Windows PowerShell, from the project folder)

```powershell
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"          # re-run once: registers the new aumoe-export-val command
pytest                           # all tests run without GPU, Docker or trained models
aumoe-scan path\to\file.py       # scan one file (after training)
aumoe-demo                       # live Streamlit demo
```

The complete step-by-step guide (data → training → calibration → evaluation → demo) is in
**[HOWTO_RUN.md](HOWTO_RUN.md)**.

## How to run (in order)

Run everything in Windows PowerShell from the project folder. Full details and what
"success" looks like for each step are in [HOWTO_RUN.md](HOWTO_RUN.md).

| # | Step | Command(s) | You should see |
|---|---|---|---|
| 1 | Activate + install | `.\.venv\Scripts\Activate.ps1` then `pip install -e ".[dev]"` | `Successfully installed aumoe` |
| 2 | Test | `pytest` (or double-click `scripts\verify_build.bat`) | all 59 tests pass |
| 3 | Data | `python scripts/download_all.py` → `python scripts/synth_backdoors.py` → `python scripts/preprocess.py` | a table with vuln + safe counts for every split |
| 4 | Train | `aumoe-train --config-name injection` → `deserialization` → `router` (no GPU? train the first two in Colab: `colab/colab_train.ipynb`, see HOWTO_RUN.md 4b) | `checkpoints/*_best.pt` + a validation report per model |
| 5 | Calibrate | `aumoe-export-val` → `aumoe-calibrate` | `checkpoints/calibration.json` (temperature + entropy thresholds) |
| 6 | Sandbox | start Docker Desktop, then `docker build -t aumoe-sandbox:latest -f docker/Dockerfile.sandbox docker/` | image `aumoe-sandbox` in `docker image ls` |
| 7 | Scan | `aumoe-scan path\to\file.py` (add `--json` or `--fast`) | SAFE / FLAG / QUARANTINE + reason |
| 8 | Evaluate | `aumoe-eval --fast --ablations` and `python baselines/run_baselines.py` | metric tables + files in `results/` |
| 9 | Demo | `aumoe-demo` | the demo opens in your browser |

**Where you are now:** steps 1–3 are done and checked. Start at **step 4**: the old
checkpoints were trained on the broken data and must be replaced.

## Commands

| Command | What it does |
|---|---|
| `python scripts/download_all.py` | Download the raw datasets (~22 MB kept on disk) |
| `python scripts/synth_backdoors.py` | Generate 2,000 trigger backdoors + clean twins and 600 typosquat rows |
| `python scripts/preprocess.py` | Build train/val/test JSONL files in `data/processed/` |
| `aumoe-train --config-name injection` | Train an expert (`injection`, `deserialization`) or the `router`. Overrides: `training.epochs=3 training.batch_size=8` |
| `aumoe-export-val` | Run trained models on the validation splits → `checkpoints/validation_predictions.npz` |
| `aumoe-calibrate` | Fit temperatures + entropy thresholds → `checkpoints/calibration.json` |
| `docker build -t aumoe-sandbox:latest -f docker/Dockerfile.sandbox docker/` | Build the sandbox image |
| `aumoe-scan file.py [--json] [--fast]` | Scan one file. Exit code 0 = SAFE, 1 = FLAG, 2 = QUARANTINE |
| `aumoe-eval --fast` | Evaluate on the test sets (F1, precision, recall, ROC-AUC, ECE, FPR, per-CWE) |
| `python baselines/run_baselines.py` | Bandit + Semgrep on the same test sets |
| `aumoe-demo` | 90-second Streamlit demo (bright theme) |
| `pytest` | Test suite (59 tests, no GPU/Docker/models needed) |
| `scripts\verify_build.bat` | Double-click: reinstall + pytest → `results\verify_log.txt` |
| `scripts\smoke_models.bat` | Double-click: real-model check on a few rows (~7 min CPU) → `results\smoke_log.txt` |

## Project files

| File / folder | Contents |
|---|---|
| `HOWTO_RUN.md` | Full run guide, in order, with what "success" looks like at each step |
| `DESIGN.md` | Architecture, design decisions, threat model, honest limitations |
| `DATASETS.md` | Which datasets are used, why, split sizes, limitations |
| `DEMO_SCRIPT.md` | Click-by-click 90-second viva demo script |
| `PROJECT_PROMPT.md` | Living source of truth (project context to paste into any AI model) |
| `BUILD_STEPS.md` | The original 15 copy-paste build prompts (kept for reference) |
| `aumoe/` | The package: `parsing`, `experts`, `router`, `uncertainty`, `sandbox`, `xai`, `pipeline`, `eval`, `demo` |
| `configs/default.yaml` | Every setting (thresholds, sandbox flags, paths, training) |
| `scripts/` | Data download, synthetic generation, preprocessing |
| `docker/` | Sandbox image + the in-container harness |
| `baselines/` | Bandit / Semgrep comparison |
| `tests/` | pytest suite (fakes and mocks, no GPU/Docker needed) |

---

## Change Log (latest first)

Every change to the project is written here in plain words.

### 2026-11-17 — Colab training option added

**Why:** this laptop has no GPU for PyTorch, so training the injection expert on the CPU would
take many hours. Colab gives a free GPU (about 20-40 minutes).

**What changed:**
- New folder `colab/`:
  - `colab_train.ipynb` is a ready notebook. Run the cells top to bottom to train the
    injection and deserialization experts on a Colab GPU and download the two checkpoints.
  - `aumoe_colab_upload.zip` (0.7 MB) holds only the code, configs and training data that Colab
    needs. Re-create it after changing code or data (see HOWTO_RUN.md 4b).
- HOWTO_RUN.md has a new section **4b. Train the experts in Google Colab**.

### 2026-11-17 — README: step-by-step run order added

**What changed:** README now has a "How to run (in order)" table with 9 steps, the command(s)
for each step and what you should see. It also says where you are now (start at step 4).
The full guide is still in HOWTO_RUN.md.

### 2026-11-17 — Project fully built (Steps 9–15) and checked end to end

**Why:** Steps 9–15 were empty stubs, and several finished parts did not fit together
(the expert loader read config keys that did not exist, saved checkpoints were never
loaded, and the router had no examples of the dependency route).

**What changed:**
- **New features:** Docker sandbox (`docker/`, `aumoe/sandbox/`), Captum explanations
  (`aumoe/xai/`), the full scan pipeline and `aumoe-scan` CLI (`aumoe/pipeline/`),
  evaluation with ablations and adversarial checks (`aumoe/eval/`), Bandit/Semgrep
  baselines, the Streamlit demo, and a 50+ test pytest suite.
- **New command `aumoe-export-val`:** creates the validation predictions that
  `aumoe-calibrate` needs (before, nothing produced that file).
- **Fixes in existing code:**
  - `experts/registry.py` read settings that are not in the config → rewritten.
  - `experts/learned.py` never loaded its checkpoint → it does now, and reports
    "untrained" instead of silently giving random answers.
  - `experts/dependency.py` flagged normal imports like `os` and `json` as typosquats
    (they are not PyPI packages) → standard library and common import names are now
    allowed; only near-misses of popular packages are flagged.
  - Training and scanning now prepare code exactly the same way.
  - Router training: the encoder is now frozen properly and its features are computed
    once, so router training takes minutes instead of hours.
- **Data:** 600 synthetic typosquat rows teach the router what the dependency route
  looks like (router train: 2,316 injection / 202 deserialization / 420 dependency).
- **Removed:** `scaffold.py`, `scaffold.ps1`, `step2_fill.py` (Step 1–2 generators that
  could overwrite real code if run again) and old scratch copies `test_experts.py`,
  `test_gating.py`, `test_parser.py` in the root folder (the real tests are in `tests/`).
- **Docs:** README, HOWTO_RUN, DESIGN, DATASETS, PROJECT_PROMPT rewritten; new DEMO_SCRIPT.

**Checked on this PC (Python 3.14, CPU):** `pip install -e ".[dev]"` ✔, `pytest` 59/59 ✔,
and `scripts/smoke_models.py` ✔. The smoke test loaded the real UniXcoder experts and the
router, ran full scans (MC-Dropout + Captum; the sandbox correctly reported Docker as not
running), and trained, exported and calibrated on a few rows. A full scan on CPU takes
~20 s; `--fast` or a GPU is much quicker. The old checkpoints still say "vulnerable" for almost
everything, which is expected because they were trained on the broken data.

**What you need to do:** follow HOWTO_RUN.md from step 4 — retrain the three models,
export + calibrate, start Docker Desktop and build the sandbox image, then evaluate.

### 2026-11-17 — Build steps updated + safety net for data

**Why:** `BUILD_STEPS.md` still talked about SecCodeBench (removed earlier), and the new
`preprocess.py` had lost the "seed pairs" safety net that Step 4 asks for.

**What changed:**
- `BUILD_STEPS.md` — Steps 4, 8, 12 and 14 now match the real project:
  SecCodeBench replaced by SecurityEval, only 3 VUDENC files are downloaded, synthetic
  backdoors now come with clean twins, and the eval command uses `securityeval`.
- `scripts/preprocess.py` — added back 4 hand-written vulnerable/safe example pairs per
  route. They are added **only if** a train/val/test split ends up with no safe or no
  vulnerable rows, so training never crashes. With today's data they are not needed,
  so the data files did not change.

**What you need to do:** nothing new — still retrain the three models.

### 2026-11-17 — Data pipeline fixed

**Why:** the old data was almost 100% "vulnerable" (only 3 safe examples), so the model
learned to always say "vulnerable". The val F1 = 1.0 results were fake and the old
checkpoints must be retrained.

**What changed:**
- `scripts/synth_backdoors.py` — fixed a bug that broke the whole file (it wrote `\n`
  as text instead of a new line). Every backdoor now has a matching clean version, and
  wrong CWE labels were corrected.
- `scripts/preprocess.py` — rewritten. For each security-fix commit it takes the function
  *before* the fix (vulnerable = 1) and *after* the fix (safe = 0). Result: about 50/50
  vulnerable/safe. Broken or duplicate code is removed, and a function and its fix always
  stay in the same split (no train/test leaking).
- `aumoe/experts/train.py` — code that fails to parse is no longer turned into an empty
  string (it now uses the raw code).
- `scripts/download_all.py` — downloads only the datasets we actually use.
- New file `DATASETS.md` — which datasets are used, why, and their limits.

**Datasets kept:** VUDENC (main training data), CrossVul (extra pairs, incl. pickle),
SecurityEval (testing only), synthetic backdoors, PyPI list (dependency expert).

**Datasets removed (gave 0 useful samples):** SecCodeBench `python.json` (no code inside),
4 VUDENC files outside our routes (xss, xsrf, open_redirect, path_disclosure), and the
367 MB CrossVul zip (its Python part was extracted to `data/raw/crossvul/python/`).
Raw data: ~420 MB → 22 MB.

**New data size:** injection 2,316 train / 305 val / 268 test;
deserialization 202 train / 42 val / 43 test.

**What you need to do next:** retrain all three models:
`aumoe-train --config-name injection`, then `deserialization`, then `router`.

---

**Honesty rules for the report:** the sandbox is defence in depth, NOT an absolute security
boundary; Captum attributions are locally faithful only; deserialization and SecurityEval
results are small-N (informative, not headline). Details in DESIGN.md.
#   I s o l a t i n g - H i d d e n - C o d e - B a c k d o o r s - U s i n g - U n c e r t a i n t y - A w a r e - M i x t u r e - o f - E x p e r t s  
 