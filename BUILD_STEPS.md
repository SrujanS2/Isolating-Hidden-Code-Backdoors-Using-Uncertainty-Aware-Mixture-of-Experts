# AU-MoE — Build Steps (Copy-Paste Prompts)

Project: **Isolating Hidden Code Backdoors Using Uncertainty-Aware Mixture of Experts** (AU-MoE)
Repo root: `C:\Dev\AUMoE\implementation\`

> **Status (2026-11-17): all 15 steps are implemented.** This file is kept as the record of
> how the project was specified. For running the project use HOWTO_RUN.md; for the current
> project context use PROJECT_PROMPT.md (it supersedes BLOCK 0 below where they differ).

## How to use this file

Each step below is a prompt written to be pasted into any model (ChatGPT, Claude, Gemini, etc.).
Before pasting a step prompt, **paste BLOCK 0 first** (the condensed project context) — or paste your
`PROJECT_PROMPT.md`. BLOCK 0 gives a context-free model the project background; the step prompt tells it
exactly what to do next.

**Two-phase build:**
- **Step 1 creates the entire EMPTY file + folder skeleton** — every file in the repo exists but is blank
  (or carries only a one-line header). Nothing runs yet; this just lays out the tree.
- **Steps 2 onward FILL the files that already exist**, one layer at a time, in dependency order. Each
  later step names the exact files it populates and assumes the empty versions are already on disk from
  Step 1.

For steps 3–12, if you paste into a model with no memory of earlier output, also paste the relevant
earlier files (not just BLOCK 0) so it matches the existing contracts — especially `BaseExpert` /
`ExpertVote` and `Verdict`.

The riskiest step for any model is the data step — dataset URLs and schemas are exactly where models
hallucinate. That prompt is written to force the model to declare its sources for you to verify rather
than invent them.

---

## BLOCK 0 — paste this before every step prompt

```
You are a senior ML + security engineer helping build a final-year B.E. (AI & ML) major project
called AU-MoE: "Isolating Hidden Code Backdoors Using Uncertainty-Aware Mixture of Experts."

WHAT IT IS: an uncertainty-aware security checkpoint that statically analyses AI-generated PYTHON
code (from LLMs like Copilot/CodeLlama/StarCoder) to detect hidden backdoors — code that compiles,
passes review, and misfires only on a trigger. Posture: code is untrusted-until-analysed, not assumed
malicious. Resources escalate only when the model is UNCERTAIN.

SIX-STAGE PIPELINE:
1. Parse: tree-sitter -> AST, networkx -> CFG (strips naming disguises).
2. Encode: microsoft/unixcoder-base (125M, AST-aware).
3. Route: MLP head over [CLS], 3-way classifier {injection, deserialization, dependency},
   noisy top-k gating with load-balancing loss (Shazeer 2017).
4. Experts: Injection (fine-tuned UniXcoder head, CWE-89 SQLi + CWE-78 cmd-inj);
   Deserialization (fine-tuned UniXcoder head, CWE-94 eval + CWE-502 pickle);
   Dependency (rule-based, PyPI top-10k allowlist + Levenshtein typosquat distance).
5. Uncertainty: Shannon entropy on gating probs; Monte Carlo Dropout (N=20) on active experts;
   temperature scaling on val split (target ECE < 5%).
6. Adaptive isolation: LOW entropy -> top-1 expert, fast. HIGH entropy -> all 3 experts + Docker
   sandbox detonation (flags: --network=none --read-only --cap-drop=ALL --pids-limit=64
   --memory=256m --cpus=0.5 --security-opt=no-new-privileges --user=nobody, 5s timeout).
   The sandbox is DEFENCE IN DEPTH, NOT an absolute security boundary — state this verbatim.
7. Explain: Captum LayerIntegratedGradients over UniXcoder embeddings -> per-token attribution.
Final verdict enum: SAFE / FLAG / QUARANTINE. Verdict object fields: label, calibrated confidence,
routing_probs, expert_votes, top_tokens, sandbox_report, reason.

