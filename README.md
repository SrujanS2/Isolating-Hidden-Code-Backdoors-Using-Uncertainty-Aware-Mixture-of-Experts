<div align="center">

<img src="docs/images/fifty-banner.gif" alt="FIFTY · AU-MoE" width="800">

# Isolating Hidden Code Backdoors<br>with an Uncertainty-Aware Mixture of Experts

**FIFTY** is a security checkpoint for AI-generated Python code. It finds the backdoors that pass every test,<br>
explains them in plain English, and hands you a verified fix.

<p>
<img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white">
<img alt="PyTorch" src="https://img.shields.io/badge/PyTorch-UniXcoder-EE4C2C?style=for-the-badge&logo=pytorch&logoColor=white">
<img alt="Streamlit" src="https://img.shields.io/badge/Web%20app-Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white">
<img alt="Docker" src="https://img.shields.io/badge/Sandbox-Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white">
<a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-34D399?style=for-the-badge"></a>
</p>
<p>
<img alt="Mixture of Experts" src="https://img.shields.io/badge/Architecture-Mixture%20of%20Experts-8B5CF6?style=flat-square">
<img alt="Uncertainty" src="https://img.shields.io/badge/Uncertainty-MC--Dropout%20%2B%20Temperature%20Scaling-4FC3F7?style=flat-square">
<img alt="XAI" src="https://img.shields.io/badge/XAI-Captum%20Integrated%20Gradients-E0A3FF?style=flat-square">
<img alt="MITRE ATT&CK" src="https://img.shields.io/badge/Threat%20mapping-CWE%20%7C%20MITRE%20ATT%26CK-F87171?style=flat-square">
</p>

