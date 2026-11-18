# AU-MoE — Design

## 1. Problem

LLM coding assistants produce Python that developers paste in with light review. A
**backdoor** in such code compiles, passes tests and review, and only misbehaves when a
trigger appears (magic value, date, environment flag, input length). AU-MoE treats
generated code as **untrusted until analysed** and spends expensive analysis only where
the model is uncertain.

## 2. Pipeline

| Stage | Module | What happens |
|---|---|---|
| 1. Parse | `aumoe/parsing/tree_sitter_py.py` | tree-sitter AST + networkx CFG. Identifiers renamed to `VAR_n`; call targets, attributes, imports and string literals kept (triggers live in literals). |
| 2. Encode | UniXcoder (`microsoft/unixcoder-base`, 125M) | First-token ([CLS]) representation of the canonical token stream (max 512 tokens). |
| 3. Route | `aumoe/router/gating.py` | MLP gate over a **frozen** UniXcoder → softmax over {injection, deserialization, dependency}. Noisy top-k + Shazeer load-balancing loss during training. |
| 4. Experts | `aumoe/experts/` | Injection + deserialization: fine-tuned UniXcoder + 2-class head. Dependency: rule-based typosquat check. |
| 5. Uncertainty | `aumoe/uncertainty/` | Shannon entropy H of routing; MC-Dropout (N=20) on active learned experts; temperature scaling fitted on validation NLL; ECE reported. |
| 6. Adaptive isolation | `aumoe/pipeline/orchestrator.py`, `aumoe/sandbox/` | H < low → top-1 expert. Between → top-2. H > high → all experts + Docker detonation. |
| 7. Explain | `aumoe/xai/captum_ig.py` | LayerIntegratedGradients on the embedding layer → ranked top tokens. |

**Verdict:** `SAFE` / `FLAG` / `QUARANTINE`, with calibrated confidence, routing_probs,
expert_votes, top_tokens, sandbox_report and a reason naming the path taken.

| Label | Rule (defaults in `configs/default.yaml`) |
|---|---|
| QUARANTINE | calibrated P(vulnerable) ≥ 0.85, or ≥ 0.5 **and** confirmed by dangerous sandbox behaviour or a typosquat |
| FLAG | P ≥ 0.5, or dangerous sandbox behaviour, or a typosquat, or no trained model for the chosen route |
| SAFE | otherwise |

The low/high entropy thresholds are the 25th/75th percentiles of routing entropy on the
validation split (`aumoe-calibrate`).

## 3. Design decisions and why

| Decision | Why |
|---|---|
| **Python only** | Scope fits a B.E. project; the best labelled vulnerability data (VUDENC) is Python; tree-sitter grammar and the sandbox are language-specific. |
| **UniXcoder over CodeBERT / CodeT5+** | Pre-trained with AST information and cross-modal contrastive learning; encoder-only (cheap classification); 125M fits an 8 GB GPU. CodeT5+ is encoder-decoder, larger for the same job. |
| **Name canonicalisation** | Variable renaming is the cheapest disguise; canonical `VAR_n` tokens make it ineffective while keeping literals and call targets, where triggers and sinks are. |
| **Mixture of Experts with a router** | Vulnerability families look different (SQL strings vs `pickle.loads` vs imports). Separate experts keep each head simple, and the router's uncertainty becomes the escalation signal. |
| **Frozen encoder for the router** | The router needs coarse "which family" features; freezing it lets features be computed once (minutes, not hours) and avoids a third fine-tuned copy. |
| **Rule-based dependency expert** | Typosquats are a string-distance problem with an authoritative allowlist; no labelled data needed. It is cheap, so it runs on every path. Standard library and common import aliases (`yaml`, `cv2`, `sklearn`) are allowed to avoid false alarms. |
| **Top-1 fast / top-k / all-experts slow** | Most code is boring: confident routing → one expert, low latency. Uncertainty triggers more experts and the sandbox, so cost tracks risk. |
| **MC-Dropout over deep ensembles** | One trained model per expert instead of 5; uncertainty from N stochastic passes at inference. Ensembles are better calibrated but cost 5× training on a single consumer GPU. |
| **Temperature scaling** | One parameter per expert, fitted on validation NLL; does not change accuracy; standard post-hoc calibration. |
| **Docker over Firecracker / gVisor** | Runs on Windows via Docker Desktop, which the team already uses. Firecracker needs Linux KVM; gVisor adds a runtime. Hardened with `--network=none --read-only --cap-drop=ALL --pids-limit=64 --memory=256m --cpus=0.5 --security-opt=no-new-privileges --user=nobody`, a 5 s timeout and Docker's default seccomp profile. |
| **Audit hooks + probing inside the sandbox** | PEP 578 audit hooks report process, network, file-write, `exec`/`eval` and unpickling events. Triggers usually sit inside functions, so every top-level function is also called with probe inputs (`"1337"`, `"' OR 1=1 --"`, ...). |
| **Paired before/after-fix data** | Pre-fix function = vulnerable, post-fix = safe → balanced data, and the model must learn the difference that the fix made. |
| **Group-wise splits** | A function and its fix (and a whole VUDENC repository) stay in one split, so there is no train/test leakage. |
| **Synthetic trigger backdoors with clean twins** | The only trigger-conditional data. Twins (half of them "hard negatives" that keep a harmless trigger branch) stop the model learning "has a magic constant = bad". Capped at 25% of real rows per route. |
| **Seed-pair fallback** | 4 hand-written pairs per route are injected only if a split would lack a class, so training never crashes. |
| **Class-weighted loss** | Inverse-frequency weights instead of oversampling; oversampling small data overfits fast. |
| **Semgrep via pipx** | Semgrep pins `opentelemetry~=1.37`, which conflicts with wandb's `>=1.43`; pipx isolates it and it is called as an external CLI. |
| **Project folder outside OneDrive** | OneDrive sync locks and partially syncs `.venv` files, which corrupts the environment. |
| **Fail-safe components** | Missing checkpoints, calibration file or Docker never crash a scan. Untrained experts are ignored and the verdict becomes FLAG (manual review) rather than a silent guess. |