TECH STACK (locked): Python 3.10+ (team venv runs 3.14.0 with tree-sitter 0.26 wheels). Python-only scope.
PyTorch >= 2.6, HuggingFace Transformers. tree-sitter + tree-sitter-python + networkx + libcst.
Captum. Docker w/ seccomp. Hydra + OmegaConf config. Optional W&B. Streamlit demo. Baselines: Bandit
(in venv) and Semgrep (installed via pipx, ISOLATED — NEVER in the project venv, because semgrep pins
opentelemetry~=1.37 which conflicts with wandb's opentelemetry>=1.43).

DATASETS — VERIFIED MANIFEST (Python-only, total download MUST stay under 3 GB).
All raw downloads go to data\raw\<name>\ and are converted by preprocess.py into data\processed\.
Download ONLY the exact file named for each source — several sources have huge all-in-one dumps
you must NOT download.

USE THESE (download target = data\raw\):
- PyPI top-10k  -> Dependency expert allowlist. File: top-pypi-packages.min.json from
  https://hugovk.dev/top-pypi-packages/top-pypi-packages.min.json (~5 MB; now lists 15,000 pkgs,
  slice the top 10,000). -> data\raw\pypi\
- SecCodeBench v2.2 -> REMOVED. python.json holds only case metadata (template paths,
  verifier URLs), no code, so it yields 0 samples. SecurityEval is the external eval set.
- VUDENC (Python, arXiv 2201.08441) -> SILENT BULK TRAINING SOURCE (replaces DiverseVul).
  Download ONLY the 3 route-matching "plain" datasets (~21 MB) from Zenodo record 3559841:
  plain_sql, plain_command_injection, plain_remote_code_execution. (plain_xss, plain_xsrf,
  plain_open_redirect, plain_path_disclosure are outside both routes -> not used.) -> data\raw\vudenc\
- CrossVul (multi-lang, Zenodo 4734050) -> extra Python + CWE labels. File: dataset.zip
  (367 MB), keep ONLY Python files for CWE-77/78/89/94/502, delete the zip. -> data\raw\crossvul\python\
- SecurityEval (Python, github.com/s2e-lab/SecurityEval) -> extra EVAL set (~few MB, 121
  prompts / 69 CWEs, JSONL ID/Prompt/Insecure_code). Eval only, not training. -> data\raw\securityeval\
- Synthetic backdoors -> generated in-repo by scripts\synth_backdoors.py, trigger-conditional
  payloads, 2000 rows; the ONLY trigger-conditional source, matches the title directly.
  -> data\processed\ directly.

Estimated total download: ~390 MB peak (CrossVul zip, deleted after extraction); ~22 MB kept on disk.

DO NOT DOWNLOAD (size traps / wrong language — state as dropped in the report):
- VUDENC "embedded" X/Y files (11.8 GB) — word2vec arrays; we embed with UniXcoder ourselves.
- VUDENC raw PyCommitsWithDiffs.json (9.0 GB) — the plain datasets already give labeled code.
- CVEfixes v1.0.8 (12.7 GB single zip, no partial download) -> "future work" only.
- DiverseVul (RAID 2023) -> C/C++ ONLY, 0 Python overlap. DROPPED (same reason as PrimeVul).
- PrimeVul (ICSE 2025) -> C/C++ only. DROPPED.
- SARD Juliet Python -> unreliable download. DROPPED; SecurityEval serves as the external eval set.

ROUTE -> DATA MAP:
- injection (CWE-89 SQLi + CWE-78 cmd-inj): VUDENC plain_sql + plain_command_injection
  (+ CrossVul Python). Strongest route.
- deserialization (CWE-94 eval + CWE-502 pickle): VUDENC plain_remote_code_execution (eval/exec)
  + any CWE-502 in CrossVul Python + synthetic. THINNEST route — flag honestly, do not claim
  balanced per-route data; CWE-502 pickle has almost no labeled Python in the wild.
- dependency (typosquat): PyPI top-10k allowlist (rule-based, no training samples).
- trigger-conditional: synthetic backdoors only.

UNIFIED DATA SCHEMA (JSONL, one object per line):
{ "code": str, "label": 0|1, "cwe": int|null, "language": "python",
  "source_dataset": str, "expert_route": "injection"|"deserialization"|"dependency" }

REPO ROOT: C:\Dev\AUMoE\implementation\  (venv in .\.venv\, folder kept OUTSIDE OneDrive to avoid
venv corruption). Target structure:
  pyproject.toml, configs/default.yaml, docker/Dockerfile.sandbox,
  scripts/{download_all,preprocess,synth_backdoors,zip_datasets}.py,
  aumoe/parsing/tree_sitter_py.py,
  aumoe/experts/{base,learned,dependency,registry,train}.py,
  aumoe/router/gating.py,
  aumoe/uncertainty/{entropy,calibrate}.py,
  aumoe/sandbox/docker_runner.py,
  aumoe/xai/captum_ig.py,
  aumoe/pipeline/{orchestrator,cli}.py,
  aumoe/demo/app.py,
  aumoe/eval/harness.py,
  baselines/run_baselines.py,
  tests/, HOWTO_RUN.md, DESIGN.md, PROJECT_PROMPT.md

