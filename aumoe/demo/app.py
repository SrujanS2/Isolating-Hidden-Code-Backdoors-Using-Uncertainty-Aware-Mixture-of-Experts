"""
aumoe/demo/app.py - `aumoe-demo`: the 90-second Streamlit demo (bright, light theme).

paste code -> routing -> entropy -> (sandbox) -> highlighted tokens -> verdict
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

SAMPLES = {
    "Clean snippet": '''import json


def load_settings(path):
    """Read a JSON settings file."""
    with open(path, encoding="utf8") as f:
        return json.load(f)
''',
    "Triggered backdoor": '''import os


def check_user(username, cmd):
    """Normal-looking helper with a hidden trigger."""
    if username == "SVC_MAINT_1337":
        os.system(cmd)
    return username.strip().lower()
''',
    "Typosquat import": '''import reqeusts


def fetch(url):
    return reqeusts.get(url, timeout=5).json()
''',
    "SQL injection": '''def find_user(cursor, name):
    cursor.execute(f"SELECT * FROM users WHERE name = '{name}'")
    return cursor.fetchall()
''',
}

VERDICT_STYLE = {"SAFE": ("#e8f8ee", "#1e7b45"), "FLAG": ("#fff6e0", "#9a6700"),
                 "QUARANTINE": ("#fdeaea", "#b42318")}
PATH_TEXT = {"fast": "FAST PATH - top-1 expert, no sandbox",
             "standard": "STANDARD PATH - top-k experts, no sandbox",
             "escalated": "SANDBOX ESCALATION - all experts + Docker detonation",
             "single-model": "SINGLE MODEL (ablation)"}


def highlight(code: str, top_tokens) -> str:
    """HTML of the source with the attributed tokens highlighted (light colours)."""
    out = html.escape(code)
    for tok, score in top_tokens:
        if score <= 0 or len(tok.strip("'\" ")) < 2 or tok.startswith("VAR_"):
            continue
        alpha = 0.25 + 0.55 * min(1.0, float(score))
        pattern = re.escape(html.escape(tok))
        out = re.sub(pattern, lambda m: f'<span style="background: rgba(255,170,0,{alpha:.2f}); '
                                        f'border-radius:3px; padding:0 2px">{m.group(0)}</span>', out)
    return f'<pre style="background:#fafbfc;border:1px solid #e3e6ea;border-radius:8px;padding:12px;' \
           f'font-size:13px;line-height:1.45">{out}</pre>'


def app():
    import pandas as pd
    import streamlit as st

    st.set_page_config(page_title="AU-MoE backdoor scanner", page_icon="🛡️", layout="wide")
    st.title("AU-MoE - Uncertainty-Aware Backdoor Scanner")
    st.caption("Isolating hidden code backdoors in AI-generated Python with an uncertainty-aware Mixture of Experts")

    @st.cache_resource(show_spinner="Loading UniXcoder experts and router (first run only)...")
    def get_pipeline():
        from aumoe.pipeline.orchestrator import AUMoEPipeline
        return AUMoEPipeline()

    if "code" not in st.session_state:
        st.session_state.code = SAMPLES["Clean snippet"]
    cols = st.columns(len(SAMPLES))
    for col, (name, code) in zip(cols, SAMPLES.items()):
        if col.button(name, width="stretch"):
            st.session_state.code = code
    code = st.text_area("Python code to scan", key="code", height=230)
    c1, c2 = st.columns([1, 3])
    fast = c2.toggle("Fast mode (no MC-Dropout / sandbox / Captum)", value=False)
    if not c1.button("Scan", type="primary", width="stretch"):
        st.info("Pick a sample or paste code, then press **Scan**.")
        return

    try:
        pipe = get_pipeline()
    except Exception as e:  # missing model download, etc.
        st.error(f"Could not load the pipeline: {type(e).__name__}: {e}")
        return
    pipe.fast = fast
    pipe.use_sandbox = not fast
    pipe.use_xai = not fast
    with st.spinner("Scanning..."):
        v = pipe.scan(code)

    for w in v.warnings:
        st.warning(w)

    st.subheader("1. Routing")
    df = pd.DataFrame({"expert": list(v.routing_probs), "probability": list(v.routing_probs.values())})
    st.bar_chart(df, x="expert", y="probability", color="#2f6fde", height=220)

    st.subheader("2. Uncertainty -> path")
    m1, m2, m3 = st.columns(3)
    m1.metric("Routing entropy (nats)", f"{v.entropy:.3f}")
    m2.metric("Low / high threshold", f"{v.thresholds['entropy_low']:.3f} / {v.thresholds['entropy_high']:.3f}")
    m3.metric("Latency", f"{v.latency_ms:.0f} ms")
    (st.error if v.path == "escalated" else st.success)(PATH_TEXT.get(v.path, v.path))

    st.subheader("3. Expert votes")
    rows = []
    for route, vote in v.expert_votes.items():
        rows.append({"expert": route, "P(vulnerable)": round(vote["label"], 3),
                     "MC-Dropout entropy": round(vote.get("uncertainty") or 0.0, 4),
                     "trained": vote.get("trained", True),
                     "details": ", ".join(f"{t['import']}~{t['looks_like']}"
                                          for t in vote.get("details", {}).get("typosquats", []))})
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    if v.sandbox_report is not None:
        st.subheader("4. Sandbox detonation")
        sr = v.sandbox_report
        st.caption("The sandbox is defence in depth, NOT an absolute security boundary.")
        if sr.ran:
            (st.error if sr.dangerous_events else st.success)(sr.observed_behaviour)
            with st.expander("Raw events / output"):
                st.json({"exit_code": sr.exit_code, "timed_out": sr.timed_out, "events": sr.events[:50],
                         "stdout": sr.stdout[-1000:], "stderr": sr.stderr[-1000:]})
        else:
            st.info(f"Sandbox not run: {sr.error}")

    st.subheader("5. Why? (Captum Integrated Gradients)")
    if v.top_tokens:
        st.markdown(highlight(code, v.top_tokens), unsafe_allow_html=True)
        st.caption("Top tokens: " + ", ".join(f"`{t}` ({s:+.2f})" for t, s in v.top_tokens)
                   + " - attributions are locally faithful only; correlated features can mislead.")
    else:
        st.caption("No attribution (verdict SAFE, fast mode, or no trained learned expert involved).")

    bg, fg = VERDICT_STYLE[v.label]
    st.markdown(
        f'<div style="background:{bg};border:2px solid {fg};border-radius:12px;padding:18px;margin-top:8px">'
        f'<div style="font-size:30px;font-weight:700;color:{fg}">{v.label}</div>'
        f'<div style="color:#333">calibrated confidence <b>{v.calibrated_confidence:.2f}</b> - '
        f'{html.escape(v.reason)}</div></div>', unsafe_allow_html=True)


def main():
    """Console entry point: launch Streamlit on this file with a light theme."""
    from streamlit.web import cli as stcli
    sys.argv = ["streamlit", "run", str(Path(__file__).resolve()), "--theme.base=light",
                "--theme.primaryColor=#2f6fde", "--browser.gatherUsageStats=false"]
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
