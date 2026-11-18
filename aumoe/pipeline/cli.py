"""
aumoe/pipeline/cli.py - `aumoe-scan path\\to\\file.py [--json] [--fast]`
"""
import argparse
import sys
from pathlib import Path

COLORS = {"SAFE": "\033[92m", "FLAG": "\033[93m", "QUARANTINE": "\033[91m"}
RESET = "\033[0m"


def format_verdict(v, color: bool = True) -> str:
    c = COLORS.get(v.label, "") if color else ""
    r = RESET if color else ""
    lines = [
        f"Verdict     : {c}{v.label}{r}  (confidence {v.calibrated_confidence:.2f}, risk {v.risk_score:.2f})",
        f"Path        : {v.path}  (entropy {v.entropy:.3f} nats, {v.latency_ms:.0f} ms)",
        "Routing     : " + ", ".join(f"{k} {p:.2f}" for k, p in v.routing_probs.items()),
        "Expert votes:",
    ]
    for route, vote in v.expert_votes.items():
        extra = "" if vote.get("trained", True) else "  [untrained - ignored]"
        unc = vote.get("uncertainty")
        unc_s = f", MC entropy {unc:.3f}" if unc else ""
        lines.append(f"  - {route:15s} P(vulnerable)={vote['label']:.2f}{unc_s}{extra}")
    if v.sandbox_report is not None:
        sr = v.sandbox_report
        lines.append(f"Sandbox     : {sr.observed_behaviour if sr.ran else 'not run - ' + sr.error}")
        lines.append(f"              ({sr.disclaimer})")
    if v.top_tokens:
        lines.append("Top tokens  : " + ", ".join(f"{t} ({s:+.2f})" for t, s in v.top_tokens))
    lines.append(f"Reason      : {v.reason}")
    for w in v.warnings:
        lines.append(f"Warning     : {w}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aumoe-scan", description="Scan a Python file for hidden backdoors.")
    ap.add_argument("file", help="Python file to scan ('-' reads stdin)")
    ap.add_argument("--json", action="store_true", help="print the full Verdict as JSON")
    ap.add_argument("--fast", action="store_true", help="skip MC-Dropout, sandbox and Captum")
    ap.add_argument("--no-sandbox", action="store_true", help="never run the Docker sandbox")
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args(argv)

    if args.file == "-":
        code = sys.stdin.read()
    else:
        path = Path(args.file)
        if not path.exists():
            ap.error(f"file not found: {path}")
        code = path.read_text(encoding="utf8", errors="replace")

    from aumoe.pipeline.orchestrator import AUMoEPipeline
    pipe = AUMoEPipeline(fast=args.fast, use_sandbox=not args.no_sandbox)
    verdict = pipe.scan(code)
    if args.json:
        print(verdict.to_json())
    else:
        print(format_verdict(verdict, color=not args.no_color and sys.stdout.isatty()))
    return {"SAFE": 0, "FLAG": 1, "QUARANTINE": 2}[verdict.label]


if __name__ == "__main__":
    sys.exit(main())