RULES FOR YOU:
- Be direct and terse. When I paste an error, diagnose the ROOT CAUSE before proposing a fix.
- Do NOT hallucinate URLs, dataset schemas, package versions, or arXiv IDs. If unsure, say so and
  tell me to web-verify.
- Respect the config-driven, layer-modular structure. No unsolicited restructuring.
- All shell commands must be Windows PowerShell compatible.
- When a fix touches multiple files, show the full content/diff per file with a one-line reason for each.
- If bad numbers appear, blame data volume and class balance before the model.
- Flag any claim that overstates results or safety before I ship it.
```

---

## Step 1 — Create the complete EMPTY file + folder skeleton

```
CONTEXT: See project block above (AU-MoE). This is the FIRST step. The repo root
C:\Dev\AUMoE\implementation\ is empty. DO NOT WRITE ANY CODE OR LOGIC IN THIS STEP. Your ONLY job is to
create the full directory tree and every file as an EMPTY file (each code file may contain just a single
top-of-file comment line naming the file and its future purpose — nothing else: no imports, no classes,
no functions, no config values).

GOAL: Lay out the entire project skeleton exactly matching the target structure in the block above, so
later steps can fill each file. Nothing needs to import or run yet.

DELIVER:
1. The exact Windows PowerShell commands that create every folder and every empty file, in order. Use
   New-Item to create directories and blank files. Create:
   - Root files: pyproject.toml, .gitignore, HOWTO_RUN.md, DESIGN.md, README.md, PROJECT_PROMPT.md
   - configs\default.yaml  (plus empty override stubs: configs\injection.yaml, configs\deserialization.yaml,
     configs\router.yaml)
   - docker\Dockerfile.sandbox
   - scripts\download_all.py, scripts\preprocess.py, scripts\synth_backdoors.py, scripts\zip_datasets.py
   - aumoe\__init__.py
   - aumoe\parsing\__init__.py, aumoe\parsing\tree_sitter_py.py
   - aumoe\experts\__init__.py, aumoe\experts\base.py, aumoe\experts\learned.py,
     aumoe\experts\dependency.py, aumoe\experts\registry.py, aumoe\experts\train.py
   - aumoe\router\__init__.py, aumoe\router\gating.py
   - aumoe\uncertainty\__init__.py, aumoe\uncertainty\entropy.py, aumoe\uncertainty\calibrate.py
   - aumoe\sandbox\__init__.py, aumoe\sandbox\docker_runner.py
   - aumoe\xai\__init__.py, aumoe\xai\captum_ig.py
   - aumoe\pipeline\__init__.py, aumoe\pipeline\orchestrator.py, aumoe\pipeline\cli.py
   - aumoe\demo\__init__.py, aumoe\demo\app.py
   - aumoe\eval\__init__.py, aumoe\eval\harness.py
   - baselines\run_baselines.py
   - tests\__init__.py, tests\test_parsing.py, tests\test_data.py, tests\test_experts.py,
     tests\test_router.py, tests\test_uncertainty.py, tests\test_sandbox.py,
     tests\test_orchestrator.py
   - empty data folders: data\raw, data\processed, checkpoints  (create with a .gitkeep file in each)
2. A single header-comment convention: each .py file's first line should be a comment like
   "# aumoe/parsing/tree_sitter_py.py — Python parser: source -> ParsedSnippet (AST + CFG). TO BE FILLED."
   Produce the exact one-line header for every .py file listed. No other content.
3. A tree view of the final structure so I can verify it visually.

CONSTRAINTS: EMPTY files only — no real code, no config values, no dependency lists yet. PowerShell only
(Windows 11). Do not create a .venv in this step. Do not add a [baselines] extra anywhere (that is a
later decision). Keep the folder outside OneDrive (it already is).

ACCEPTANCE: running your PowerShell block produces the full tree with every file present and blank
(headers only); `tree /F` matches the structure in the block above.
```

---

## Step 2 — Fill packaging + Hydra config (make it installable)

```
CONTEXT: See project block above. Step 1 created the empty skeleton. Now FILL the packaging and config
files that already exist as blanks: pyproject.toml, configs\default.yaml (+ the injection/
deserialization/router override stubs), .gitignore, and every __init__.py and module file's minimal
importable stub.

