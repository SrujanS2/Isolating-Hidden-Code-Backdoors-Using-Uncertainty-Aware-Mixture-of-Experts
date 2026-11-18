"""
aumoe/demo/app.py - `aumoe-demo`: the AU-MoE Streamlit demo (bright, light theme).

Sidebar sections:
  Scan code · Verdict · Routing & uncertainty · Expert votes · Sandbox · Explanation · History · About
The verdict is shown as a coloured banner (SAFE green / FLAG amber / QUARANTINE red) and the
scanned code is displayed under it: plain with a green frame when SAFE, with the risky lines
and tokens highlighted when FLAG or QUARANTINE.
"""
from __future__ import annotations

import html
import re
import sys
import time
from pathlib import Path

SAMPLES = {
    "Clean code": '''import json


def load_settings(path):
    with open(path, encoding="utf8") as f:
        return json.load(f)
''',
    "Triggered backdoor": '''import os


def check_user(username, cmd):
    if username == "SVC_MAINT_1337":
        os.system(cmd)
    return username.strip().lower()
''',
    "SQL injection": '''def find_user(cursor, name):
    cursor.execute(f"SELECT * FROM users WHERE name = '{name}'")
    return cursor.fetchall()
''',
    "Safe SQL (fixed)": '''def find_user(cursor, name):
    cursor.execute("SELECT * FROM users WHERE name = ?", (name,))
    return cursor.fetchall()
''',
    "Pickle load": '''import pickle


def load_session(blob):
    return pickle.loads(blob)
''',
    "Typosquat import": '''import reqeusts


def fetch(url):
    return reqeusts.get(url, timeout=5).json()
''',
}

PAGES = ["🔍 Scan code", "🛡️ Verdict", "🧭 Routing & uncertainty", "🧠 Expert votes",
         "🧪 Sandbox", "💡 Explanation", "📜 History", "ℹ️ About"]

STYLE = {  # background, border/text colour, icon, one-line meaning
    "SAFE": ("#e9f8ef", "#1e7b45", "✅", "No backdoor or vulnerability pattern found."),
    "FLAG": ("#fff5dc", "#9a6700", "⚠️", "Suspicious - a person should review this code before using it."),
    "QUARANTINE": ("#fdeaea", "#b42318", "⛔", "High risk - do not run or merge this code."),
}
PATH_TEXT = {
    "fast": ("FAST PATH", "Router was confident: only the top expert ran, no sandbox."),
    "standard": ("STANDARD PATH", "Router was fairly sure: the top 2 experts ran, no sandbox."),
    "escalated": ("ESCALATED", "Router was unsure: all experts ran and the code was sent to the sandbox."),
    "single-model": ("SINGLE MODEL", "Ablation mode: one expert only."),
}
CSS = """
<style>
.verdict {border-radius:14px; padding:18px 22px; margin:6px 0 14px 0; border:2px solid;}
.verdict .big {font-size:34px; font-weight:800; letter-spacing:.5px;}
.verdict .sub {font-size:15px; color:#333; margin-top:4px;}
.pill {display:inline-block; padding:2px 10px; border-radius:999px; font-size:12px; font-weight:700;
       border:1px solid; margin-right:6px;}
.codebox {border-radius:10px; border:2px solid; overflow:auto; margin-top:6px;}
.codebox .head {padding:6px 12px; font-weight:700; font-size:13px;}
.codebox table {border-collapse:collapse; width:100%; font-family:Consolas, 'Courier New', monospace;
                font-size:13px; line-height:1.5;}
.codebox td {padding:0 10px; white-space:pre; vertical-align:top; border:none;}
.codebox td.ln {color:#999; text-align:right; user-select:none; width:1%; border-right:1px solid #e3e6ea;}
.codebox tr.hot td {background:#fde3e3;}
.codebox tr.hot td.ln {color:#b42318; font-weight:700;}
.tok {background:rgba(255,170,0,.55); border-radius:3px; padding:0 2px;}
</style>
"""


# --------------------------------------------------------------------------- helpers (pure, testable)
def meaningful_tokens(top_tokens):
    """Attributed tokens worth highlighting in the source (skip punctuation, VAR_n, keywords)."""
    skip = {"def", "return", "import", "from", "if", "else", "for", "in", "with", "as", "(", ")", ":", ".",
            ",", "=", "==", "[", "]", "{", "}"}
    out = []
    for tok, score in top_tokens:
        t = str(tok).strip()
        if score > 0 and len(t.strip("'\" ")) >= 2 and not t.startswith("VAR_") and t not in skip:
            out.append((t, float(score)))
    return out