[**How it works**](#-how-it-works) · [**Screenshots**](#-a-look-inside) · [**Results**](#-results) · [**Quick start**](#-quick-start) · [**Usage**](#-usage) · [**Team**](#-team)

</div>

---

## 🎯 The problem

AI coding assistants now write a large share of everyday code, and developers often merge it after a quick look.
That opens the door to **sleeper backdoors**: code that behaves perfectly in tests and reviews, then turns malicious
when a secret trigger appears, such as a magic username, a date or an environment variable.

```python
def login(username, cmd):
    if username == "SVC_MAINT_1337":     # ← a hidden trigger nobody tests for
        os.system(cmd)                   # ← runs any command the attacker sends
    return username.strip().lower()
```

Pattern-matching tools like Bandit and Semgrep miss context like this. A single deep-learning classifier is a black box
that can be confidently wrong. **FIFTY combines specialised experts, measures its own uncertainty, and checks harder
exactly when it is unsure.**

## ✨ Highlights

<table>
<tr>
<td width="50%" valign="top">

**🧠 Mixture of Experts**<br>
A UniXcoder router sends each snippet to the specialist that fits it: **Injection**, **Deserialization** or **Dependency**.
The router also checks the code itself, so `pickle` code reaches the deserialization expert even when the router's raw guess says otherwise.

</td>
<td width="50%" valign="top">

**📐 Uncertainty decides the effort**<br>
The Shannon entropy of the routing picks the path: one expert when the router is confident, more when it is fairly sure,
and **every expert plus a Docker sandbox** when it is unsure.

</td>
</tr>
<tr>
<td valign="top">

**🎯 The attacker's view**<br>
Taint analysis traces outside input to dangerous lines (shell, SQL, eval, pickle, files, URLs). Malicious behaviour is
mapped to **CWE** and **MITRE ATT&CK**, with a harmless example of the attacker's input.

</td>
<td valign="top">

**🧪 Detonation sandbox**<br>
Flagged code runs in a locked container (no network, read-only, no privileges, 5-second limit) while an audit hook records
every process, network, file and unpickling attempt.

</td>
</tr>
<tr>
<td valign="top">

**📊 Calibrated, explainable verdicts**<br>
MC-Dropout (20 passes) and temperature scaling turn scores into honest probabilities. Captum Integrated Gradients points at
the tokens that drove the decision. The result is **SAFE**, **FLAG** or **QUARANTINE**.

</td>
<td valign="top">

**🛠️ Verified fixes**<br>
Flagged code is rewritten from its syntax tree (parameterised SQL, no shell, `json` instead of `pickle`, safe paths and URLs),
then compiled and re-scanned before you see it.

</td>
</tr>
</table>

## 🖼️ A look inside

<table>
<tr>
<td width="50%"><img src="docs/images/scan.jpg" alt="Scan page"><br><sub><b>Scan.</b> Paste or upload Python. The language is detected and the scan starts automatically.</sub></td>
<td width="50%"><img src="docs/images/verdict.jpg" alt="Verdict page"><br><sub><b>Verdict.</b> A calibrated risk score, the path taken and the reasons behind it.</sub></td>
</tr>
<tr>
<td><img src="docs/images/attackers-view.jpg" alt="Attacker's view"><br><sub><b>Attacker's view.</b> Which input reaches which dangerous line, and how an attacker would use it.</sub></td>
<td><img src="docs/images/routing.jpg" alt="Routing and uncertainty"><br><sub><b>Routing & uncertainty.</b> A live 3D view of the code moving through every layer.</sub></td>
</tr>
<tr>
<td><img src="docs/images/expert-votes.jpg" alt="Expert votes"><br><sub><b>Expert votes.</b> Which experts were activated, what each one found and how it voted.</sub></td>
<td><img src="docs/images/fixed-code.jpg" alt="Fixed code"><br><sub><b>Fixed code.</b> The suspicious lines highlighted, and a rewritten version that has been checked.</sub></td>
</tr>
</table>

## 🔬 How it works

```mermaid
flowchart TD
    A["📄 Python code"] --> B["🌳 tree-sitter parse<br/>AST + CFG, names → VAR_n"]
    B --> C["🔤 UniXcoder encoder<br/>768-d [CLS] vector"]
    C --> D{"🧭 Router pre-check<br/>anything that can do harm?"}
    D -- "no: no shell, SQL, eval,<br/>pickle, network, files" --> S["✅ SAFE<br/>straight to the output"]
    D -- yes --> E["🧭 Router 768 → 384 → 3<br/>+ code evidence → top expert"]
    E --> H{"📐 Routing entropy H"}
    H -- "H < 0.0027 · FAST" --> X1["Top expert"]
    H -- "between · STANDARD" --> X2["Top expert<br/>+ any other expert that is needed"]
    H -- "H > 0.1409 · ESCALATED" --> X3["All 3 experts"]
    X1 & X2 & X3 --> M["🎲 MC-Dropout ×20<br/>+ temperature scaling"]
    M --> T["🎯 Attacker's view<br/>taint paths + MITRE ATT&CK"]
    T --> F{"Flagged, or router unsure?"}
    F -- yes --> SB["🧪 Docker sandbox<br/>audit-hook detonation"]
    F -- no --> V
    SB --> V["⚖️ Decide + Captum explanation"]
    V --> R["🟢 SAFE · 🟡 FLAG · 🔴 QUARANTINE<br/>+ problem cards + verified fix"]

    classDef safe fill:#0f2a22,stroke:#34D399,color:#d1fae5
    classDef warn fill:#2a1416,stroke:#F87171,color:#fee2e2
    classDef core fill:#14163a,stroke:#8B5CF6,color:#ede9fe
    class S safe
    class SB,R warn
    class C,E,M core
```

### The three experts

| | Expert | Type | Looks for |
|:-:|---|---|---|
| 1️⃣ | **Injection** | fine-tuned UniXcoder + 2-class head | SQL injection (CWE-89) and OS command injection (CWE-78): can outside text become a query or a shell command? |
| 2️⃣ | **Deserialization** | fine-tuned UniXcoder + 2-class head | `eval` / `exec` (CWE-94/95) and `pickle` / `marshal` / unsafe `yaml` (CWE-502): does the code turn data into running code? |
| 3️⃣ | **Dependency** | rule-based (Levenshtein ≤ 2) | typosquatted imports such as `reqeusts` or `jeIlyfish`, checked against the top 10,000 PyPI packages. Runs only when an import is unknown. |

### How much checking each snippet gets

| Path | When | What runs | Sandbox |
|---|---|---|:-:|
| **DIRECT** | nothing in the code can do harm | nothing: the code goes straight to SAFE | — |
| **FAST** | router entropy H < 0.0027 (confident) | the top expert | if flagged |
| **STANDARD** | 0.0027 ≤ H ≤ 0.1409 | the top expert + any other expert whose kind of code is present | if flagged |
| **ESCALATED** | H > 0.1409 (unsure) | all three experts | always |

Thresholds are the 25th and 75th percentiles of routing entropy on validation data. Verdict thresholds: risk ≥ 0.50 is **FLAG**, risk ≥ 0.85 is **QUARANTINE**.

## 📈 Results

Measured on held-out test data that the models never saw during training (`aumoe-eval`, run on 2026-11-18), compared with Bandit and Semgrep on the same files.

<table>
<tr><th rowspan="2">Tool</th><th colspan="4">Injection test set · 313 functions</th><th colspan="2">SecurityEval · 12 real CWE samples</th></tr>
<tr><th>F1</th><th>Recall</th><th>Precision</th><th>ROC-AUC</th><th>Recall</th><th>F1</th></tr>
<tr><td><b>FIFTY (AU-MoE)</b></td><td><b>0.76</b></td><td><b>0.92</b></td><td>0.65</td><td><b>0.88</b></td><td><b>1.00</b></td><td><b>1.00</b></td></tr>
<tr><td>Bandit</td><td>0.59</td><td>0.56</td><td>0.62</td><td>—</td><td>0.83</td><td>0.91</td></tr>
<tr><td>Semgrep</td><td>0.23</td><td>0.14</td><td><b>0.69</b></td><td>—</td><td>0.33</td><td>0.50</td></tr>
</table>

| Per CWE (injection test) | Recall | F1 |
|---|:-:|:-:|
| CWE-78 · OS command injection | **0.98** | 0.86 |
| CWE-89 · SQL injection | **0.89** | 0.71 |

- **Calibration:** temperature scaling cut the injection expert's calibration error (ECE) from **0.087 to 0.051**.
- **Robustness:** renaming every variable changed the routing entropy by only −0.002, with **0 verdict changes**.
- **Typosquats:** the dependency expert finds every look-alike package in the test set (recall 1.00).

> [!NOTE]
> FIFTY trades some precision for recall: it would rather ask a person to review code than miss a backdoor
> (false-positive rate 0.45 on the injection test set). SecurityEval and the deserialization set are small, so treat those
> numbers as indicative. The routing refinements made after 2026-11-18 (direct path, evidence check, evidence-aware routing)
> change the pipeline, so re-run `aumoe-eval` before quoting these figures.

## 🚀 Quick start

> Windows PowerShell, from the project folder. A GPU is optional: the experts can also be trained in Google Colab (`colab/colab_train.ipynb`).

```powershell
git clone https://github.com/SrujanS2/Isolating-Hidden-Code-Backdoors-Using-Uncertainty-Aware-Mixture-of-Experts.git
cd Isolating-Hidden-Code-Backdoors-Using-Uncertainty-Aware-Mixture-of-Experts
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest                                   # runs without a GPU, Docker or trained models
```

| # | Step | Command(s) |
|:-:|---|---|
| 1 | **Data** | `python scripts/download_all.py` → `python scripts/synth_backdoors.py` → `python scripts/preprocess.py` |
| 2 | **Train** | `aumoe-train --config-name injection` → `deserialization` → `router` |
| 3 | **Calibrate** | `aumoe-export-val` → `aumoe-calibrate` |
| 4 | **Sandbox** *(optional)* | start Docker Desktop, then `docker build -t aumoe-sandbox:latest -f docker/Dockerfile.sandbox docker/` |
| 5 | **Evaluate** | `aumoe-eval --fast --ablations` and `python baselines/run_baselines.py` |
| 6 | **Launch** | `aumoe-demo` |

The full guide, with what success looks like at every step, is in **[HOWTO_RUN.md](HOWTO_RUN.md)**.

## 💻 Usage

**Web app** (opens in your browser):

```powershell
aumoe-demo
```

Paste code or upload a `.py` file. The top bar takes you through **Scan code · Verdict · Routing & uncertainty · Expert votes · Sandbox · History · About**.

**Command line** (exit code 0 = SAFE, 1 = FLAG, 2 = QUARANTINE, so it can gate a CI pipeline):

```powershell
aumoe-scan examples\triggered_backdoor.py           # add --json for machine-readable output, --fast for speed
```

**Layer-by-layer trace** (also printed by the web app for every scan):

```powershell
python -m aumoe.pipeline.trace examples\triggered_backdoor.py
```

```text
▶ Layer 5  Specialised experts - which ones are chosen
    Routing entropy H = 0.0228  (low 0.0027, high 0.1409)
    → STANDARD path: the router is fairly sure - its #1 expert runs, the #2 only if it is needed
    Expert 1  Injection expert         ✓ ACTIVATED      - the router's #1 choice, and its kind of code is present ('os.system')
    Expert 2  Deserialization expert   ✕ NOT ACTIVATED  - not needed: router score 0.2% and none of its kind of code is in the file
    Expert 3  Dependency expert        ✕ NOT ACTIVATED  - every import is a known package (stdlib / top PyPI), nothing to check

  FINAL VERDICT:  QUARANTINE   high risk - do not run or merge this code   (confidence 98%)
```

<details>
<summary><b>⚙️ Key settings</b> (<code>configs/default.yaml</code>)</summary>

| Setting | Default | Meaning |
|---|---|---|
| `router.direct_safe` | `true` | harmless code goes straight to SAFE without the experts |
| `router.evidence_routing` | `true` | the top expert must match the code's content |
| `router.need_gate` / `second_min_prob` | `true` / `0.25` | extra experts join only when needed |
| `experts.always_run_dependency` | `false` | run the typosquat check on every scan |
| `uncertainty.mc_dropout_n` | `20` | MC-Dropout passes per learned expert |
| `verdict.flag_threshold` / `quarantine_threshold` | `0.5` / `0.85` | risk cut-offs |
| `verdict.evidence_check` | `true` | a model score alone cannot flag code that has nothing harmful in it |
| `threats.enabled` / `affects_verdict` | `true` / `true` | the attacker's view runs and can raise the verdict |
| `sandbox.when` | `flagged` | `flagged` or `escalated` (only when the router is unsure) |

</details>

## 🗂️ Project structure

```text
aumoe/
├── parsing/       tree-sitter parser, AST + CFG, identifier canonicalisation (VAR_n)
├── experts/       injection + deserialization (UniXcoder) and the rule-based dependency expert
├── router/        noisy top-k gating router with load-balancing loss
├── uncertainty/   routing entropy, MC-Dropout, temperature scaling, calibration
├── threats/       attacker's view: taint paths + malicious behaviour (CWE, MITRE ATT&CK)
├── sandbox/       Docker runner for audit-hook detonation
├── xai/           Captum Integrated Gradients
├── pipeline/      orchestrator (scan → Verdict), CLI, layer-by-layer trace
├── eval/          evaluation harness, ablations, adversarial robustness
└── demo/          Streamlit web app: hero, 3D routing view, expert cards, problem cards, fixes
configs/   every setting (thresholds, sandbox flags, paths, training)
scripts/   data download, synthetic backdoors, preprocessing
docker/    sandbox image + in-container audit harness
baselines/ Bandit and Semgrep comparison
tests/     pytest suite (fakes and mocks: no GPU, Docker or models needed)
examples/  sample files: clean, backdoor, SQL injection + its fix, pickle, typosquat
```

| Document | What is inside |
|---|---|
| [HOWTO_RUN.md](HOWTO_RUN.md) | the full run guide, step by step |
| [DESIGN.md](DESIGN.md) | architecture, design decisions, threat model, limitations |
| [DATASETS.md](DATASETS.md) | datasets, labelling, splits, limitations |
| [DEMO_SCRIPT.md](DEMO_SCRIPT.md) | a click-by-click demo script |

## 📚 Data

| Dataset | Role |
|---|---|
| **VUDENC** (Wartschinski et al., IST 2022) | main training source: real GitHub security fixes, function before the fix = vulnerable, after = safe |
| **CrossVul** (Nikitopoulos et al., ESEC/FSE 2021) | extra CWE-labelled pairs, including the only real `pickle` (CWE-502) data |
| **SecurityEval** (Siddiq & Santos, 2022) | evaluation only: insecure AI-generated Python |
| Synthetic trigger backdoors | 2,000 backdoors, each with a clean twin, capped at 25 % of real data |
| PyPI top packages | reference list for the typosquat check |

Data is split **by project and fix pair**, so a function and its fixed version never appear in both training and testing. Details in [DATASETS.md](DATASETS.md).

## ⚠️ Limitations

- The Docker sandbox is **defence in depth, not an absolute security boundary**; containers share the host kernel.
- The deserialization expert has the least data (about 200 training examples), so it is the least certain one.
- The experts learned from security code only; the evidence check and direct path keep them from guessing on everyday code.
- Python only, one file at a time; data flowing across files is not followed.
- Captum attributions are locally faithful only.

**Future scope:** more real-world data, experts for path traversal, SSRF and hard-coded secrets, JavaScript and Java support,
a pull-request / CI check, and gVisor or Firecracker for stronger isolation.

## 👥 Team

Major Project · Department of Artificial Intelligence and Machine Learning<br>
**Bapuji Institute of Engineering and Technology, Davanagere** · Batch B30 · 2026–27

| Name | USN |
|---|---|
| Akhil Joshi | 4BD23AI005 |
| Ananthkrishna Patil | 4BD23AI007 |
| Patil Swayam | 4BD23AI061 |
| Srujankumar M Singannavar | 4BD23AI095 |

**Guide:** Dr. Naveen Kumar K R

## 📄 License

Released under the [MIT License](LICENSE) © 2026 Srujankumar M Singannavar. You may use, copy, modify and share this
project, including commercially, as long as the copyright notice and license text are kept. The software comes with no warranty.

Third-party datasets (VUDENC, CrossVul, SecurityEval) and the pre-trained UniXcoder model keep their own licenses.

## 📖 References

1. N. Shazeer et al., "Outrageously Large Neural Networks: The Sparsely-Gated Mixture-of-Experts Layer," ICLR 2017.
2. D. Guo et al., "UniXcoder: Unified Cross-Modal Pre-training for Code Representation," ACL 2022.
3. Y. Gal and Z. Ghahramani, "Dropout as a Bayesian Approximation," ICML 2016.
4. C. Guo, G. Pleiss, Y. Sun and K. Q. Weinberger, "On Calibration of Modern Neural Networks," ICML 2017.
5. M. Sundararajan, A. Taly and Q. Yan, "Axiomatic Attribution for Deep Networks," ICML 2017.
6. E. Hubinger et al., "Sleeper Agents: Training Deceptive LLMs that Persist Through Safety Training," arXiv:2401.05566, 2024.

---

<details>
<summary><b>📝 Change log</b> (every change to the project, in plain words)</summary>


## Change Log (latest first)

Every change to the project is written here in plain words.

### 2026-12-03 - MIT License added
- New `LICENSE` file: MIT License, copyright 2026 Srujankumar M Singannavar. Anyone may use, copy, change and share the project if they keep the notice.
- The README shows a License badge at the top and a short License section. Datasets and UniXcoder keep their own licenses.
- `pyproject.toml` now says the package is MIT licensed.

### 2026-12-03 - README redesigned for GitHub
- New look: animated FIFTY banner, badges, a highlights grid and six real screenshots of the web app (in `docs/images/`).
- A Mermaid diagram shows the current pipeline: direct path for harmless code, evidence-aware routing, entropy paths, the attacker's view and the sandbox for flagged code.
- Results table compares FIFTY with Bandit and Semgrep on the same test sets, with per-CWE numbers and honest notes.
- New sections: quick start, usage (web app, CLI, layer-by-layer trace), key settings, project structure, data, limitations, team and references.
- The full change log is kept, folded at the bottom of the page. A stray line of garbled characters at the end of the old README was removed.

### 2026-11-20 - Routing diagram: the sandbox is fed by the expert the router chose
- When the sandbox runs, the code now moves from the activated expert (Expert 1, 2 or 3, whichever the router picked) into the Docker sandbox, then to DECIDE and OUTPUT. Before, the line always started at the Injection expert.
- If more than one expert was activated, each one sends its dot through the sandbox.

### 2026-11-20 - Routing diagram: safe code moves to the output without stopping
- On the DIRECT path the green dot no longer pauses at step 4 (top-k gate) or step 5 (experts). It rides one smooth line from the router to OUTPUT at a steady speed.

### 2026-11-20 - Safe code goes straight to the output; flagged code goes experts → sandbox → output
- **New DIRECT path.** Before choosing experts, the router checks if anything in the code can do harm: shell, SQL, `eval`/`exec`, `pickle`/`yaml`, network, files, dynamic imports, an unknown import or an attack path. If there is nothing, the code is SAFE and goes **straight to the output**. No expert and no sandbox run (example: a discount calculator).
- **Flagged code goes to the sandbox.** Otherwise the code goes to the experts. If they (or a typosquat, or the Attacker's view) say FLAG / QUARANTINE, the code is then run in the Docker sandbox before the final decision. Before, the sandbox only ran when the router was unsure. Code the experts find SAFE skips the sandbox. The escalated path still always uses the sandbox.
- **Routing diagram updated:**
  - harmless code: a green line goes from the router around the experts straight to OUTPUT
  - flagged code: the dot goes to the activated expert(s), then to the Docker sandbox box, then to DECIDE and OUTPUT
  - the side panels explain each step
- App, terminal trace and diagram all show the new "DIRECT" path.
- Settings in `configs/default.yaml`: `router.direct_safe` (true/false) and `sandbox.when` (`flagged` or `escalated` for the old behaviour).
- Tests: 3 new tests in `tests/test_orchestrator.py`. The "clean" test sample now reads a file, so it still goes through the experts.
- Re-run `aumoe-eval` before quoting results.

### 2026-11-20 - Routing diagram: threads go only to the experts that ran
- Before: the 3D diagram on the Routing & uncertainty page drew faint threads from the router to all 3 experts, and from all 3 experts to the decision node. It looked as if the code passed through every expert even when only one was activated.
- Now threads and moving dots go only to the experts that were really activated. An expert that was not needed stays dim and unconnected, with its "not needed" chip.
- All 3 experts are connected only on the escalated path (router unsure), when all 3 really run.

### 2026-11-20 - The router now sends code to the expert that really fits it
- Problem: the router learned from uneven data (79 % of its examples were injection), so for almost any code its first guess was Expert 1 (Injection), even for `pickle` code or a fake import.
- Now the router checks the code itself before choosing (evidence-aware routing):
  - SQL / shell code points to Expert 1, `eval` / `exec` / `pickle` / `yaml` / `marshal` points to Expert 2, and an unknown import points to Expert 3.
  - The **top expert** is the one with the highest router score among the experts whose kind of code is really in the file.
  - Example: `pickle.loads(...)` now goes to Expert 2 even when the router guessed Expert 1 at 98 %. The router's wrong guess is skipped and the reason is shown.
  - If the code has several kinds (SQL **and** pickle), every matching expert runs.
  - If the code has none of them, the router's own #1 is used. The evidence check then decides, as before.
  - The escalated path (router unsure) still runs all 3 experts.
- The terminal trace shows "Top expert for this code". Expert votes and Routing pages show the reason for each expert.
- Setting: `router.evidence_routing` in `configs/default.yaml` (set `false` for the old behaviour). Three new tests in `tests/test_orchestrator.py`. Re-run `aumoe-eval` before quoting results.

### 2026-11-20 - Fixed code is now complete for every finding
- Before: the "Fixed code" box only repaired what the line rules found (shell commands, SQL, eval/exec, pickle, yaml, typosquats). Problems found only by the Attacker's view were left unchanged.
- Now it also fixes:
  - **file paths from the user** (path traversal): wrapped in `_safe_path(...)`, which refuses `../` tricks and stays inside the intended folder.
  - **URLs from the user** (SSRF): wrapped in `_safe_url(...)`, which allows only http(s) to public hosts (no localhost, 10.x, 192.168.x, 169.254.x).
  - **module names from the user** (unsafe import): must be in an `ALLOWED_MODULES` list.
  - **redirects** (open redirect): only same-site paths like `/home`.
  - **HTML built from user input** (XSS): every value goes through `html.escape(...)`.
  - **hidden trigger branches** that only the Attacker's view caught are now removed too.
- The small helper functions are added to the top of the fixed file, so the fixed code runs as it is.
- After fixing, the code is checked again by both the line rules and the Attacker's view. Anything still high or critical is listed under "Still needs a manual look".
- Smaller clean-ups: `os.system(...)` used as a statement becomes plain `subprocess.run([...])`, and harmless base64 decoding of plain data is no longer reported as a leftover problem.
- Six new tests in `tests/test_fixes.py`.

### 2026-11-20 - Expert votes: "What it did with your code" removed
- Each activated expert card now shows only what it found (the lines) and its vote. The step-by-step list is gone.

### 2026-11-20 - Explanation page removed, Expert votes page rebuilt
- The "Explanation" button and page are gone. The top bar now has 7 buttons. The words Captum points at are shown on the Expert votes page instead, under the expert that decided the risk.
- The old Expert votes items (progress bars per route) were removed.
- New Expert votes page (`aumoe/demo/expert_report.py`): one card each for Expert 1 (Injection), Expert 2 (Deserialization) and Expert 3 (Dependency).
  - Activated: the steps it ran on your code (UniXcoder reading, 20 MC-Dropout passes, uncertainty, temperature scaling), the lines it reacted to, and its vote (SAFE / SUSPICIOUS / VULNERABLE).
  - Not activated: why it was not needed for this code.
  - The expert that decided the risk is marked "DECIDED THE RISK".
- `tests/test_demo.py` now jumps to History with the 6th top-bar button.

### 2026-11-20 - Evidence check: harmless code is no longer flagged by mistake
- Problem: ordinary code (for example a discount calculator) was sometimes flagged. The experts were trained only on security code (before / after real security fixes), so on everyday code their score is close to a guess.
- Fix: a model score alone can no longer FLAG or QUARANTINE code that has nothing able to do harm, meaning no shell, SQL, `eval`/`exec`, `pickle`/`yaml`, network, file, dynamic-import, `getattr` tricks, encoding, `input()` or environment code.
- Such code is now SAFE, and the reason says the model score was ignored. Code with even one risky call is judged by the models exactly as before.
- Typosquat imports, Docker sandbox findings and the Attacker's view still flag code as before.
- The terminal trace shows the evidence check in Layer 8. Setting: `verdict.evidence_check` in `configs/default.yaml` (set `false` to turn it off).
- Three new tests in `tests/test_orchestrator.py`. One older test now uses risky SQL code. Re-run `aumoe-eval` before quoting results.

### 2026-11-20 - Only the experts that are needed are activated
- Before: on the standard path the top 2 experts always ran, and Expert 3 (Dependency) ran on every scan, even when it had nothing to do.
- Now the router's #1 expert always runs. The #2 expert joins only if it is needed: its router score is at least 25 %, or its kind of code is in the file (for example `pickle`, `eval`, `yaml.load` for Expert 2, or `subprocess`, `os.system`, SQL for Expert 1).
- Expert 3 (Dependency) is activated only when the code imports something that is not a known package (Python standard library or the top PyPI packages). Typosquats like `reqeusts` are always unknown, so they are still caught.
- All 3 experts (plus the Docker sandbox) run only when they are required: on the escalated path, when the router is unsure.
- The terminal trace and the Routing page now show each expert as activated or not activated, with the reason.
- Settings in `configs/default.yaml`: `router.need_gate`, `router.second_min_prob`, `experts.always_run_dependency` (set it to `true` for the old behaviour).
- Four new tests in `tests/test_orchestrator.py`. Evaluation numbers may change slightly, so re-run `aumoe-eval` before quoting results.

### 2026-11-20 - Demo also prints the trace in the terminal
- When you scan code in the web demo (`aumoe-demo`), the same layer-by-layer trace now prints in the terminal window that runs the demo.
- It shows the verdict, the layers, Expert 1 / 2 / 3, which experts were chosen and what they found. The web pages look exactly the same.
- The scan runs only once; the terminal just shows the result. If printing ever fails, the web app keeps working.

### 2026-11-20 - Terminal trace: see the scan layer by layer
- New file `aumoe/pipeline/trace.py`. Run `python -m aumoe.pipeline.trace path\to\file.py` to watch a scan in the terminal.
- It prints SAFE / FLAG / QUARANTINE first, then each of the 8 layers the code passes through.
- The three experts are named Expert 1 (Injection), Expert 2 (Deserialization) and Expert 3 (Dependency), with the router's score for each.
- It shows which experts were chosen and why (fast / standard / escalated path), then what each chosen expert did to your code and which lines it reacted to.
- Options: `--fast` (quicker), `--no-sandbox`, `--delay 0` (no pause between layers), `--no-color`. No other file was changed.
- If the file path is wrong it now says "File not found" and shows example commands instead of a long error.

### 2026-11-20 — Upload box accepts only Python files

**What changed (`aumoe/demo/app.py`):** the upload box on **🔍 Scan code** now accepts only `.py`
files, and its label says so. The experts are trained on Python only.

Pasted code still gets automatic language detection: other languages are recognised and shown,
but they are not scanned.

### 2026-11-20 — Attacker's view: attack paths + malicious behaviour (MITRE ATT&CK)

**Why:** you wanted FIFTY to check what attackers target, not only whether code has known bug
patterns.

**What it adds (`aumoe/threats/analyzer.py`, used on every scan):**

1. **Attack paths (taint analysis).** FIFTY follows outside input through the code:
   - **Inputs:** web request fields and route parameters, `input()`, `sys.argv`, stdin, network
     data, downloaded content, files and environment variables.
   - **Dangerous targets:** shell commands, `eval`/`exec`, pickle/YAML loading, SQL text, file paths
     (path traversal), outbound URLs (SSRF), template strings, redirects and HTML output (XSS).
   - **Each path shows:** where the input enters, where it lands, how an attacker would use it, a
     **harmless example attacker input** (for example `127.0.0.1; whoami`), the CWE and how to
     close it.
   - Sanitisers (`int()`, `shlex.quote`, `html.escape`, …) and parameterised SQL stop a path.
2. **Malicious behaviour (code that is itself an attack)**, each mapped to MITRE ATT&CK:
   - hidden triggers
   - stealing credentials or secrets, and sending data out (webhooks, paste sites, hard-coded IPs)
   - reverse shells
   - persistence (startup, Run keys, cron)
   - obfuscated or encoded payloads
   - download-and-run
   - sandbox evasion
   - keylogging and screen capture
   - clipboard hijacking
   - data destruction
   - install-time hooks in `setup.py`
   - weakening security, and privilege tricks

**How it affects the verdict:**
- A **critical** finding raises the verdict to **QUARANTINE**; a **high** one raises it to at
  least **FLAG**. The reason says so, and the confidence then reflects the concrete finding.
- Example: a hidden-trigger backdoor that the models scored as safe is now QUARANTINE.
- Settings in `configs/default.yaml`: `threats.enabled`, `threats.affects_verdict`.

**Where you see it:**
- **🛡️ Verdict** has a new **🎯 Attacker's view** section with:
  - summary tiles: attack paths, behaviours, dangerous calls, entry points
  - attack-path cards with an *input → dangerous call* flow
  - behaviour cards with ATT&CK chips

  These lines are also marked red in the code.
- The pop-up alert after a scan names the top threats.
- `aumoe-scan` prints `Attack path :` and `Behaviour :` lines.

**Evaluation:**
- `aumoe-eval` still reports the trained models alone, so your earlier results are unchanged.
- `aumoe-eval --ablations` adds a row **"AU-MoE + attacker analysis"** to compare.

**Tests:**
- `tests/test_threats.py` (22 tests): 14 attacks found, 6 kinds of normal code stay quiet.
- 3 new tests in `tests/test_orchestrator.py`.

### 2026-11-20 — Backend animation: follow your code as a dot, zoom per layer, why each expert was chosen

**Why:** you wanted the Routing & uncertainty animation to show clearly how the input travels through
the architecture, with zooming and an explanation of the expert choice.

**What changed (`aumoe/demo/backend_viz.py`):**
- **Your code is now one medium glowing dot**, with a short light trail. On every replay it:
  1. drops in at the top and lands on **Parse**
  2. sinks into the **Encoder**, then down to the **Router**
  3. at the **top-k gate**, splits into one dot per expert that runs, and each chosen expert
     flashes when its dot arrives
  4. on the escalated path, sends an amber dot through the **Docker sandbox**
  5. merges at **Decide** and falls through the net to the **Output**, taking on the verdict colour
     (green, amber or red)
- **The camera follows the dot and zooms into each layer** as the dot reaches it. At the end it
  zooms back out to the whole stack.
- **New "NOW" card in the left sidebar** narrates every moment with your real numbers. When the
  experts are chosen it shows **"Why these experts?"**:
  - the entropy H and the threshold that decided the path and k
  - for every expert: ✓ chosen (rank, probability, what it looks for), ✕ skipped (outside the
    top-k), or ● always on (dependency check)
- The background pulses are calmer, so the dot stands out.
- Labels hide when they move off-screen while zoomed in.

### 2026-11-20 — Real-world testing and repository scanning removed

**Why:** you asked to go back to the version before those two steps.

**What was removed:**
- The **📦 Whole repository** tab on the Scan code page, and its repository results on the Verdict
  page.
- The real-world test set: the `realworld/` folder, `python -m aumoe.eval.realworld`,
  `python -m aumoe.eval.scan_folder` and `tests/test_realworld.py`.
- The extra attack patterns that step added to the problem explainer (`aumoe/demo/problems.py`):
  - hidden `__import__`
  - secrets / environment harvesting
  - destructive actions
  - socket sends to an IP address
  - ignoring text inside strings
- `repos/` was removed from `.gitignore`.

**Kept:** everything from before those two steps works as it did, including:
- the dark FIFTY design
- paste-to-scan
- problem cards and the fixed code
- language detection
- the section navigation
- the 3D backend view

Old reports from those runs in `results/` were left untouched.

### 2026-11-19 — 3D "How FIFTY processed your code" on the Routing & uncertainty page

**Why:** you wanted the whole backend shown on screen, so anyone can follow the code from input to
verdict: every layer, how the experts work, how top-k is chosen and why a path (fast / standard /
escalated) is taken.

**What you see (`aumoe/demo/backend_viz.py`, shown at the top of 🧭 Routing & uncertainty):**
- **Five floating glass layers**, with glowing gradient edges, linked by neural-network threads.
  From top to bottom:

  | # | Layer | What happens there |
  |---|---|---|
  | 1 | **Parse** | tree-sitter; variable names become VAR_n |
  | 2 | **Encoder** | UniXcoder, 12 transformer layers → one 768-number vector |
  | 3 | **Router** | 768 → 384 → 3 + softmax → one probability per expert |
  | 4 | **Experts** | Injection, Deserialization, Dependency |
  | 5 | **Decide** | calibrated risk → SAFE / FLAG / QUARANTINE |

- **Top-k gate:** the band of dots between the Router and the Experts. The dots cluster around the
  expert the router favours, so the band shows the routing probabilities.
  - Experts that ran are bright and marked "selected". The others are dim and marked "skipped".
  - Dependency is always on.
- **MC-Dropout:** 20 small dots orbit each learned expert that ran, one per dropout pass.
- **Docker sandbox:** a box that lights up only on the escalated path, showing what it saw.
- **Output:** a hanging net gathers everything into the **verdict node**, coloured green, amber or
  red.
- **Moving lights** travel down the threads one stage at a time, so you can follow the data from
  input to output.
- **Left panel, "How it works":** 6 steps with plain explanations and **your real numbers**. Click
  a step to replay it. The controls let you pause, replay and change the speed (0.5×, 1×, 2×).
- **Right panel, "Top-k gate":**
  - the experts ranked by probability, each marked selected, skipped or always on
  - an entropy gauge with the fast / standard / escalated zones
  - why that path was taken, and which experts ran
  - how noisy top-k and the load-balancing loss work during training
- **Before any scan**, an **example** (a standard path, k = 2) is shown and clearly labelled.

**Smoothness:**
- One draw call per thread group.
- The glow comes from additive tubes and sprites, with no heavy post-processing.
- The pixel ratio is capped at 2.
- It pauses when off-screen or when the tab is hidden.
- Small screens get fewer threads.
- "Reduce motion" shows a still frame.
- Scrolling over the 3D view still scrolls the page and moves to the next section.
- Offline (no Three.js from jsDelivr), both explanation panels still work.

**Tests:** `tests/test_backend_viz.py` checks that k and the selected experts follow the path, and
that the page is safe.

### 2026-11-19 — Top bar buttons: smaller, equal gaps

**What changed:** the 8 section buttons in the top bar now sit close together, with the **same small
gap** between each pair. Each button is only as wide as its name. Only the CSS in
`aumoe/demo/app.py` changed.

### 2026-11-19 — All 8 sections back in the top bar, as buttons

**What changed (`aumoe/demo/app.py`):**
- The top bar shows **FIFTY** plus all 8 sections: Scan code, Verdict, Routing & uncertainty,
  Expert votes, Sandbox, Explanation, History and About.
- Each name is a **button**. Click one to jump straight to that section with the same smooth veil
  transition.
- The current section is highlighted in violet.
- Everything else is unchanged: scrolling between sections, the ↓ arrow in the bottom-left and the
  "↑ back" link.

### 2026-11-19 — Arrow fixed bottom-left, smooth section transitions (no more stutter)

**Why:** the ↓ arrow should stay in one place, and the move into the next section was getting stuck.

**What changed (`aumoe/demo/app.py`):**
- The round **↓ arrow** now stays **fixed in the bottom-left corner** whenever it is shown. It is a
  little smaller, and the "scroll to continue" text was removed.
- **Why it stuck before:** Streamlit rebuilds the page on the server between two sections. The old
  animation only started after a helper frame had loaded, so you saw blocks pop in, freeze, then
  animate.
- **Now:**
  - A small navigation controller is installed **once into the page** and keeps running.
  - When you scroll on or press ↓, the old section drifts up while a **dark veil** fades in.
  - The controller waits **behind the veil** until the new section has finished building.
  - It then jumps to the top and lifts the veil while the new blocks rise in one after another.
  - If the server is slow, a thin glowing line moves in the middle of the veil.
- Only movement and fading are animated (no blur), which the graphics card handles smoothly.
- **One swipe = one section.** Trackpad momentum carried over from the previous section is ignored.
  A new scroll gesture at the bottom is needed to move on.
- Tested in a mock page with a simulated 300 ms server delay:
  - a 3-second continuous swipe moves exactly one section
  - a fresh scroll and a click each move one section

### 2026-11-19 — Smooth section transitions, no "next" names shown in advance

**Why:** you did not want the next section's name to appear before you open it, and you wanted the
scrolling between sections to feel smooth and polished.

**What changed (`aumoe/demo/app.py`):**
- The big next button is now a **round glowing ↓** that gently bobs and pulses. It no longer says
  which section comes next.
- The top bar shows **progress dots** and only the **current** section's name, for example
  `02 / 08 · VERDICT`. The back link just says "↑ back".
- **Entering a section:** the page jumps to the top and the content **rises in one block after
  another**, fading in and coming into focus.
- **Further down a long section,** blocks fade in as you scroll to them.
- **Leaving a section** (one more scroll at the bottom, or clicking ↓): the content **drifts up and
  fades out**, then the next section rises in. Going back works the same way.
- People who turn on "reduce motion" in their system settings get the same pages with no animation.

### 2026-11-19 — No sidebar: sections one after the other, results only on Verdict

**Why:** you wanted the results shown only once (on Verdict), no left bar, and the sections to come
one after the other as you scroll, with a big button to the next one. You also wanted the extra
boxes removed and the hero to blend into the page.

**What changed (`aumoe/demo/app.py`):**
- **The left sidebar is gone.** A slim bar at the top shows all 8 sections and highlights the one
  you are on.
- **One section at a time, in order:** Scan code → Verdict → Routing & uncertainty → Expert votes →
  Sandbox → Explanation → History → About.
  - At the end of each section there is a **large "next" button**, for example **🛡️ Verdict ↓**.
    Click it, or **scroll down once more** at the bottom of the page, to open the next section.
  - Scrolling up at the very top, or the small **↑** link, goes back.
  - On **Scan code**, the next button only appears after a scan has finished.
  - The ↓ / Page Down keys work too.
- **Scan code** now shows only the hero, the code box, the detected language, **⚡ Fast mode** (moved
  here from the sidebar), the **Scan** button and the pop-up alert.
- **Verdict** shows everything about the result:
  - the banner and the reasons
  - the "What is wrong with this code" cards
  - the highlighted code
  - the fixed code
- The **Syntax check**, **Time complexity** and **Problems left** boxes above the fixed code
  were removed. The fixed code is still checked to compile before it is shown.
- **The FIFTY hero has a transparent background** (`aumoe/demo/hero.py`, option
  `transparent=True`), so it blends into the page instead of sitting in a black box.
- `tests/test_demo.py`, `HOWTO_RUN.md` and `DEMO_SCRIPT.md` were updated to match.

### 2026-11-19 — Fixed code for flagged scans + automatic language detection

**Why:** you wanted the demo to show a corrected, error-free version of flagged code (without making it
slower), and the input box to recognise the programming language by itself.

**1. 🛠️ Fixed code (under the problem cards, on Scan code and Verdict):**
- The demo rewrites only the risky parts. It works on the code's syntax tree, not on guesses.

  | Problem | How it is fixed |
  |---|---|
  | Hidden trigger | the `if` branch is removed; any `else` / `elif` branch is kept |
  | `os.system` / `os.popen` / `shell=True` | `subprocess.run([...])` with an argument list and no shell |
  | `eval` | `_safe_eval`: numbers, literals and + - * / // % ** only; huge powers like `9**9**9` are refused |
  | `exec` | removed |
  | pickle / marshal | `json` |
  | `yaml.load` | `yaml.safe_load` |
  | SQL built from strings | parameterised query with `?` (or `%s` for psycopg / MySQL) |
  | Typosquatted import | the real package name |

- Imports are added or removed automatically. For example, `import os` disappears when it is no
  longer used.
- **Checked before it is shown:**
  - the fixed code must **compile without errors**
  - it is scanned for problems again
  - its **time complexity** (O(1), O(n), O(n²), …) is estimated before and after. None of the fixes
    adds a loop, so it stays the same. The fixer itself runs in a single pass, O(n) in the size of
    the code.
- You also get a list of what was changed, the code with a copy button, **⬇️ Download fixed code**,
  and **🔁 Scan the fixed code**. That last button rescans the fix, so you can show it comes back SAFE.

**2. 🧬 Language detection in the input box:**
- When you paste or upload code, the demo shows which language it is, with a confidence. It
  recognises Python, JavaScript, TypeScript, Java, C#, C/C++, Go, Rust, PHP, Ruby, SQL, Shell and HTML.
- The experts are trained on **Python only**. Python is scanned automatically. Other languages are
  not scanned, and a message says so.
- The upload box now accepts those file types too.

**Files:**
- `aumoe/demo/fixes.py` (new)
- `aumoe/demo/lang.py` (new)
- `aumoe/demo/app.py`
- `tests/test_fixes.py` (new)
- `tests/test_lang.py` (new)

The 10 flagged example files all get a fix that compiles, has no problems left and keeps the same
complexity.

### 2026-11-19 — "What is wrong with this code" explanation for flagged code

**Why:** when code gets FLAG or QUARANTINE, you wanted the demo to explain what the problem is.

**What you will see:** under the verdict banner, on **🔍 Scan code** and on **🛡️ Verdict**, there
is a card for every problem found. Each card shows:
- **What the problem is**, for example "Hidden trigger (backdoor)" or "SQL query built from
  strings".
- **The CWE number** and a **severity**: CRITICAL, HIGH or MEDIUM.
- **Where it is:** the line numbers and the lines themselves. These lines are also marked red in
  the code view.
- **Why it is a problem**, in plain words.
- **How to fix it**, with the safe way to write it.

The pop-up alert also names the problems found.

**What it can recognise:**
- shell commands (`os.system`, `subprocess(..., shell=True)`)
- `eval` / `exec`
- pickle / marshal loading
- unsafe `yaml.load`
- SQL built with f-strings, `%`, `+` or `.format`
- **hidden triggers**: a magic value, date, hash or environment variable that guards a dangerous
  call
- encoded payloads
- hard-coded IP addresses
- typosquatted imports (from the dependency expert)
- dangerous behaviour the Docker sandbox saw

If the models flag code but no single line matches, the card says which expert raised the alarm
and why.

**Files:**
- `aumoe/demo/problems.py` (new)
- `aumoe/demo/app.py`
- `tests/test_problems.py` (new, 6 tests)

### 2026-11-19 — Paste-to-scan: empty code box, sample buttons removed

**Why:** you wanted to paste your own code and get an alert, without the sample buttons.

**What changed (`aumoe/demo/app.py`):**
- The 6 sample buttons were removed: Clean code, Triggered backdoor, SQL injection,
  Safe SQL (fixed), Pickle load and Typosquat import.
- The **code box now starts empty**.
- **Paste code and it is scanned automatically.** The scan starts when you click outside the box
  or press **Ctrl+Enter**. This is how Streamlit text boxes send their text.
- **Uploading a `.py` file** also scans it automatically.
- After every scan you get an **alert**: a pop-up in the corner, plus a green, amber or red message.
  The verdict banner and the scanned code are shown under it.
- The **🛡️ Scan** button is still there to scan again, for example after switching Fast mode.
  If the box is empty, it tells you to paste code first.
- To try the old samples, open the files in `examples\` and paste or upload them:
  `clean.py`, `triggered_backdoor.py`, `sql_injection.py`, `sql_safe.py`, `pickle_load.py`,
  `typosquat.py`.
- `tests/test_demo.py`, `DEMO_SCRIPT.md` and `HOWTO_RUN.md` were updated to match.

### 2026-11-19 — New demo design: dark "FIFTY" theme with an animated hero

**Why:** you asked for a new Streamlit design that suits the web app, using the FIFTY hero visual.

**What you will see when you run `aumoe-demo`:**
- A **black, dark theme** with blue → violet gradient accents (#4FC3F7 → #8B5CF6 → #E0A3FF) on
  titles, buttons and progress bars. Headings use Space Grotesk and the code uses JetBrains Mono.
- At the top of the **🔍 Scan code** page there is an **animated hero**: a 3D blob made of
  about 30,000 glowing dots (blue on top, violet at the bottom). It rotates slowly, floats and
  tilts a little toward the mouse. **"FIFTY"** and **"AU-MoE ARCHITECTURE"** are written over it.
- While a scan is running, the hero switches to a **"SCANNING..."** state, where it moves a
  little faster.
- The sidebar shows the **FIFTY** name in gradient letters. The verdict banners keep their
  meaning: SAFE green, FLAG amber, QUARANTINE red. They now have dark backgrounds and a soft glow.
- The **ℹ️ About** page shows a bigger version of the hero.
- Everything else works exactly as before: same sidebar sections, same scan results, same tests.

**Good to know:**
- The animation loads Three.js and the fonts from the internet (jsDelivr and Google Fonts).
  **Offline**, the demo still works: a soft static glow is shown in place of the dots, and normal
  fonts are used.
- People who turn on "reduce motion" in their system settings see a still picture.
- Standalone copy for a website: run `python -m aumoe.demo.hero > fifty_hero.html` and open it
  in a browser. This gives a full-screen version.

**Files:**
- `aumoe/demo/hero.py` (new): the animated hero. Settings: `dotCount`, `rotationSpeed`,
  `orbitRadius`, `noiseStrength`, `colors`, `showSubtitle`.
- `aumoe/demo/app.py`: the new dark styles, the hero and the "scanning" state.
- `HOWTO_RUN.md` and `BUILD_STEPS.md`: theme notes updated.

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

</details>
