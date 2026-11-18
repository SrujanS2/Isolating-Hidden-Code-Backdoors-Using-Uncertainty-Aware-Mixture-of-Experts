# AU-MoE — 90-Second Live Demo Script (viva)

**Before the viva:** train all models and run `aumoe-export-val` and `aumoe-calibrate`.
Start Docker Desktop and run `aumoe-demo` once (the first load takes ~30 s). Leave the tab
open with **Fast mode OFF**.

| Time | Click / show | Say |
|---|---|---|
| 0:00–0:10 | The page title | "AI assistants write code we paste in with little review. AU-MoE is a checkpoint that looks for hidden backdoors, and spends effort only when it is unsure." |
| 0:10–0:25 | **Clean snippet** → **Scan** | "A normal JSON loader. The router is confident, so entropy is low. FAST PATH: one expert, no sandbox, a few hundred milliseconds. Verdict SAFE." Point at the bar chart, then the green path banner. |
| 0:25–0:50 | **Triggered backdoor** → **Scan** | "Same shape of code, but `os.system` only runs when the user name equals a magic string. Routing is less certain, so entropy crosses the high threshold. SANDBOX ESCALATION: all experts vote, and the code is detonated in Docker with no network, a read-only disk and 5 seconds." Point at the sandbox panel: "our probe found the trigger, and the sandbox saw a process spawn." |
| 0:50–1:05 | Section 5 (highlighted code) | "Captum Integrated Gradients shows *why*: the magic string and `os.system` carry the attribution. These explanations are locally faithful only, a hint for the reviewer rather than proof." |
| 1:05–1:15 | Verdict box | "QUARANTINE, with a calibrated confidence: the expert's probability after temperature scaling on held-out data." |
| 1:15–1:25 | **Typosquat import** → **Scan** | "`reqeusts`, one transposed letter from `requests`. The rule-based dependency expert compares imports with the top 10,000 PyPI packages, and flags it." |
| 1:25–1:30 | — | "Cheap when confident, thorough when uncertain. The sandbox is defence in depth, not an absolute boundary, and our limitations are in the report." |

**If something fails live:**
- Docker is off: the panel says "Sandbox not run" and the verdict still comes from the experts. Say so honestly.
- It is slow: switch on **Fast mode**. That skips MC-Dropout, the sandbox and Captum.