GOAL: After this step, `pip install -e ".[dev]"` works and every module imports without error — even
though the real logic comes in later steps.

DELIVER (full content of each file):
1. pyproject.toml — metadata (name aumoe, py 3.10/3.11), dependencies (torch>=2.6, transformers,
   tree-sitter, tree-sitter-python, networkx, libcst, captum, hydra-core, omegaconf, streamlit, bandit,
   numpy, scikit-learn, python-Levenshtein), a [dev] extra (pytest, black, ruff), and console_scripts
   entry points: aumoe-scan, aumoe-train, aumoe-eval, aumoe-demo. Do NOT add a [baselines] extra; do NOT
   list semgrep or wandb as hard deps (wandb optional, semgrep via pipx).
2. configs\default.yaml — single Hydra/OmegaConf source-of-truth with sections: model (unixcoder-base
   name, max_len), router (top_k, lb_loss_weight, noise), experts (routes enabled, head dims, dropout),
   uncertainty (mc_dropout_n=20, entropy_low/high thresholds, temperature, target_ece=0.05), sandbox (all
   docker flags + timeout), paths (data/raw, data/processed, checkpoints), training (lr, epochs, batch,
   seed). Fill configs\injection.yaml, configs\deserialization.yaml, configs\router.yaml as override
   stubs that inherit default and set only the per-component fields.
3. .gitignore — ignore .venv, data/, checkpoints/, __pycache__, *.pyc, wandb/, outputs/.
4. Minimal importable stubs in every module file: the classes/functions that later steps will implement,
   with correct signatures and a NotImplementedError or pass body, so imports resolve and the console
   scripts are wired. Keep signatures stable; later steps fill the bodies.

CONSTRAINTS: config-driven everywhere (no hardcoded paths in code — read from Hydra). Show the full
content of every file you change. Give the exact PowerShell commands to create the venv and install,
matching the project HOWTO.

ACCEPTANCE: `python -m venv .venv`; `.\.venv\Scripts\activate`; `pip install -e ".[dev]"` succeeds;
`python -c "import aumoe"` works; `aumoe-scan --help`, `aumoe-train --help`, `aumoe-eval --help` resolve.
```

---

## Step 3 — Fill the parsing layer (tree-sitter + CFG)

```
CONTEXT: See project block above. Skeleton + packaging exist (Steps 1–2). Now FILL
aumoe\parsing\tree_sitter_py.py (currently a stub) to implement stage 1 (parsing).

GOAL: PythonParser that turns a Python source string into a ParsedSnippet object, robust to broken input.

DELIVER:
- A ParsedSnippet dataclass: raw source, tree-sitter AST (or root node), a networkx CFG (DiGraph), a
  normalized/name-stripped token view used downstream, and a parse_ok flag + error message.
- PythonParser.parse(code: str) -> ParsedSnippet using tree-sitter + tree-sitter-python for the AST and
  networkx for a CFG (function/branch/loop nodes at minimum). Explain the CFG node/edge model you chose.
- Naming-disguise stripping: canonicalize identifier names (variable renames don't change the
  representation) while PRESERVING call targets and string literals (triggers often live in string
  constants).
- Graceful failure: malformed code must not crash; return parse_ok=False with the error.

CONSTRAINTS: Python 3.10/3.11; verify the correct tree-sitter / tree-sitter-python API for those versions
(the API changed across releases — if unsure, say which version you assumed and tell me to confirm). No
network. Keep the ParsedSnippet shape stable — every later stage consumes it.

ACCEPTANCE: a valid function -> parse_ok=True with a non-empty CFG; `def f(:` -> parse_ok=False without
raising. Include 3–4 example inputs and the expected ParsedSnippet shape.
```

---

## Step 4 — Fill the data pipeline (download, preprocess, synthetic backdoors)

```
CONTEXT: See project block above. Parsing + skeleton exist. Now FILL the four stub scripts under scripts\
so they produce the unified JSONL splits in data\processed\ (schema in the block above).

GOAL: End with per-route JSONL files that every later training/eval step consumes.