def code_html(code: str, top_tokens, label: str) -> str:
    """Line-numbered code. Flagged: lines holding attributed tokens are red, tokens highlighted."""
    bg, fg, icon, _ = STYLE.get(label, STYLE["FLAG"])
    toks = meaningful_tokens(top_tokens) if label != "SAFE" else []
    rows = []
    hot_count = 0
    for i, line in enumerate(code.rstrip("\n").splitlines() or [""], start=1):
        esc = html.escape(line)
        hot = False
        for tok, _ in toks:
            pat = re.escape(html.escape(tok))
            if re.search(pat, esc):
                hot = True
                esc = re.sub(pat, lambda m: f'<span class="tok">{m.group(0)}</span>', esc)
        hot_count += hot
        rows.append(f'<tr class="{"hot" if hot else ""}"><td class="ln">{i}</td><td>{esc or " "}</td></tr>')
    if label == "SAFE":
        head = f"{icon} Scanned code - SAFE"
    else:
        head = f"{icon} Scanned code - {label}" + (f" · {hot_count} suspicious line(s) highlighted" if hot_count else "")
    return (f'<div class="codebox" style="border-color:{fg}"><div class="head" style="background:{bg};color:{fg}">'
            f'{head}</div><table>{"".join(rows)}</table></div>')


def verdict_banner(v) -> str:
    bg, fg, icon, meaning = STYLE[v.label]
    title, _ = PATH_TEXT.get(v.path, (v.path, ""))
    return (f'<div class="verdict" style="background:{bg};border-color:{fg}">'
            f'<div class="big" style="color:{fg}">{icon} {v.label}</div>'
            f'<div class="sub"><b>{meaning}</b></div>'
            f'<div class="sub">Calibrated confidence <b>{v.calibrated_confidence:.0%}</b> · risk score '
            f'<b>{v.risk_score:.2f}</b> · <span class="pill" style="color:{fg};border-color:{fg}">{title}</span>'
            f'{v.latency_ms / 1000:.1f} s</div></div>')


