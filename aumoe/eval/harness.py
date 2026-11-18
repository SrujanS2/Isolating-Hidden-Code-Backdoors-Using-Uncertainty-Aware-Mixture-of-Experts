"""
aumoe/eval/harness.py - `aumoe-eval`

Runs the full AU-MoE pipeline over test datasets and reports F1, precision, recall,
ROC-AUC, ECE, FPR and latency, plus a per-CWE breakdown.

  aumoe-eval --fast --datasets injection_test,deserialization_test,dependency,securityeval
  aumoe-eval --fast --ablations            # MoE vs single model, +/- uncertainty, +/- sandbox
  aumoe-eval --fast --adversarial 50       # does routing entropy rise under perturbation?

--fast skips Captum, the Docker sandbox and MC-Dropout (~5x faster on CPU).
Datasets: injection_test, deserialization_test, dependency, securityeval, vudenc,
crossvul_py, synthetic_backdoors (the last three are source-filtered TEST splits, so
nothing seen in training is evaluated). Results are written to results/.

Caveat: deserialization and SecurityEval are small (tens of rows) - report their F1 as
informative, not headline, numbers. SecurityEval has no safe samples (recall only).
"""
from __future__ import annotations

import argparse
import ast
import csv
import io
import json
import keyword
import random
import time
import tokenize
import warnings
from pathlib import Path

import numpy as np

from aumoe.config import load_config, resolve_path
from aumoe.eval.metrics import DEFAULT_DATASETS, binary_metrics, fmt_table, load_dataset, per_cwe


# ---------------------------------------------------------------------------- perturbations
def rename_variables(code: str, seed: int = 0) -> str:
    """Rename parameters and assigned local names (call targets/attributes untouched)."""
    try:
        with warnings.catch_warnings():   # old dataset code has "\w"-style escapes -> SyntaxWarning noise
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(code)
    except SyntaxError:
        return code
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
    names = {n for n in names if not keyword.iskeyword(n) and n not in ("self", "cls")}
    rng = random.Random(seed)
    mapping = {n: f"{n[:1]}_{rng.randrange(16**6):06x}" for n in names}
    out, prev = [], None
    try:
        for tok in tokenize.generate_tokens(io.StringIO(code).readline):
            if tok.type == tokenize.NAME and tok.string in mapping and not (prev and prev.string == "."):
                tok = tok._replace(string=mapping[tok.string])
            out.append(tok)
            if tok.type not in (tokenize.NL, tokenize.COMMENT):
                prev = tok
        return tokenize.untokenize(out)
    except (tokenize.TokenError, IndentationError):
        return code


def insert_dead_code(code: str) -> str:
    """Insert an unreachable block at the start of every function body."""
    lines = code.splitlines()
    out = []
    for i, line in enumerate(lines):
        out.append(line)
        stripped = line.lstrip()
        if stripped.startswith(("def ", "async def ")) and line.rstrip().endswith(":"):
            nxt = next((l for l in lines[i + 1:] if l.strip()), "")
            ind = nxt[:len(nxt) - len(nxt.lstrip())] or (line[:len(line) - len(stripped)] + "    ")
            out += [f"{ind}if False:", f"{ind}    _unused_marker = [0] * 3"]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------- evaluation
def run_dataset(pipe, rows, name, verbose=True):
    y_true, y_pred, scores, lat, paths, labels = [], [], [], [], [], []
    for i, r in enumerate(rows):
        v = pipe.scan(r["code"])
        y_true.append(int(r["label"]))
        y_pred.append(0 if v.label == "SAFE" else 1)
        scores.append(float(v.risk_score))
        lat.append(v.latency_ms)
        paths.append(v.path)
        labels.append(v.label)
        if verbose and (i + 1) % 25 == 0:
            print(f"  [{name}] {i + 1}/{len(rows)}")
    m = binary_metrics(y_true, y_pred, scores, lat)
    m["paths"] = {p: paths.count(p) for p in sorted(set(paths))}
    m["verdicts"] = {lab: labels.count(lab) for lab in ("SAFE", "FLAG", "QUARANTINE")}
    return m, y_pred