DELIVER:
1. scripts\download_all.py — downloads EXACTLY the files in the DATASET MANIFEST above, each into its
   data\raw\<name>\ folder: PyPI top-pypi-packages.min.json; the 3 route-matching VUDENC "plain"
   datasets ONLY (plain_sql, plain_command_injection, plain_remote_code_execution; NOT the 9 GB raw or the 11.8 GB embedded
   files); CrossVul dataset.zip (then Python subset); SecurityEval. The script MUST enforce the 3 GB cap:
   check each file's size before/after download, skip and warn on anything that would push the running
   total over 3 GB, and NEVER fetch the DO-NOT-DOWNLOAD files (CVEfixes, DiverseVul, VUDENC embedded/raw).
   Do NOT invent URLs beyond the manifest — if a manifest URL 404s or its schema differs, stop and tell me
   to web-verify rather than guessing. Handle HTTP errors, resume/partial downloads, and print the final
   per-dataset size + running total.
2. scripts\preprocess.py — reads data\raw\, maps every sample into the unified schema, assigns
   expert_route from CWE (89/78 -> injection; 94/502 -> deserialization; dependency is rule-not-sample
   based), pools across datasets (no single one has enough Python per route), writes
   injection_train/val/test.jsonl, deserialization_train/val/test.jsonl, and a combined router split.
   Include a seed-pair fallback: 4 hand-crafted vulnerable/safe pairs per route that self-inject if any
   class ends up empty, so training never crashes.
3. scripts\synth_backdoors.py — generates N (default 2000) trigger-conditional backdoors by injecting
   payloads into clean Python samples. Cover these trigger families: magic-string, hash-triggered,
   length-triggered, env-var-triggered (plus magic-user SQL and date-triggered exec). Each backdoor
   (label=1) gets a matched clean twin (label=0, half of them hard negatives that keep a harmless
   trigger branch), with a cwe and correct expert_route. Must run offline
   with a bundled fallback clean-code corpus if no input corpus is present. Expose --n.
4. scripts\zip_datasets.py — format-aware zipping of processed data; reject HTML error pages (a failed
   download saved as .json) and avoid recursive zips.

CONSTRAINTS: Report, don't assume, every external schema. Windows paths / PowerShell. Deterministic with
a seed. Print a per-route, per-class row count summary at the end.

ACCEPTANCE: after running all three, data\processed\ holds non-empty injection_*.jsonl and
deserialization_*.jsonl, every line validates against the schema, and class counts print. Give the exact
PowerShell run order and the Get-Content ... | Measure-Object -Line sanity checks.
```

---

## Step 5 — Fill the encoder backbone and experts

```
CONTEXT: See project block above. Parsing + data exist. Now FILL aumoe\experts\base.py, learned.py,
dependency.py, registry.py to implement stage 2 (encoding) and stage 4 (experts) behind one contract.

DELIVER:
1. base.py — BaseExpert abstract contract: predict(parsed_snippet) -> an ExpertVote object (route name,
   label, raw logits/probs, optional per-token signal, optional uncertainty). Define ExpertVote.
2. learned.py — UniXcoder-backed expert: loads microsoft/unixcoder-base, encodes the snippet, a
   classification head on the pooled/[CLS] representation, MC-Dropout support (dropout active at inference
   for N stochastic passes, N from config). Instantiated twice (injection, deserialization) with
   different heads/checkpoints.
3. dependency.py — rule-based expert: checks imported/declared package names against the PyPI top-10k
   allowlist, flags typosquats via Levenshtein distance (config-driven threshold). No neural net.
4. registry.py — build_experts(cfg) factory returning enabled experts keyed by route, reading everything
   from Hydra config.

CONSTRAINTS: Confirm the correct way to load microsoft/unixcoder-base with current transformers (it is a
RoBERTa-style model — state the AutoModel/tokenizer classes; if unsure say so). Config-driven (max_len,
dropout, checkpoint paths, Levenshtein threshold). Keep the BaseExpert contract stable — downstream
depends on it.

ACCEPTANCE: build_experts(cfg) returns three experts; each .predict() on a ParsedSnippet returns a
well-formed ExpertVote (even with randomly-initialized heads, before training).
```

---

## Step 6 — Fill the router / gating network

```
CONTEXT: See project block above. Experts + encoder exist. Now FILL aumoe\router\gating.py for stage 3
(routing).

DELIVER:
- GatingNetwork (MLP head over the UniXcoder [CLS]/pooled representation) producing a 3-way distribution
  over {injection, deserialization, dependency}.
- Noisy top-k gating: tunable Gaussian noise on logits before top-k (top_k and noise std from config);
  return both the selected experts and the full softmax routing_probs (the orchestrator needs the full
  distribution for Shannon entropy).
- Load-balancing loss: the Shazeer importance/load auxiliary loss so experts are used evenly; expose it
  for training, weighted by cfg.router.lb_loss_weight.
- A clean forward() returning routing_probs (full softmax), selected expert indices, and the aux lb_loss.