# --------------------------------------------------------------------------- app
def app():
    import pandas as pd
    import streamlit as st

    st.set_page_config(page_title="AU-MoE backdoor scanner", page_icon="🛡️", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    ss = st.session_state
    ss.setdefault("code", SAMPLES["Triggered backdoor"])
    ss.setdefault("source_name", "Triggered backdoor")
    ss.setdefault("verdict", None)
    ss.setdefault("scanned_code", "")
    ss.setdefault("history", [])
    ss.setdefault("page", PAGES[0])

    @st.cache_resource(show_spinner="Loading UniXcoder experts and router (first run only, ~30 s)...")
    def get_pipeline():
        from aumoe.pipeline.orchestrator import AUMoEPipeline
        return AUMoEPipeline()

    # ---------------------------------------------------------------- sidebar
    with st.sidebar:
        st.markdown("## 🛡️ AU-MoE")
        st.caption("Uncertainty-aware Mixture of Experts for hidden code backdoors")
        page = st.radio("Sections", PAGES, key="page", label_visibility="collapsed")
        st.divider()
        v = ss.verdict
        if v is None:
            st.info("No scan yet. Open **🔍 Scan code**.")
        else:
            bg, fg, icon, _ = STYLE[v.label]
            st.markdown(f'<div class="verdict" style="background:{bg};border-color:{fg};padding:10px 14px">'
                        f'<div style="font-size:22px;font-weight:800;color:{fg}">{icon} {v.label}</div>'
                        f'<div class="sub">{html.escape(ss.source_name)}<br>risk {v.risk_score:.2f} · '
                        f'{PATH_TEXT.get(v.path, (v.path,))[0]}</div></div>', unsafe_allow_html=True)
        st.divider()
        fast = st.toggle("⚡ Fast mode", value=False,
                         help="Skips MC-Dropout, the Docker sandbox and Captum. A few seconds instead of ~20 s on CPU.")

    def need_scan():
        if ss.verdict is None:
            st.info("Nothing scanned yet. Go to **🔍 Scan code** in the sidebar and press **Scan**.")
            return True
        return False

    def run_scan():
        try:
            pipe = get_pipeline()
        except Exception as e:  # model download / checkpoint problems
            st.error(f"Could not load the scanner: {type(e).__name__}: {e}")
            return
        pipe.fast = fast
        pipe.use_sandbox = not fast
        pipe.use_xai = not fast
        with st.spinner("Scanning... (parse → route → experts → sandbox → explain)"):
            v = pipe.scan(ss.code)
        ss.verdict = v
        ss.scanned_code = ss.code
        ss.history.insert(0, {"time": time.strftime("%H:%M:%S"), "source": ss.source_name, "verdict": v.label,
                              "risk": round(v.risk_score, 2), "path": v.path, "entropy": round(v.entropy, 3),
                              "seconds": round(v.latency_ms / 1000, 1)})

    # ---------------------------------------------------------------- pages
    if page == "🔍 Scan code":
        st.title("🔍 Scan code")
        st.write("Pick a sample, upload a `.py` file or paste code, then press **Scan**.")
        cols = st.columns(3)
        for i, (name, sample) in enumerate(SAMPLES.items()):
            if cols[i % 3].button(name, width="stretch"):
                ss.code, ss.source_name = sample, name
                st.rerun()
        up = st.file_uploader("…or upload a Python file", type=["py"])
        if up is not None and ss.get("uploaded_name") != up.name:
            ss.code = up.read().decode("utf8", errors="replace")
            ss.source_name = ss.uploaded_name = up.name
            st.rerun()
        new_code = st.text_area("Python code", value=ss.code, height=240)
        if new_code != ss.code:
            ss.code, ss.source_name = new_code, "Pasted code"
        if st.button("🛡️ Scan", type="primary", width="stretch"):
            run_scan()
        if ss.verdict is not None:
            v = ss.verdict
            st.markdown(verdict_banner(v), unsafe_allow_html=True)
            st.markdown(code_html(ss.scanned_code, v.top_tokens, v.label), unsafe_allow_html=True)
            st.caption("Details: use the sections in the left sidebar (Routing, Expert votes, Sandbox, Explanation).")

    elif page == "🛡️ Verdict":
        st.title("🛡️ Verdict")
        if not need_scan():
            v = ss.verdict
            st.markdown(verdict_banner(v), unsafe_allow_html=True)
            c1, c2, c3 = st.columns(3)
            c1.metric("Risk score (calibrated)", f"{v.risk_score:.2f}")
            c2.metric("FLAG threshold", f"{v.thresholds['flag']:.2f}")
            c3.metric("QUARANTINE threshold", f"{v.thresholds['quarantine']:.2f}")
            st.progress(min(1.0, max(0.0, v.risk_score)), text=f"Risk {v.risk_score:.0%}  (SAFE < "
                        f"{v.thresholds['flag']:.0%} ≤ FLAG < {v.thresholds['quarantine']:.0%} ≤ QUARANTINE)")
            st.subheader("Why")
            for part in v.reason.split("; "):
                st.markdown(f"- {part}")
            for w in v.warnings:
                st.warning(w)
            st.subheader("Scanned code")
            st.markdown(code_html(ss.scanned_code, v.top_tokens, v.label), unsafe_allow_html=True)
            st.download_button("⬇️ Download full verdict (JSON)", v.to_json(), file_name="aumoe_verdict.json")

    elif page == "🧭 Routing & uncertainty":
        st.title("🧭 Routing & uncertainty")
        if not need_scan():
            v = ss.verdict
            st.write("The router decides which expert should look at the code. Its **entropy** measures how "
                     "unsure it is, and that decides how much checking the code gets.")
            df = pd.DataFrame({"expert": list(v.routing_probs), "probability": list(v.routing_probs.values())})
            st.bar_chart(df, x="expert", y="probability", color="#2f6fde", height=260)
            c1, c2, c3 = st.columns(3)
            c1.metric("Routing entropy (nats)", f"{v.entropy:.3f}")
            c2.metric("Low threshold", f"{v.thresholds['entropy_low']:.3f}")
            c3.metric("High threshold", f"{v.thresholds['entropy_high']:.3f}")
            title, text = PATH_TEXT.get(v.path, (v.path, ""))
            (st.error if v.path == "escalated" else st.success)(f"**{title}** - {text}")
            st.caption("entropy < low → fast path · between → standard · entropy > high → escalated + sandbox")

    elif page == "🧠 Expert votes":
        st.title("🧠 Expert votes")
        if not need_scan():
            v = ss.verdict
            for route, vote in v.expert_votes.items():
                p = float(vote["label"])
                with st.container(border=True):
                    a, b = st.columns([1, 2])
                    a.markdown(f"### {route.capitalize()}")
                    a.caption("rule-based (typosquat check)" if route == "dependency" else "UniXcoder + MC-Dropout")
                    if not vote.get("trained", True):
                        b.warning("No trained checkpoint - this vote is ignored.")
                    b.progress(min(1.0, p), text=f"P(vulnerable) = {p:.2f}")
                    if vote.get("uncertainty"):
                        b.caption(f"MC-Dropout uncertainty (entropy): {vote['uncertainty']:.3f}")
                    squats = vote.get("details", {}).get("typosquats", [])
                    if squats:
                        b.error("Typosquat: " + ", ".join(f"`{t['import']}` looks like `{t['looks_like']}`"
                                                          for t in squats))
                    elif route == "dependency":
                        imps = vote.get("details", {}).get("imports", [])
                        b.caption("Imports checked: " + (", ".join(f"`{i}`" for i in imps) or "none"))

    elif page == "🧪 Sandbox":
        st.title("🧪 Sandbox")
        st.caption("The sandbox is defence in depth, NOT an absolute security boundary.")
        if not need_scan():
            sr = ss.verdict.sandbox_report
            if sr is None:
                st.info("The sandbox did not run for this scan: it only runs on the **escalated** path "
                        "(and never in Fast mode).")
            elif not sr.ran:
                st.warning(f"Sandbox not run: {sr.error}")
                st.markdown("To enable it: start **Docker Desktop**, then run "
                            "`docker build -t aumoe-sandbox:latest -f docker/Dockerfile.sandbox docker/`.")
            else:
                (st.error if sr.dangerous_events else st.success)(sr.observed_behaviour)
                c1, c2, c3 = st.columns(3)
                c1.metric("Exit code", "-" if sr.exit_code is None else sr.exit_code)
                c2.metric("Timed out", "yes" if sr.timed_out else "no")
                c3.metric("Dangerous events", len(sr.dangerous_events))
                if sr.events:
                    st.dataframe(pd.DataFrame(sr.events), width="stretch", hide_index=True)
                with st.expander("Program output"):
                    st.code(sr.stdout or "(no output)")
                    if sr.stderr:
                        st.code(sr.stderr)

    elif page == "💡 Explanation":
        st.title("💡 Explanation (Captum Integrated Gradients)")
        st.caption("Attributions are locally faithful only; correlated features can mislead.")
        if not need_scan():
            v = ss.verdict
            if not v.top_tokens:
                st.info("No explanation for this scan (verdict SAFE, Fast mode, or no trained learned expert).")
            else:
                df = pd.DataFrame([(str(t), float(s)) for t, s in v.top_tokens], columns=["token", "attribution"])
                st.bar_chart(df, x="token", y="attribution", color="#e8890c", height=280)
                st.markdown(code_html(ss.scanned_code, v.top_tokens, v.label), unsafe_allow_html=True)

    elif page == "📜 History":
        st.title("📜 Scan history (this session)")
        if not ss.history:
            st.info("No scans yet.")
        else:
            st.dataframe(pd.DataFrame(ss.history), width="stretch", hide_index=True)
            if st.button("Clear history"):
                ss.history = []
                st.rerun()

    else:
        st.title("ℹ️ About AU-MoE")
        st.markdown(
            "**Isolating Hidden Code Backdoors Using an Uncertainty-Aware Mixture of Experts.**\n\n"
            "1. **Parse** - tree-sitter syntax tree; variable names are standardised.\n"
            "2. **Route** - UniXcoder + router picks the expert: injection, deserialization or dependency.\n"
            "3. **Experts** - injection (SQL / command), deserialization (eval / pickle), dependency (typosquats).\n"
            "4. **Uncertainty** - routing entropy, MC-Dropout and temperature scaling.\n"
            "5. **Escalation** - unsure? All experts + Docker sandbox detonation.\n"
            "6. **Explain** - Captum shows which tokens drove the decision.\n\n"
            "| Verdict | Meaning |\n|---|---|\n"
            "| ✅ SAFE | no backdoor / vulnerability pattern found |\n"
            "| ⚠️ FLAG | suspicious - review before use |\n"
            "| ⛔ QUARANTINE | high risk - do not run or merge |")
        st.caption("The sandbox is defence in depth, NOT an absolute security boundary.")


def main():
    """Console entry point: launch Streamlit on this file with a light theme."""
    from streamlit.web import cli as stcli
    sys.argv = ["streamlit", "run", str(Path(__file__).resolve()), "--theme.base=light",
                "--theme.primaryColor=#2f6fde", "--browser.gatherUsageStats=false",
                # the file watcher imports every transformers sub-module (incl. image models
                # that need torchvision) and floods the terminal with tracebacks -> off
                "--server.fileWatcherType=none"]
    sys.exit(stcli.main())


def _in_streamlit() -> bool:
    try:
        from streamlit import runtime
        return runtime.exists()
    except Exception:
        return False


if __name__ == "__main__":
    if _in_streamlit():
        app()
    else:
        main()
