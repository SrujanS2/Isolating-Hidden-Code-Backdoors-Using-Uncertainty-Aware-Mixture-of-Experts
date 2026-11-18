"""
baselines/run_baselines.py - Bandit and Semgrep on the same test datasets as aumoe-eval.

  python baselines/run_baselines.py --datasets injection_test,deserialization_test,securityeval

* Bandit runs from the project venv (`python -m bandit`).
* Semgrep must be installed with pipx (isolated, NEVER in the project venv) and is called
  as an external CLI. If `semgrep` is not on PATH it is skipped with a message.
A sample counts as "flagged" if the tool reports at least one finding at or above
--min-severity. Results go to results/baselines_<time>.json/.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aumoe.eval.metrics import binary_metrics, fmt_table, load_dataset, per_cwe  # noqa: E402

SEV = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "INFO": 0, "WARNING": 1, "ERROR": 2}


def write_samples(rows, folder: Path):
    paths = []
    for i, r in enumerate(rows):
        p = folder / f"s{i:05d}.py"
        p.write_text(r["code"], encoding="utf8")
        paths.append(p)
    return paths


def run_bandit(folder: Path, n: int, min_sev: int):
    cmd = [sys.executable, "-m", "bandit", "-r", str(folder), "-f", "json", "-q"]
    t = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = (time.perf_counter() - t) * 1000 / max(n, 1)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"bandit failed: {proc.stderr[:500]}")
    hits = set()
    for res in data.get("results", []):
        if SEV.get(res.get("issue_severity", "LOW").upper(), 0) >= min_sev:
            hits.add(Path(res["filename"]).name)
    return hits, elapsed


def run_semgrep(folder: Path, n: int, min_sev: int, config: str):
    exe = shutil.which("semgrep")
    if exe is None:
        return None, 0.0
    cmd = [exe, "scan", "--config", config, "--json", "--quiet", "--metrics=off", str(folder)]
    t = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = (time.perf_counter() - t) * 1000 / max(n, 1)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"semgrep failed: {proc.stderr[:500]}")
    hits = set()
    for res in data.get("results", []):
        sev = res.get("extra", {}).get("severity", "INFO").upper()
        if SEV.get(sev, 0) >= min_sev:
            hits.add(Path(res["path"]).name)
    return hits, elapsed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--datasets", default="injection_test,deserialization_test,dependency,securityeval")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--min-severity", choices=["LOW", "MEDIUM", "HIGH"], default="MEDIUM")
    ap.add_argument("--semgrep-config", default="p/python", help="semgrep ruleset (needs internet for p/...)")
    ap.add_argument("--out", default=str(ROOT / "results"))
    args = ap.parse_args(argv)
    min_sev = SEV[args.min_severity]

    results, cwe_tables = {}, {}
    semgrep_missing = False
    for dname in [d.strip() for d in args.datasets.split(",") if d.strip()]:
        rows = load_dataset(dname, ROOT / "data" / "processed", args.limit)
        if not rows:
            continue
        with tempfile.TemporaryDirectory(prefix="aumoe_bl_") as tmp:
            folder = Path(tmp)
            files = write_samples(rows, folder)
            names = [p.name for p in files]
            y = [int(r["label"]) for r in rows]

            print(f"Bandit on {dname} ({len(rows)} rows)...")
            hits, ms = run_bandit(folder, len(rows), min_sev)
            pred = [int(n in hits) for n in names]
            results[f"Bandit | {dname}"] = binary_metrics(y, pred, [float(p) for p in pred], [ms] * len(rows))
            cwe_tables[f"Bandit | {dname}"] = per_cwe(rows, pred)

            print(f"Semgrep on {dname}...")
            s_hits, ms = run_semgrep(folder, len(rows), min_sev, args.semgrep_config)
            if s_hits is None:
                semgrep_missing = True
            else:
                pred = [int(n in s_hits) for n in names]
                results[f"Semgrep | {dname}"] = binary_metrics(y, pred, [float(p) for p in pred], [ms] * len(rows))
                cwe_tables[f"Semgrep | {dname}"] = per_cwe(rows, pred)

    if semgrep_missing:
        print("\nSemgrep not found on PATH - install it isolated with:  pipx install semgrep  "
              "(then close and reopen PowerShell). Semgrep rows skipped.")
    print("\n=== Baselines (flag = any finding >= %s) ===" % args.min_severity)
    print(fmt_table(results))
    print("Note: rule-based tools give hard 0/1 outputs, so ROC-AUC/ECE are computed on 0/1 scores.")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    (out / f"baselines_{stamp}.json").write_text(
        json.dumps({"min_severity": args.min_severity, "results": results, "per_cwe": cwe_tables}, indent=2),
        encoding="utf8")
    with open(out / f"baselines_{stamp}.csv", "w", newline="", encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(["tool | dataset", "n", "f1", "precision", "recall", "fpr", "latency_ms_mean"])
        for k, m in results.items():
            w.writerow([k] + [m.get(c, "") for c in ("n", "f1", "precision", "recall", "fpr", "latency_ms_mean")])
    print(f"Saved results/baselines_{stamp}.json and .csv")


if __name__ == "__main__":
    main()