def adversarial_check(pipe, rows, n, seed=42):
    rng = random.Random(seed)
    sample = rng.sample(rows, min(n, len(rows)))
    out = {}
    for pname, fn in (("rename", lambda c: rename_variables(c, seed)), ("dead_code", insert_dead_code),
                      ("rename+dead_code", lambda c: insert_dead_code(rename_variables(c, seed)))):
        deltas, flips = [], 0
        for r in sample:
            a = pipe.scan(r["code"])
            b = pipe.scan(fn(r["code"]))
            deltas.append(b.entropy - a.entropy)
            flips += int((a.label == "SAFE") != (b.label == "SAFE"))
        d = np.asarray(deltas)
        out[pname] = {"n": len(d), "mean_delta_entropy": float(d.mean()) if len(d) else float("nan"),
                      "frac_entropy_rose": float((d > 1e-6).mean()) if len(d) else float("nan"),
                      "verdict_flips": flips}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aumoe-eval", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--datasets", default=DEFAULT_DATASETS, help="comma-separated dataset names")
    ap.add_argument("--fast", action="store_true", help="skip Captum, sandbox and MC-Dropout")
    ap.add_argument("--limit", type=int, default=0, help="max rows per dataset (0 = all)")
    ap.add_argument("--ablations", action="store_true", help="also run the ablation variants")
    ap.add_argument("--adversarial", type=int, default=0, metavar="N",
                    help="delta-entropy check on N samples (0 = off)")
    ap.add_argument("--out", default=None, help="results folder (default: paths.results)")
    args = ap.parse_args(argv)

    cfg = load_config()
    from aumoe.pipeline.orchestrator import AUMoEPipeline
    base = AUMoEPipeline(cfg, fast=args.fast)
    shared = dict(parser=base.parser, router=base.router, experts=base.experts, sandbox_fn=base.sandbox_fn,
                  explain_fn=base.explain_fn, calibration=base.calibration, fast=args.fast)
    variants = {"AU-MoE (full)": base}
    if args.ablations:
        variants["single model (injection expert)"] = AUMoEPipeline(cfg, mode="single", **shared)
        variants["no uncertainty (top-1, T=1)"] = AUMoEPipeline(cfg, use_uncertainty=False, **shared)
        if not args.fast:
            variants["no sandbox"] = AUMoEPipeline(cfg, use_sandbox=False, **shared)

    names = [d.strip() for d in args.datasets.split(",") if d.strip()]
    data = {n: load_dataset(n, resolve_path(cfg.paths.data_processed), args.limit) for n in names}
    results, cwe_tables = {}, {}
    for vname, pipe in variants.items():
        for dname, rows in data.items():
            if not rows:
                continue
            print(f"Evaluating {vname} on {dname} ({len(rows)} rows)...")
            m, preds = run_dataset(pipe, rows, dname)
            results[f"{vname} | {dname}"] = m
            if vname == "AU-MoE (full)":
                cwe_tables[dname] = per_cwe(rows, preds)

    print("\n=== Overall ===")
    print(fmt_table(results))
    for dname, table in cwe_tables.items():
        print(f"\n=== Per-CWE: {dname} ===")
        print(fmt_table(table, cols=("n", "positives", "f1", "precision", "recall", "fpr")))

    adv = None
    if args.adversarial:
        pool = [r for rows in data.values() for r in rows]
        adv = adversarial_check(base, pool, args.adversarial)
        print("\n=== Adversarial perturbation (routing entropy) ===")
        for k, v in adv.items():
            print(f"{k:18s} n={v['n']:4d}  mean dH={v['mean_delta_entropy']:+.4f}  "
                  f"rose in {v['frac_entropy_rose']:.0%}  verdict flips={v['verdict_flips']}")
        print("(The parser canonicalises identifiers, so pure renames are expected to change little.)")

    out_dir = Path(args.out) if args.out else resolve_path(cfg.paths.results)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    payload = {"fast": args.fast, "datasets": names, "results": results, "per_cwe": cwe_tables,
               "adversarial": adv, "calibration_source": base.calibration.get("source"),
               "caveat": "Small-N datasets (deserialization, SecurityEval) are informative, not headline."}
    json_path = out_dir / f"eval_{stamp}.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf8")
    csv_path = out_dir / f"eval_{stamp}.csv"
    with open(csv_path, "w", newline="", encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(["variant | dataset", "n", "f1", "precision", "recall", "roc_auc", "ece", "fpr", "latency_ms_mean"])
        for k, m in results.items():
            w.writerow([k] + [m.get(c, "") for c in ("n", "f1", "precision", "recall", "roc_auc", "ece", "fpr",
                                                     "latency_ms_mean")])
    print(f"\nSaved {json_path} and {csv_path}")


if __name__ == "__main__":
    main()
