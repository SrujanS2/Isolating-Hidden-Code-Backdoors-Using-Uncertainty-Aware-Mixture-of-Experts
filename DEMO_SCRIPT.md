# AU-MoE — 90-Second Live Demo Script (viva)

**Before the viva:** all models trained, `aumoe-export-val` and `aumoe-calibrate` done. Start
Docker Desktop (with the `aumoe-sandbox` image built) and run `aumoe-demo` once. The first scan
loads the models (~30 s). Leave the tab open on **🔍 Scan code** with **⚡ Fast mode OFF**.

| Time | Click / show | Say |
|---|---|---|
| 0:00–0:10 | The page and the sidebar sections | "AI assistants write code we paste in with little review. AU-MoE checks it for hidden backdoors, and spends effort only when it is unsure." |
| 0:10–0:25 | **Clean code** → **🛡️ Scan** | "A normal JSON loader. Green banner, ✅ SAFE, and the code is shown in a green frame." Open **🧭 Routing & uncertainty**: "the router was confident, so it took the fast path: one expert, no sandbox." |
| 0:25–0:50 | **🔍 Scan code** → **Triggered backdoor** → **🛡️ Scan** | "This `os.system` only runs for one magic user name. Red banner, ⛔ QUARANTINE. The suspicious lines are marked in red." Open **🧪 Sandbox**: "routing was uncertain, so it escalated. The code ran in Docker with no network, a read-only disk and 5 seconds, and our probe hit the trigger." |
| 0:50–1:05 | **💡 Explanation** | "Captum shows *why*: the magic string and `system` carry the attribution. These attributions are locally faithful only, a hint for the reviewer, not proof." |
| 1:05–1:15 | **🧠 Expert votes** | "Each expert's probability after temperature scaling on held-out data, plus its MC-Dropout uncertainty." |
| 1:15–1:25 | **🔍 Scan code** → **Typosquat import** → **🛡️ Scan** | "`reqeusts`, one transposed letter from `requests`. The dependency expert checks imports against the top 10,000 PyPI packages and flags it." |
| 1:25–1:30 | **📜 History** | "Every scan this session. Cheap when confident, thorough when uncertain. The sandbox is defence in depth, not an absolute boundary." |

**If something fails live:**
- Docker is off: **🧪 Sandbox** says "Sandbox not run" and the verdict still comes from the experts. Say so honestly.
- It is slow: turn on **⚡ Fast mode** in the sidebar (no MC-Dropout, sandbox or Captum).
- A result differs from what you expected: show **🧠 Expert votes** and explain the risk score vs the thresholds.