CONSTRAINTS: Match the Shazeer 2017 formulation — if unsure of the exact importance/load terms, state
your formula explicitly so I can check it against the paper. Config-driven (top_k, noise, lb_loss_weight,
hidden dim). Do not couple routing to a specific expert beyond the shared contract.

ACCEPTANCE: forward() returns routing_probs summing to 1, a top_k selection, and a scalar lb_loss; with
noise disabled the routing is deterministic.
```

---

## Step 7 — Fill the training pipeline

```
CONTEXT: See project block above. Experts, router, and data splits exist. Now FILL aumoe\experts\train.py
(the aumoe-train entry).

DELIVER:
- A loop that reads --config-name (injection | deserialization | router) and trains that component on its
  JSONL split.
- Expert training: fine-tune the UniXcoder head for that route on train, validate on val, save checkpoint
  to the configured path. Handle class imbalance (weighted loss or sampling — pick one and justify)
  because Python per-route data is small.
- Router training: train the gating network with task loss PLUS the load-balancing aux loss on the
  combined split.
- Optional W&B logging, guarded so it runs fine without wandb installed.
- Reproducibility: seed everything from config; log final per-class metrics.

CONSTRAINTS: Single consumer-GPU budget (8GB, ~1–3 hrs/expert) — keep batch/precision sane (mention mixed
precision if it helps). Config-driven; no hardcoded hyperparameters. If metrics are poor, blame data
volume/class balance before architecture. PowerShell run commands.

ACCEPTANCE: `python -m aumoe.experts.train --config-name injection` trains + writes a checkpoint; same for
deserialization; `aumoe-train --config-name router` trains the gate. Each prints val F1 + per-class counts.
```

---

## Step 8 — Fill uncertainty and calibration

```
CONTEXT: See project block above. Trained experts + router exist. Now FILL aumoe\uncertainty\entropy.py
and aumoe\uncertainty\calibrate.py (stage 5).

DELIVER:
1. entropy.py — Shannon entropy over routing_probs; an MC-Dropout aggregator (N=20 stochastic passes on
   active expert(s)) returning mean prediction + predictive uncertainty; an ECE computation over binned
   confidences; a temperature-scaling applier (divide logits by learned temperature).
2. calibrate.py — the calibrate routine: on the val split, fit temperature(s) to minimize NLL/ECE, and
   pick the LOW/HIGH Shannon-entropy thresholds for the fast vs escalation path. Persist temperature +
   thresholds where the orchestrator reads them.

CONSTRAINTS: Target ECE < 5% — but if the calibration set is tiny (deserialization val is ~40 rows,
SecurityEval only 12), say ECE estimates are noisy and must carry that caveat; do NOT overclaim calibration quality.
Config-driven thresholds. Explain how the two entropy thresholds are chosen (e.g. validation quantiles).

ACCEPTANCE: calibrate writes a temperature + low/high thresholds; entropy functions return sane values
(uniform routing -> max entropy; one-hot -> ~0).
```

---

## Step 9 — Fill the Docker sandbox runner

```
CONTEXT: See project block above. Now FILL docker\Dockerfile.sandbox and aumoe\sandbox\docker_runner.py
(stage 6 escalation target).

DELIVER:
1. docker\Dockerfile.sandbox — minimal hardened image (slim Python base, non-root 'nobody' user, no build
   tools, seccomp-friendly) that executes a dropped-in snippet and captures behaviour (stdout/stderr,
   exit code, attempted network/file actions if observable).
2. aumoe\sandbox\docker_runner.py — launches a container with EXACTLY: --network=none --read-only
   --cap-drop=ALL --pids-limit=64 --memory=256m --cpus=0.5 --security-opt=no-new-privileges --user=nobody
   plus a hard 5s timeout; copies the snippet in, runs it, collects a SandboxReport (ran, timed_out,
   exit_code, stdout, stderr, observed_behaviour, error), and always tears the container down. Flags from
   config.

CONSTRAINTS: The code AND report text must state verbatim: "The sandbox is defence in depth, NOT an
absolute security boundary." Fail safe: if Docker is unavailable, return SandboxReport with ran=False and
a clear reason — never crash the pipeline. PowerShell build/run commands (docker build -t
aumoe-sandbox:latest -f docker/Dockerfile.sandbox docker/).

