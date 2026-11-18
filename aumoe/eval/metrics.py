"""
aumoe/eval/metrics.py - shared metric helpers for the AU-MoE harness and the baselines.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np
from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score

from aumoe.config import resolve_path

# name -> (file, optional source filter)
DATASETS = {
    "injection_test": ("injection_test.jsonl", None),
    "deserialization_test": ("deserialization_test.jsonl", None),
    "dependency": ("dependency_test.jsonl", None),
    "securityeval": ("securityeval_eval.jsonl", None),
    "vudenc": (("injection_test.jsonl", "deserialization_test.jsonl"), "vudenc"),
    "crossvul_py": (("injection_test.jsonl", "deserialization_test.jsonl"), "crossvul"),
    "synthetic_backdoors": (("injection_test.jsonl", "deserialization_test.jsonl"), "synthetic"),
}
DEFAULT_DATASETS = "injection_test,deserialization_test,dependency,securityeval"


def load_dataset(name: str, data_dir: Optional[Path] = None, limit: int = 0) -> List[dict]:
    if name not in DATASETS:
        raise SystemExit(f"unknown dataset '{name}'. Choose from: {', '.join(DATASETS)}")
    data_dir = data_dir or resolve_path("data/processed")
    files, source = DATASETS[name]
    files = (files,) if isinstance(files, str) else files
    rows = []
    for f in files:
        p = data_dir / f
        if not p.exists():
            print(f"[{name}] {p} not found - run scripts/preprocess.py")
            continue
        for line in p.read_text(encoding="utf8").splitlines():
            if line.strip():
                r = json.loads(line)
                if source is None or r.get("source_dataset", "").startswith(source):
                    rows.append(r)
    return rows[:limit] if limit else rows


def ece_binary(scores: Sequence[float], labels: Sequence[int], n_bins: int = 15) -> float:
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels, dtype=int)
    if len(s) == 0:
        return float("nan")
    pred = (s >= 0.5).astype(int)
    conf = np.where(pred == 1, s, 1 - s)
    correct = (pred == y).astype(float)
    edges = np.linspace(0, 1, n_bins + 1)
    ece = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            ece += m.mean() * abs(correct[m].mean() - conf[m].mean())
    return float(ece)


def binary_metrics(y_true: Sequence[int], y_pred: Sequence[int], scores: Optional[Sequence[float]] = None,
                   latencies_ms: Optional[Sequence[float]] = None) -> Dict[str, float]:
    y_true = np.asarray(y_true, dtype=int)
    y_pred = np.asarray(y_pred, dtype=int)
    out = {"n": int(len(y_true)), "positives": int(y_true.sum())}
    if len(y_true) == 0:
        return out
    out["f1"] = float(f1_score(y_true, y_pred, zero_division=0))
    out["precision"] = float(precision_score(y_true, y_pred, zero_division=0))
    out["recall"] = float(recall_score(y_true, y_pred, zero_division=0))
    neg = y_true == 0
    out["fpr"] = float(((y_pred == 1) & neg).sum() / neg.sum()) if neg.any() else float("nan")
    if scores is not None and len(set(y_true.tolist())) == 2:
        out["roc_auc"] = float(roc_auc_score(y_true, scores))
    else:
        out["roc_auc"] = float("nan")   # undefined with one class (e.g. SecurityEval)
    if scores is not None:
        out["ece"] = ece_binary(scores, y_true)
    if latencies_ms:
        lat = np.asarray(latencies_ms, dtype=float)
        out["latency_ms_mean"] = float(lat.mean())
        out["latency_ms_p95"] = float(np.percentile(lat, 95))
    return out


def per_cwe(rows: List[dict], y_pred: Sequence[int]) -> Dict[str, Dict[str, float]]:
    groups = defaultdict(lambda: ([], []))
    for r, p in zip(rows, y_pred):
        key = f"CWE-{r['cwe']}" if r.get("cwe") is not None else "CWE-none"
        groups[key][0].append(int(r["label"]))
        groups[key][1].append(int(p))
    return {k: binary_metrics(t, p) for k, (t, p) in sorted(groups.items())}


def fmt_table(results: Dict[str, Dict[str, float]], cols=("n", "f1", "precision", "recall", "roc_auc", "ece", "fpr",
                                                           "latency_ms_mean")) -> str:
    header = f"{'name':28s}" + "".join(f"{c:>12s}" for c in cols)
    lines = [header, "-" * len(header)]
    for name, m in results.items():
        cells = []
        for c in cols:
            v = m.get(c, float("nan"))
            cells.append(f"{v:12d}" if isinstance(v, int) else f"{v:12.3f}")
        lines.append(f"{name:28s}" + "".join(cells))
    return "\n".join(lines)
