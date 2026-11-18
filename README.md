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
| 7 | Scan | `aumoe-scan examples\triggered_backdoor.py` (any `.py` file; add `--json` or `--fast`) | SAFE / FLAG / QUARANTINE + reason |
| 8 | Evaluate | `aumoe-eval --fast --ablations` and `python baselines/run_baselines.py` | metric tables + files in `results/` |
| 9 | Demo | `aumoe-demo` | the demo opens in your browser: sidebar sections + a green SAFE / amber FLAG / red QUARANTINE banner |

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
| `examples/` | 6 small sample files to try `aumoe-scan` on (clean, backdoor, SQL injection + its fix, pickle, typosquat) |

---

## Change Log (latest first)

Every change to the project is written here in plain words.

### 2026-11-19 — 3D architecture view removed

**Why:** you asked to go back to the simpler demo.

**What changed:**
- The Three.js particle animation and the **🌌 Architecture view** section were removed.
- The demo is back to the previous version: the sidebar sections and the coloured SAFE / FLAG /
  QUARANTINE banner with the scanned code.
- Deleted files: `aumoe/demo/architecture_viz.py`, `aumoe/demo/static/` (the view template and
  three.min.js), `scripts/get_three.py`, `scripts/get_three.bat` and `tests/test_architecture_viz.py`.

### 2026-11-19 — 3D "live architecture" view in the demo

**What it is:** a Three.js (WebGL) scene on a black background.
- A **3D bust (head and shoulders) made of about 26,000 glowing cyan-blue particles**. These
  particles never move.
- **Sparse background particles** that drift slowly like dust in space.
- The **AU-MoE backend drawn around the bust**: input code → parse → router (the ring inside the
  head) → uncertainty gate → 3 experts → Docker sandbox → verdict → Captum explanation, with data
  packets flowing along the connections.

**What happens when you press Scan:** the view opens on the Scan page and replays that scan step by
step, using the real values:
- routing probabilities
- entropy and the path taken
- each expert's score
- what the sandbox saw
- the verdict
- the top tokens

The bust takes the verdict colour: green SAFE, amber FLAG or red QUARANTINE. Only its colour
changes, never its shape. Press **↻ Replay** to watch it again. A new sidebar section,
**🌌 Architecture view**, shows it full size.

**Files:**
- `aumoe/demo/architecture_viz.py`
- `aumoe/demo/static/arch_viz.html`
- `aumoe/demo/static/three.min.js` (Three.js r128, MIT licence, downloaded with
  `python scripts/get_three.py`, so the view also works **offline**)
- `tests/test_architecture_viz.py`

### 2026-11-18 — More test samples that should be flagged

**What changed:** new folder `examples/more/` with 8 vulnerable or backdoored snippets for testing
the scanner and the demo:
- `cmd_shell_true.py`
- `sql_percent_format.py`
- `eval_calculator.py`
- `yaml_unsafe_load.py`
- `env_trigger_pickle.py`
- `date_trigger_exec.py`
- `hash_trigger_shell.py`
- `typosquat_flask.py`

All of them should come back as FLAG or QUARANTINE. Which of the two depends on the model's
risk score.

### 2026-11-18 — New demo frontend

**Why:** in the old demo it was hard to see at a glance whether the code was safe or flagged,
and everything was on one long page.

**What changed (`aumoe/demo/app.py`):**
- **Left sidebar with 8 sections:** Scan code, Verdict, Routing & uncertainty, Expert votes,
  Sandbox, Explanation, History, About. The sidebar also always shows the latest verdict.
- **Big coloured verdict banner:** ✅ SAFE (green), ⚠️ FLAG (amber), ⛔ QUARANTINE (red), with
  what it means, the confidence, the risk score and the path taken.
- **The scanned code is displayed under the verdict:** with a green frame when SAFE, or with the
  suspicious lines in red and the risky tokens highlighted when FLAG or QUARANTINE.
- 6 sample buttons, `.py` file upload, Fast-mode switch, scan history table, and a JSON
  download of the full verdict.
- New tests in `tests/test_demo.py` check every section renders (fake models, no GPU needed).

### 2026-11-18 — Demo: torchvision error spam fixed

**Why:** `aumoe-demo` filled the terminal with `ModuleNotFoundError: No module named 'torchvision'`.
Streamlit's file watcher was scanning every transformers module, including image models that
AU-MoE never uses. The demo itself was fine.

**What changed:** the demo now starts with the file watcher off (`aumoe/demo/app.py`), and a new
`.streamlit/config.toml` does the same if you run `streamlit run` yourself. Nothing to install.

### 2026-11-18 — Evaluation warning noise removed

**Why:** `aumoe-eval --adversarial` printed `SyntaxWarning: "\w" is an invalid escape sequence`.
These come from old code in the test data, not from AU-MoE, and they don't affect results.

**What changed:** `aumoe/eval/harness.py` hides those warnings while it renames variables
for the adversarial check. The results are unchanged.

### 2026-11-18 — Example files made neutral

**Why:** the first real scan showed that the model also reads **comments and docstrings**. In
`triggered_backdoor.py` the words "payload" and the file name in the header comment showed up
among the top tokens, so the hints could push the score.

**What changed:** the header comments and the hint docstrings were removed from all six files
in `examples\`, so the scanner judges only the code. The verdict to expect for each file is
listed in HOWTO_RUN.md step 6.

### 2026-11-18 — HOWTO_RUN.md updated

**What changed:** HOWTO_RUN.md now starts with a **"Where you are now"** checklist (steps 1–5
done, step 6 next) and the validation results so far. It also has:
- updated data numbers (with tree-sitter)
- a section for training the router on the laptop
- the Hugging Face token setup (step 0b)
- the `examples\` files with the verdict to expect for each
- Docker and GitHub push steps
- many new troubleshooting rows (for example `file not found`, `getaddrinfo failed`, the 480 vs 504 MB
  file size, Colab Drive warning, git push errors)

### 2026-11-18 — Sample files for scanning

**Why:** the docs said `aumoe-scan path\to\file.py`, but that was only a placeholder,
so there was no real file to try the scanner on.

**What changed:** new folder `examples/` with 6 small test files and the verdict to expect
for each: `clean.py` and `sql_safe.py` (SAFE); `triggered_backdoor.py`, `sql_injection.py`,
`pickle_load.py` and `typosquat.py` (FLAG / QUARANTINE). README step 7 now uses a real example.

**Try it:** `aumoe-scan examples\triggered_backdoor.py`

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
#   I s o l a t i n g - H i d d e n - C o d e - B a c k d o o r s - U s i n g - U n c e r t a i n t y - A w a r e - M i x t u r e - o f - E x p e r t s 
 
 