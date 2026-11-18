# AU-MoE — How to Run (end to end)

All commands are **Windows PowerShell**, run from the project folder
(`C:\Users\singa\Downloads\AUMoE_03_10`) with the virtual environment active.
Each step says what success looks like. Do the steps in order.

> Keep the project folder outside OneDrive (OneDrive sync corrupts `.venv`). If your
> Downloads folder is synced by OneDrive, move the project to e.g. `C:\Dev\AUMoE\`.

---

## 0. One-time tools

| Tool | Needed for | Install |
|---|---|---|
| Python 3.10+ (tested 3.14.0) | everything | python.org |
| Docker Desktop | sandbox (Step 7) | docker.com — start it before Step 7 |
| Semgrep (optional) | baseline comparison | `pip install pipx`, `pipx install semgrep`, then **close and reopen PowerShell** |
| W&B (optional) | training charts | `pip install wandb`, `wandb login` |

Semgrep must stay **outside** the project venv (it pins an opentelemetry version that
conflicts with wandb). That is why it is installed with pipx.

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
✅ All tests pass (59). Tests that need processed data are skipped until Step 3 is done.
Shortcut: double-click `scripts\verify_build.bat` (reinstall + pytest → `results\verify_log.txt`).

Optional real-model check (~7 min on CPU, needs the Hugging Face model download):
```powershell
python scripts/smoke_models.py     # or double-click scripts\smoke_models.bat
```
It loads the experts and router, runs full scans and Captum, and trains/exports/calibrates on a
few rows in a temporary folder. Your real checkpoints are not touched. Every step should end `OK`.

## 3. Data

```powershell
python scripts/download_all.py       # skips files that already exist
python scripts/synth_backdoors.py    # 2,000 backdoor/clean rows + 600 typosquat rows
python scripts/preprocess.py         # writes data/processed/*.jsonl and prints a table
python scripts/zip_datasets.py       # optional: data/processed/processed_datasets.zip
```
✅ The table printed by `preprocess.py` shows both `vuln` and `safe` counts for every split:

| Route | Train | Val | Test |
|---|---|---|---|
| injection | 2,316 | 305 | 268 |
| deserialization | 202 | 42 | 43 |
| dependency (router + eval only) | 420 | 90 | 90 |

(With tree-sitter installed the numbers can be slightly higher. See DATASETS.md.)

## 4. Train (GPU recommended; CPU works but is slow)

```powershell
aumoe-train --config-name injection          # ~1-3 h on an 8 GB GPU
aumoe-train --config-name deserialization    # small, ~10-20 min
aumoe-train --config-name router             # frozen encoder, head only: minutes
```
✅ Each run prints `Val F1 (macro)` per epoch and a per-class report, and writes
`checkpoints/injection_best.pt`, `deserialization_best.pt`, `router_best.pt`.

- A val F1 near 1.0 on the first epoch usually means a data problem (check the class
  counts printed at the start), not a great model.
- Rerunning starts from scratch; it does not resume.
- Change settings without editing files: `aumoe-train --config-name injection training.epochs=3 training.batch_size=8`.
- A full-mode scan on CPU takes ~20 s per file (3 UniXcoder models, 20 MC passes, Captum). Use `--fast` or a GPU.
- First run downloads `microsoft/unixcoder-base` (~500 MB) from Hugging Face.

## 4b. No GPU? Train the two experts in Google Colab (free GPU)

Use this instead of the first two `aumoe-train` commands above. The router is small, so
it still trains on your laptop.

**Files (already in the `colab` folder):** `colab_train.ipynb` (the notebook) and
`aumoe_colab_upload.zip` (code, configs and training data, 0.7 MB).

**A. Open the notebook in Colab (browser, most reliable)**
1. Go to https://colab.research.google.com and sign in with your Google account.
2. **File → Upload notebook** → choose `AUMoE_03_10\colab\colab_train.ipynb`.
3. **Runtime → Change runtime type → T4 GPU → Save.**

*(Or in VS Code: install the "Google Colab" extension, open `colab\colab_train.ipynb`,
click **Select Kernel → Colab → New Colab Server → GPU (T4)**. Cells then run on Google's
GPU, but your files are still on your laptop. That's why the notebook uploads the zip.)*

**B. Run the cells top to bottom** (click ▶ on each one and wait for it to finish)

| Cell | What happens | OK when |
|---|---|---|
| 1. Check GPU | shows the GPU name | `Tesla T4` and `CUDA available: True` |
| 2. Upload | click **Choose files** → pick `colab\aumoe_colab_upload.zip` | lists `aumoe`, `configs`, `data` ... |
| 3. Install | installs the project (~1-2 min) | `install OK` |
| 4. Train injection | ~20-40 min, prints `Val F1 (macro)` each epoch | `Saved new best checkpoint` + a report |
| 5. Train deserialization | ~3-5 min | same as above |
| 6. Check + download | browser downloads 2 files (~500 MB each) | both files listed with a size |

**C. Put the files in place**
Move `injection_best.pt` and `deserialization_best.pt` from your browser's Downloads into
`C:\Users\singa\Downloads\AUMoE_03_10\checkpoints\` and **replace** the old files.

**D. Continue on your laptop**
```powershell
.\.venv\Scripts\Activate.ps1
aumoe-train --config-name router
aumoe-export-val
aumoe-calibrate
```

**Tips**
- Keep the Colab tab open while it trains. Free sessions disconnect after ~90 min of
  inactivity or ~12 h total, and everything in `/content` is lost then. Download the
  checkpoints right away.
- Big download stuck? Run the optional **Google Drive** cell, then download from drive.google.com.
- `CUDA out of memory`: change cell 4 to `aumoe-train --config-name injection training.batch_size=8`.
- Changed the code or re-ran `preprocess.py`? Rebuild the zip before uploading:
  ```powershell
  python -c "import zipfile,pathlib as P;z=zipfile.ZipFile('colab/aumoe_colab_upload.zip','w',zipfile.ZIP_DEFLATED);[z.write(p,p.as_posix()) for b in ('aumoe','configs') for p in P.Path(b).rglob('*') if p.is_file() and '__pycache__' not in p.parts];[z.write(f) for f in ('pyproject.toml','README.md')];[z.write(f'data/processed/{r}_{s}.jsonl') for r in ('injection','deserialization') for s in ('train','val')];z.close()"
  ```

## 5. Export validation predictions + calibrate

```powershell
aumoe-export-val       # -> checkpoints/validation_predictions.npz
aumoe-calibrate        # -> checkpoints/calibration.json
```
✅ `aumoe-calibrate` prints a temperature per expert and the low/high entropy thresholds
(25th / 75th percentile of validation routing entropy).

- A warning that ECE is noisy is expected — the deserialization validation set has only
  ~40 rows. Put that caveat in the report.
- Without `calibration.json` the scanner falls back to the thresholds in
  `configs/default.yaml` and says so.

## 6. Scan a file

```powershell
aumoe-scan path\to\file.py            # readable verdict
aumoe-scan path\to\file.py --json     # full Verdict object
aumoe-scan path\to\file.py --fast     # no MC-Dropout / sandbox / Captum
```
✅ Prints `Verdict: SAFE | FLAG | QUARANTINE`, the path taken (fast / standard /
escalated), routing probabilities, each expert's vote, top tokens and the reason.
Exit code: 0 = SAFE, 1 = FLAG, 2 = QUARANTINE.

If a checkpoint is missing, that expert is marked "untrained" and ignored, and the verdict
falls back to FLAG ("manual review") instead of guessing.

## 7. Sandbox (Docker)

Start Docker Desktop, then:
```powershell
docker build -t aumoe-sandbox:latest -f docker/Dockerfile.sandbox docker/
```
✅ `docker image ls aumoe-sandbox` shows the image. The scanner now detonates code on the
escalated path:

- A benign snippet reports `no dangerous behaviour observed`.
- An infinite loop is killed after 5 s (`timed out`).
- A hidden `os.system` / `eval` / `pickle.loads` / network call reports the behaviour and
  which probe call triggered it.

If Docker is not running, scans still work and the report says "sandbox not run".
The sandbox is defence in depth, NOT an absolute security boundary.

## 8. Evaluate

```powershell
aumoe-eval --fast                                    # default test sets
aumoe-eval --fast --ablations                        # MoE vs single model, +/- uncertainty
aumoe-eval --fast --adversarial 50                   # entropy change under renaming/dead code
aumoe-eval --datasets injection_test,securityeval    # full mode (MC-Dropout + sandbox + Captum)
aumoe-eval --fast --limit 50                         # quick smoke run
```
Datasets: `injection_test`, `deserialization_test`, `dependency`, `securityeval`, `vudenc`,
`crossvul_py`, `synthetic_backdoors`. The last three are filtered from the test splits, so
nothing used in training is evaluated.

✅ Prints an overall table and per-CWE tables and saves `results/eval_<time>.json/.csv`.

## 9. Baselines

```powershell
python baselines/run_baselines.py                    # Bandit (+ Semgrep if installed)
python baselines/run_baselines.py --min-severity LOW
```
✅ Prints the same metrics for Bandit/Semgrep and saves `results/baselines_<time>.*`.
Semgrep's `p/python` ruleset needs internet on the first run.

## 10. Demo

```powershell
aumoe-demo
```
✅ A browser tab opens (bright theme). The sample buttons (clean / triggered backdoor /
typosquat / SQL injection) show routing → entropy → path → expert votes → sandbox →
highlighted tokens → verdict. The script for the viva is in DEMO_SCRIPT.md.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `aumoe-export-val` not found | `pip install -e ".[dev]"` again |
| `checkpoint not found ... UNTRAINED` | run Step 4 for that route |
| Router "uniform", always escalates | `checkpoints/router_best.pt` missing → `aumoe-train --config-name router` |
| `Sandbox image 'aumoe-sandbox:latest' not built` | Step 7 |
| `Docker daemon not running` | start Docker Desktop |
| Out of GPU memory | lower `training.batch_size` in `configs/default.yaml` (e.g. 8) |
| Hugging Face download fails | check internet; the model is cached after the first download |