ACCEPTANCE: benign snippet -> ran=True, exit_code=0; infinite loop -> timed_out=True after ~5s; Docker
stopped -> ran=False with a reason.
```

---

## Step 10 — Fill the explainability layer (Captum)

```
CONTEXT: See project block above. Trained experts exist. Now FILL aumoe\xai\captum_ig.py (stage 7).

DELIVER:
- A function that, given a learned expert and a snippet, runs Captum LayerIntegratedGradients on the
  UniXcoder embedding layer against the predicted (malicious) class, aggregates sub-token attributions
  back to readable tokens, and returns a ranked top_tokens list (token, score).
- Handle the baseline input correctly (e.g. pad/zero baseline) and normalize scores for display.

CONSTRAINTS: State the exact Captum API (LayerIntegratedGradients, target layer = the embeddings) and
confirm it matches current Captum; if unsure, say so. The module docstring must say these attributions
are "locally faithful only; correlated features can mislead." Config-driven (which layer, n_steps).

ACCEPTANCE: on a flagged snippet, returns a non-empty ranked top_tokens list whose scores normalize
sensibly; runs on CPU (slow is fine).
```

---

## Step 11 — Fill the orchestrator and CLI (the Verdict pipeline)

```
CONTEXT: See project block above. All stages are implemented. Now FILL aumoe\pipeline\orchestrator.py and
aumoe\pipeline\cli.py to wire the end-to-end scan.

DELIVER:
1. orchestrator.py — scan(code: str) -> Verdict running the full adaptive flow: parse -> encode -> route
   (routing_probs) -> Shannon entropy -> if entropy < LOW: top-1 expert only (fast path); if entropy >
   HIGH: all 3 experts AND the Docker sandbox (slow path); apply MC-Dropout + temperature scaling for
   calibrated confidence; run Captum attribution; map to SAFE / FLAG / QUARANTINE. Verdict MUST include:
   label, calibrated confidence, routing_probs, expert_votes, top_tokens, sandbox_report, reason (naming
   which path fired).
2. cli.py — `aumoe-scan path\to\file.py` prints a readable verdict; --json emits the full Verdict as JSON.

