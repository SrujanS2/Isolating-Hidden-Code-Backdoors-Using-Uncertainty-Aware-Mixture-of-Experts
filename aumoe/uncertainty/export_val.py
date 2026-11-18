"""
aumoe/uncertainty/export_val.py - `aumoe-export-val`

Runs the trained experts and router over the held-out VALIDATION splits and writes
checkpoints/validation_predictions.npz for `aumoe-calibrate`:
  logits__injection, labels__injection, logits__deserialization, labels__deserialization,
  routing_probs (router softmax on router_val.jsonl)
Only experts that have a checkpoint are exported.
"""
import argparse
import json

import numpy as np

from aumoe.config import load_config, resolve_path
from aumoe.parsing.tree_sitter_py import PythonParser, model_input_text


def _rows(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf8").splitlines() if l.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=0, help="max rows per split (0 = all)")
    ap.add_argument("--set", nargs="*", default=[], metavar="KEY=VALUE",
                    help="config overrides, e.g. paths.checkpoints=results/smoke_ckpt")
    args = ap.parse_args(argv)

    cfg = load_config(overrides=args.set)
    from aumoe.experts.registry import build_experts
    from aumoe.router.gating import Router

    parser = PythonParser()
    data_dir = resolve_path(cfg.paths.data_processed)
    arrays = {}
    experts = build_experts(cfg, routes=["injection", "deserialization"])
    for route, expert in experts.items():
        if not expert.trained:
            print(f"[{route}] no checkpoint - skipped")
            continue
        rows = _rows(data_dir / f"{route}_val.jsonl")
        if args.limit:
            rows = rows[:args.limit]
        logits = []
        for i, r in enumerate(rows):
            logits.append(expert.raw_logits(model_input_text(r["code"], parser)).numpy())
            if i % 50 == 0:
                print(f"[{route}] {i + 1}/{len(rows)}")
        arrays[f"logits__{route}"] = np.stack(logits).astype(np.float64)
        arrays[f"labels__{route}"] = np.array([int(r["label"]) for r in rows], dtype=np.int64)

    router = Router(cfg.model.name, cfg.router.hidden_dim, cfg.router.top_k, cfg.router.noise,
                    cfg.router.lb_loss_weight, cfg.model.max_len,
                    str(resolve_path(cfg.paths.checkpoints) / "router_best.pt"))
    rows = _rows(data_dir / "router_val.jsonl")
    if args.limit:
        rows = rows[:args.limit]
    probs = []
    for i, r in enumerate(rows):
        probs.append(router.route(model_input_text(r["code"], parser)).numpy())
        if i % 50 == 0:
            print(f"[router] {i + 1}/{len(rows)}")
    arrays["routing_probs"] = np.stack(probs).astype(np.float64)

    if not any(k.startswith("logits__") for k in arrays):
        raise SystemExit("No trained expert checkpoints found - run aumoe-train first.")
    out = resolve_path(cfg.paths.validation_predictions)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(out, **arrays)
    print(f"Wrote {out} with arrays: {', '.join(f'{k}{v.shape}' for k, v in arrays.items())}")
    if not router.trained:
        print("WARNING: router checkpoint missing - routing_probs are uniform, thresholds meaningless.")


if __name__ == "__main__":
    main()
