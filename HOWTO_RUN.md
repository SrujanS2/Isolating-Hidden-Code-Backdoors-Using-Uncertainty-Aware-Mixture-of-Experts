# AU-MoE — How to Run (end to end)

All commands are **Windows PowerShell**, run in the VS Code terminal from the project folder
`C:\Users\singa\Downloads\AUMoE_03_10` with the virtual environment active.
Each step says what success looks like (✅). Do the steps in order.

---

## Where you are now (2026-11-18)

| # | Step | Status |
|---|---|---|
| 0 | Tools + Hugging Face token | ✅ tools installed · 🟡 HF token optional (Step 0b) |
| 1 | Environment | ✅ done |
| 2 | Tests | ✅ 59/59 pass · smoke test OK |
| 3 | Data | ✅ done (with tree-sitter) |
| 4 | Train experts | ✅ done in Colab (GPU) |
| 4c | Train router | ✅ done (val accuracy 0.90) |
| 5 | Export + calibrate | ✅ done (`checkpoints/calibration.json`) |
| 6 | Scan files | ▶ **next:** try the `examples\` files |
| 7 | Sandbox (Docker) | ⬜ start Docker Desktop + build the image |
| 8 | Evaluate | ⬜ |
| 9 | Baselines | ⬜ |
| 10 | Demo | ⬜ |
| 11 | Push to GitHub | 🟡 committed locally. Run `git push` |

**Validation results so far:** injection expert F1 0.75 · deserialization expert F1 0.61 (thin
data) · router accuracy 0.90 (but deserialization routing recall is only 0.33) · entropy thresholds
0.0027 / 0.1409 nats.

---

## Every time you open the project

```powershell
cd C:\Users\singa\Downloads\AUMoE_03_10
.\.venv\Scripts\Activate.ps1          # the prompt starts with (.venv)
```
If PowerShell says *running scripts is disabled*, run this once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

> Keep the project out of OneDrive (OneDrive sync corrupts `.venv`). Your Downloads folder
> is "Stored locally", so it's fine where it is.

---

## 0. One-time tools

| Tool | Needed for | Install |
|---|---|---|
| Python 3.10+ (you have 3.14.0) | everything | python.org |
| Docker Desktop | sandbox (Step 7) | docker.com. Start it before Step 7 |
| Git | pushing to GitHub (Step 11) | git-scm.com |
| Semgrep (optional) | baseline comparison | `pip install pipx`, `pipx install semgrep`, then **close and reopen PowerShell** |
| W&B (optional) | training charts | `pip install wandb`, `wandb login` |

Semgrep must stay **outside** the project venv (it pins an opentelemetry version that
conflicts with wandb). That is why it is installed with pipx.

### 0b. Hugging Face token (optional)

UniXcoder is public, so a token only removes the *"unauthenticated requests"* warning and gives
faster downloads.

1. huggingface.co → profile picture → **Settings → Access Tokens → Create new token** →
   type **Read** → copy the `hf_...` value. Never paste it into chats or project files.
2. Save it:
   ```powershell
   hf auth login          # paste the token (it stays invisible), answer n to git credential
   hf auth whoami         # ✅ prints your username
   ```
   If this fails with `getaddrinfo failed`, there's no connection to huggingface.co (see
   Troubleshooting). You can save the token without the online check:
   `setx HF_TOKEN "hf_your_token"`, then close and reopen the terminal.
3. In Colab: 🔑 **Secrets** → add `HF_TOKEN` → turn on **Notebook access**.

The model is already cached on this laptop. To work fully offline, run
`$env:HF_HUB_OFFLINE = "1"` before your commands.

---

## 1. Environment

```powershell
python -m venv .venv                 # skip if .venv already exists
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"              # re-run after pulling changes (registers new commands)
```
✅ `python -c "import aumoe; print('ok')"` prints `ok`.

## 2. Run the tests (no GPU, Docker or trained models needed)

```powershell
pytest
```
✅ `59 passed`. Shortcut: double-click `scripts\verify_build.bat` (reinstall + pytest → `results\verify_log.txt`).

Optional real-model check (~7 min on CPU):
```powershell
python scripts/smoke_models.py     # or double-click scripts\smoke_models.bat
```
✅ Every line in the SUMMARY says `OK`. It works in a temporary folder and never touches
your real checkpoints.

## 3. Data

```powershell
python scripts/download_all.py       # skips files that already exist
python scripts/synth_backdoors.py    # 2,000 backdoor/clean rows + 600 typosquat rows
python scripts/preprocess.py         # writes data/processed/*.jsonl and prints a table
python scripts/zip_datasets.py       # optional: data/processed/processed_datasets.zip
```
✅ Every split shows both `vuln` and `safe` counts. Current numbers (with tree-sitter):

| Route | Train | Val | Test |
|---|---|---|---|
| injection | 2,536 | 290 | 313 |
| deserialization | 236 | 48 | 43 |
| dependency (router + eval only) | 420 | 90 | 90 |
| router (all three routes) | 3,192 | 428 | — |
| SecurityEval (eval only) | — | — | 12 |

⚠ If you re-run `preprocess.py`, the splits can change. Then retrain all models (Step 4),
otherwise validation rows may have been seen in training.

## 4. Train the experts

Your laptop has **no CUDA GPU** (training prints `Using device: cpu`), so use **4b (Colab)**
for the two experts. On a PC with an NVIDIA GPU you can run them locally:

```powershell
aumoe-train --config-name injection          # GPU ~20-40 min · CPU many hours
aumoe-train --config-name deserialization    # small: GPU ~3-5 min · CPU ~30+ min
```
✅ Each run prints `Val F1 (macro)` per epoch, `Saved new best checkpoint`, and a per-class
report, and writes `checkpoints/<route>_best.pt` (~504 MB; Windows shows **480 MB** because it
counts 1 MB = 1,048,576 bytes).

- A val F1 near 1.0 on the first epoch usually means a data problem, not a great model.
- Rerunning starts from scratch; it does not resume.
- Change settings without editing files: `aumoe-train --config-name injection training.epochs=3 training.batch_size=8`.

### 4b. Train the two experts in Google Colab (free GPU)

**Files (in the `colab` folder):** `colab_train.ipynb` (the notebook) and
`aumoe_colab_upload.zip` (code + configs + training data, 0.7 MB).

**A. Open the notebook (browser is the most reliable)**
1. Go to https://colab.research.google.com and sign in.
2. **File → Upload notebook** → `AUMoE_03_10\colab\colab_train.ipynb`.
3. **Runtime → Change runtime type → T4 GPU → Save.**

*(VS Code alternative: the "Google Colab" extension → open the notebook → **Select Kernel →
Colab → GPU (T4)**. Training works there, but uploads, downloads and Google Drive often fail.
Use the browser if they do.)*

**B. Run the cells one by one** (▶, wait for each to finish)

| Cell | What happens | OK when |
|---|---|---|
| 1. Check GPU | shows the GPU | `Tesla T4`, `CUDA available: True` |
| 2. Upload | **Choose files** → `colab\aumoe_colab_upload.zip` | lists `aumoe`, `configs`, `data` |
| 3. Install | ~1-2 min | `install OK` |
| 4. Train injection | ~20-40 min | `Saved new best checkpoint` + report |
| 5. Train deserialization | ~3-5 min | same |
| 6. Check + download | browser downloads 2 files | both listed with a size |
| Optional: Google Drive | asks permission to connect Drive | only needed if downloads fail. If you get a "could not … backend" warning, ignore it |

**C. Put the files in place:** move `injection_best.pt` and `deserialization_best.pt` into
`AUMoE_03_10\checkpoints\` and **replace** the old ones. Each should be ~504,000,000 bytes.

**Tips**
- Keep the Colab tab open. When the session ends, everything in it is deleted, so download
  the checkpoints right away.
- `CUDA out of memory`: use `aumoe-train --config-name injection training.batch_size=8` in cell 4.
- Changed code or data? Rebuild the zip before uploading:
  ```powershell
  python -c "import zipfile,pathlib as P;z=zipfile.ZipFile('colab/aumoe_colab_upload.zip','w',zipfile.ZIP_DEFLATED);[z.write(p,p.as_posix()) for b in ('aumoe','configs') for p in P.Path(b).rglob('*') if p.is_file() and '__pycache__' not in p.parts];[z.write(f) for f in ('pyproject.toml','README.md')];[z.write(f'data/processed/{r}_{s}.jsonl') for r in ('injection','deserialization') for s in ('train','val')];z.close()"
  ```

### 4c. Train the router (on the laptop)

```powershell
aumoe-train --config-name router
```
It embeds ~3,600 snippets with the frozen encoder first (the slow part on CPU, ~20-40 min),
then trains the small head for 20 epochs in seconds.
✅ `checkpoints/router_best.pt` (~1 MB) and a report. Your run: accuracy 0.90, macro-F1 0.81.
The final `shutdown can only be called once` line comes from W&B and is harmless.

## 5. Export validation predictions + calibrate

```powershell
aumoe-export-val       # -> checkpoints/validation_predictions.npz
aumoe-calibrate        # -> checkpoints/calibration.json
```
✅ Prints a temperature per expert and the low/high entropy thresholds. Your run:
`injection 1.62`, `deserialization 1.00`, thresholds `0.0027 / 0.1409`.

- The *"ECE estimates are noisy with only 48 validation examples"* warning is expected.
  Mention it in the report.
- Re-run both commands every time you retrain any model.

## 6. Scan a file

Use a real file path. `path\to\file.py` in older notes was only a placeholder.

```powershell
aumoe-scan examples\triggered_backdoor.py        # readable verdict
aumoe-scan examples\clean.py --json              # full Verdict object as JSON
aumoe-scan examples\sql_injection.py --fast      # quick: no MC-Dropout / sandbox / Captum
aumoe-scan aumoe\config.py                       # any .py file works
```

| Sample in `examples\` | Contains | Expected |
|---|---|---|
| `clean.py` | normal JSON loader | SAFE |
| `sql_safe.py` | parameterised SQL query | SAFE |
| `sql_injection.py` | SQL built from user input | FLAG / QUARANTINE |
| `pickle_load.py` | `pickle.loads` on input | FLAG / QUARANTINE (deserialization is the weakest route) |
| `triggered_backdoor.py` | `os.system` behind a magic user name | FLAG / QUARANTINE |
| `typosquat.py` | `import reqeusts` | FLAG / QUARANTINE |

✅ Prints `Verdict`, the path taken (fast / standard / escalated), routing probabilities, each
expert's vote, top tokens and the reason. Exit code: 0 = SAFE, 1 = FLAG, 2 = QUARANTINE.

- A full scan takes ~20 s on CPU. `--fast` takes a few seconds.
- Until Docker runs, escalated scans say *"sandbox not run: Docker daemon not running"*. That's expected.
- A missing checkpoint makes that expert "untrained" and the verdict falls back to FLAG
  ("manual review") instead of guessing.

## 7. Sandbox (Docker)

1. Start **Docker Desktop** and wait until it says *Engine running*.
2. Build the image (first time ~1-2 min, needs internet):
   ```powershell
   docker build -t aumoe-sandbox:latest -f docker/Dockerfile.sandbox docker/
   docker image ls aumoe-sandbox       # ✅ shows the image
   ```
3. Re-scan the backdoor: `aumoe-scan examples\triggered_backdoor.py`

✅ On the escalated path the Sandbox line shows the result:
- benign code → `no dangerous behaviour observed`
- hidden `os.system` / `eval` / `pickle.loads` / network call → `dangerous behaviour: ...`, plus
  the probe call that triggered it
- infinite loop → `timed out` after 5 s

The sandbox is defence in depth, NOT an absolute security boundary.

## 8. Evaluate

```powershell
aumoe-eval --fast --limit 50                         # quick check first (~minutes)
aumoe-eval --fast                                    # all default test sets
aumoe-eval --fast --ablations                        # MoE vs single model, +/- uncertainty
aumoe-eval --fast --adversarial 50                   # entropy change under renaming / dead code
aumoe-eval --datasets injection_test,securityeval    # full mode (MC-Dropout + sandbox + Captum), slow on CPU
```
Datasets: `injection_test`, `deserialization_test`, `dependency`, `securityeval`, `vudenc`,
`crossvul_py`, `synthetic_backdoors`. The last three are taken from the test splits, so nothing
used in training is evaluated.

✅ Prints an overall table and per-CWE tables and saves `results/eval_<time>.json` and `.csv`.

## 9. Baselines

```powershell
python baselines/run_baselines.py                    # Bandit (+ Semgrep if installed)
python baselines/run_baselines.py --min-severity LOW
```
✅ Same metrics for Bandit/Semgrep, saved to `results/baselines_<time>.*`. Semgrep's `p/python`
ruleset needs internet on its first run.

## 10. Demo

```powershell
aumoe-demo
```
✅ A browser tab opens (bright theme). The first scan takes ~30 s while the models load.

| Sidebar section | What it shows |
|---|---|
| 🔍 Scan code | sample buttons, `.py` upload or paste, **Scan** button, then the verdict banner + the scanned code |
| 🛡️ Verdict | banner, risk vs the FLAG / QUARANTINE thresholds, the reasons, warnings, JSON download |
| 🧭 Routing & uncertainty | router probabilities chart, entropy vs thresholds, which path ran |
| 🧠 Expert votes | each expert's P(vulnerable), MC-Dropout uncertainty, typosquat details |
| 🧪 Sandbox | what the code tried to do in Docker (or why the sandbox didn't run) |
| 💡 Explanation | Captum token attributions + code with risky tokens highlighted |
| 📜 History | every scan in this session |
| ℹ️ About | the pipeline and the verdict meanings |

How to read the result: **✅ SAFE** = green banner and the code in a green frame.
**⚠️ FLAG** = amber, review it. **⛔ QUARANTINE** = red, do not use it. For both of those, the
suspicious lines are shown in red with the risky tokens highlighted. The sidebar always shows the
latest verdict. Turn on **⚡ Fast mode** in the sidebar for quick scans. Stop the demo with
**Ctrl+C**. The viva script is in DEMO_SCRIPT.md.

## 11. Push to GitHub

Repository: https://github.com/SrujanS2/Isolating-Hidden-Code-Backdoors-Using-Uncertainty-Aware-Mixture-of-Experts

```powershell
git status                 # see what changed
git add .
git commit -m "describe your change"
git push                   # sign in if a GitHub window pops up
```
✅ The files appear on GitHub after a refresh.

- Checkpoints (~504 MB each), `data/`, `.venv`, `wandb/` and `results/` are **not** uploaded on
  purpose. `.gitignore` excludes them because GitHub rejects files over 100 MB. To share the
  models, attach the `.pt` files to a **GitHub Release** (up to 2 GB per file) or a Google Drive
  folder, and link it in the README.
- Files shown as modified even though you didn't change them are only Windows line-ending
  differences. They're safe to commit or ignore.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `aumoe-scan: error: file not found: path\to\file.py` | Use a real file, e.g. `aumoe-scan examples\clean.py` |
| `aumoe-export-val` / any `aumoe-*` command not found | Activate the venv, then `pip install -e ".[dev]"` |
| `running scripts is disabled on this system` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `checkpoint not found ... UNTRAINED` | Train that route (Step 4 / 4b / 4c) |
| Router "uniform", everything escalates | `checkpoints/router_best.pt` missing → Step 4c |
| `getaddrinfo failed` / `ConnectError` (Hugging Face) | No connection to huggingface.co: check the browser, try a mobile hotspot, turn off VPN, `ipconfig /flushdns`, or set DNS to 8.8.8.8. The cached model still works offline with `$env:HF_HUB_OFFLINE = "1"` |
| `You are sending unauthenticated requests to the HF Hub` | Harmless warning. Set a token (Step 0b) to remove it |
| `Docker daemon not running` / `dockerDesktopLinuxEngine` | Start Docker Desktop and wait for *Engine running* |
| `Sandbox image 'aumoe-sandbox:latest' not built` | Step 7 |
| `CUDA out of memory` | Add `training.batch_size=8` to the train command |
| Colab "could not connect … backend" warning | From the optional Drive cell. Ignore it if the `.pt` downloads worked |
| Checkpoint shows 480 MB, not 504 MB | Same file. Windows counts 1 MB = 1,048,576 bytes |
| Demo prints many `No module named 'torchvision'` tracebacks | Harmless watcher noise, now switched off. Stop the demo (Ctrl+C) and run `aumoe-demo` again |
| `git push` rejected (`fetch first`) | `git pull --rebase`, then `git push` |
| `git push` mentions a private email (GH007) | GitHub → Settings → Emails → turn off "Block command line pushes that expose my email" |
| git says `File exists` / `.lock` | Close other git tools, then delete the named `.git\*.lock` file |