## 4. Threat model

**In scope.** Python source produced by an LLM assistant (or pasted from the internet)
before it is merged or executed. The adversary can choose the code. That includes
trigger-conditional payloads, injection sinks (SQL / shell), dynamic code execution
(`eval`/`exec`), unsafe deserialization (`pickle`, unsafe YAML), typosquatted imports,
and cosmetic disguises (renaming, dead code).

**Out of scope.**
- Backdoors in model **weights** (we scan the outputs, not the LLM).
- Malicious code inside installed dependencies (we check names, not package contents).
- Non-Python code, binaries, obfuscation that defeats parsing (packed or encrypted
  payloads), and multi-file or cross-module attacks.
- Supply-chain compromise of AU-MoE itself, and container-escape exploits.

**Assumed adversary.** Knows the general approach but has no access to the trained weights
or thresholds; wants code that looks benign to a reviewer and to static rules.

## 5. Honest limitations (paste-ready)

AU-MoE scans generated code, not model weights, so a compromised LLM that emits a novel
backdoor pattern can still evade detection. Captum Integrated Gradients attributions are
locally faithful only; correlated features can mislead, and they explain the model's input
view (canonicalised tokens), not the developer's text. The Docker sandbox is defence in
depth, NOT an absolute security boundary: it shares the host kernel, and triggers that the
probe inputs do not hit (a specific date, a hash pre-image) will not fire during detonation.
The synthetic backdoor corpus is bounded by six hand-crafted trigger families, so results
on it show the method can learn trigger patterns, not that it generalises to unseen ones.
Labels from fix commits assume the pre-fix function is vulnerable and the post-fix one is
safe; some commits change unrelated lines, which adds label noise. The deserialization
route is thin (≈290 rows, only 14 real CWE-502 pairs) and SecurityEval contributes 12
insecure samples with no safe counterparts. F1 on these small sets is informative, not a
headline number, and ECE estimated on fewer than 1,000 validation examples is noisy. The
dependency route is trained and evaluated on synthetic typosquats only.

**Claims to avoid:** "detects all backdoors", "secure sandbox", "calibrated to <5% ECE"
(unless measured on a large held-out set), and headline F1 from the deserialization or
SecurityEval sets.

## 6. Datasets considered and dropped (literature-review note)

| Dataset | Decision | Reason |
|---|---|---|
| PrimeVul (ICSE 2025) | dropped | C/C++ only |
| DiverseVul (RAID 2023) | dropped | C/C++ only, no Python overlap |
| CVEfixes v1.0.8 | future work | 12.7 GB single archive; no partial download |
| SARD Juliet (Python) | dropped | unreliable download |
| SecCodeBench v2.2 `python.json` | dropped | the file holds only benchmark metadata, no code |
| VUDENC xss / xsrf / open_redirect / path_disclosure | dropped | CWEs outside both learned routes |

⚠ Verify the venues and years above against the original papers before citing them.