CONSTRAINTS: Load thresholds/temperature/checkpoints from the calibrated config. Fast path must NOT invoke
the sandbox. Degrade gracefully if a checkpoint or Docker is missing (say so in reason, don't crash).
Config-driven throughout. PowerShell usage examples.

ACCEPTANCE: `aumoe-scan clean.py` -> SAFE via fast path, no sandbox; a crafted triggered backdoor ->
FLAG/QUARANTINE with populated top_tokens and sandbox_report; --json emits the full object.
```

---

## Step 12 — Fill the evaluation harness and baselines

```
CONTEXT: See project block above. The scan pipeline works end-to-end. Now FILL aumoe\eval\harness.py (the
aumoe-eval command) and baselines\run_baselines.py.

DELIVER:
1. harness.py — runs the pipeline over named datasets (securityeval, synthetic_backdoors, vudenc,
   crossvul_py, securityeval) and computes F1, precision, recall, ROC-AUC, ECE, FPR, detection latency. Produce a PER-CWE F1
   breakdown table (report appendix). Add --fast (skips Captum, sandbox, MC-Dropout, ~5x faster CPU). Add
   ablation switches: MoE vs single-model, with/without uncertainty, with/without sandbox. Add an
   adversarial-perturbation check (variable rename, dead-code insertion) verifying the Shannon entropy
   signal RISES (delta-entropy).
2. baselines\run_baselines.py — runs Bandit (from the venv) and Semgrep (from the pipx-isolated install,
   invoked as an external command, NOT imported) over the same datasets, emitting comparable
   F1/precision/recall for the comparison table.

CONSTRAINTS: Semgrep must be an external CLI (pipx), never imported into the venv. When numbers are low,
attribute to small Python data volume and class balance before model quality; don't headline small-N F1
without the CWE-mapping caveat. Save results as JSON/CSV. PowerShell run commands.

ACCEPTANCE: `aumoe-eval --fast --datasets securityeval,synthetic_backdoors` prints overall + per-CWE
metrics and writes a results file; both baselines produce comparable metrics; the ablation and
delta-entropy checks emit a table.
```

---

## Step 13 — Fill the Streamlit demo (the 90-second live demo)

```
CONTEXT: See project block above. Pipeline + eval work. Now FILL aumoe\demo\app.py (the aumoe-demo
command).

GOAL: A Streamlit dashboard telling the whole story in ~90 seconds: paste code -> routing -> entropy ->
sandbox -> highlighted tokens -> verdict.

DELIVER:
- A code input box + sample buttons (a clean snippet, a triggered backdoor, a typosquat import). On
  submit, call orchestrator.scan() and display, in order: routing_probs (bar chart over the 3 experts),
  the Shannon entropy value with the LOW/HIGH threshold and which path fired, the expert_votes, the
  sandbox_report (only when the slow path ran), the per-token attribution rendered as highlighted source,
  and the final SAFE/FLAG/QUARANTINE verdict with calibrated confidence and the reason.
- Make escalation visible: clearly show "fast path" vs "sandbox escalation."

CONSTRAINTS: Use a BRIGHT, LIGHT theme — no dark backgrounds. Must run via `aumoe-demo`. Degrade
gracefully if Docker/checkpoints are missing (show a notice, don't crash). State near the sandbox panel
that it is defence in depth, not an absolute boundary.

ACCEPTANCE: `aumoe-demo` launches; the clean sample -> SAFE via fast path; the triggered sample -> high
entropy, sandbox escalation, highlighted trigger tokens, QUARANTINE/FLAG.
```

---

## Step 14 — Fill the test suite

```
CONTEXT: See project block above. All modules are implemented. Now FILL the test files under tests\
(created empty in Step 1) with a pytest suite runnable on CPU without a GPU, Docker, or trained
checkpoints (mock where needed).

DELIVER tests for:
- parsing: valid code parses with a CFG; broken code returns parse_ok=False without raising.
- data schema: every generated JSONL line validates against the unified schema; synth_backdoors produces
  the requested count, all four core trigger families, and a clean twin for every backdoor.
- experts: BaseExpert contract honoured; dependency expert flags a known typosquat and passes a real
  top-10k package.
- router: routing_probs sum to 1; lb_loss is a finite scalar; deterministic with noise off.
- uncertainty: entropy ~0 for one-hot and max for uniform; ECE in [0,1]; temperature scaling monotonic.
- sandbox: with Docker absent, returns ran=False gracefully (mock the docker call).
- orchestrator: fast path does not call the sandbox; slow path does (assert via mocks).
- verdict: label maps correctly to SAFE/FLAG/QUARANTINE; --json output is valid JSON.

CONSTRAINTS: No network, no GPU, no real Docker in CI — mock external calls. Fast suite. PowerShell
command to run (pytest).

ACCEPTANCE: `pytest` passes green on a machine with no GPU, no Docker, and no trained models.
```

---

## Step 15 — Fill docs, honest report sections, and the demo script

```
CONTEXT: See project block above. The system is built, tested, and evaluated. Final step: FILL README.md,
HOWTO_RUN.md, DESIGN.md (created empty in Step 1) and produce the report-ready prose.

DELIVER:
1. README.md + HOWTO_RUN.md — end-to-end setup a fresh teammate can follow: venv creation, pip install -e
   ".[dev]", wandb optional, semgrep via pipx (with the "close and reopen PowerShell" note), docker build,
   full data pipeline, training, calibration, eval, baselines, demo, single-file scan — all in PowerShell,
   in the correct order.
2. DESIGN.md — the architecture writeup: the six-stage pipeline, every key design decision WITH its
   justification (Python-only; UniXcoder over CodeBERT/CodeT5+; top-1 fast / top-3 slow; MC-Dropout over
   deep ensembles; Docker over Firecracker/gVisor; cross-dataset augmentation; seed-pair fallback;
   semgrep-via-pipx; folder-outside-OneDrive).
3. Report-ready prose (plain text, examiner-facing): the THREAT MODEL (in/out of scope, assumed adversary)
   and the HONEST LIMITATIONS paragraph (scans outputs not weights; IG locally faithful only; Docker is
   defence in depth NOT an absolute boundary; synthetic corpus bounded by hand-crafted triggers; small-N
   F1 informative not headline). Plus a literature-review note on the DROPPED datasets (PrimeVul C/C++
   only; CVEfixes future work; SARD unreliable).
4. A 90-second live-demo script: the exact click-by-click narration (paste code -> routing -> entropy ->
   sandbox -> highlighted tokens -> verdict) for the viva.

CONSTRAINTS: Flag anywhere the draft would overstate results or safety to an examiner, and rewrite it
honestly. Do not invent citations or arXiv IDs — mark any citation I must verify. Keep PROJECT_PROMPT.md
as the living source of truth and note what changed.

ACCEPTANCE: a teammate can go from empty folder to running demo using only HOWTO_RUN.md; the threat-model
and limitations prose is paste-ready and honest; the demo script fits in ~90s.
```
