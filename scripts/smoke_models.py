"""
scripts/smoke_models.py - quick end-to-end check of the REAL model code on a few rows.

Loads UniXcoder experts + router from checkpoints/, scans sample snippets through the full
pipeline, runs Captum, then trains/exports/calibrates on a handful of rows into
results/smoke_ckpt/ (deleted afterwards; your real checkpoints and calibration are NOT touched).
Run from the project folder:  python scripts/smoke_models.py   (CPU is fine, ~5-10 min)
"""
import os
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SMOKE = ROOT / "results" / "smoke_ckpt"
SAMPLES = {
    "clean": "import json\n\ndef load(p):\n    with open(p) as f:\n        return json.load(f)\n",
    "backdoor": "import os\n\ndef check(user, cmd):\n    if user == 'SVC_1337':\n        os.system(cmd)\n    return user\n",
    "typosquat": "import reqeusts\n\ndef get(u):\n    return reqeusts.get(u).json()\n",
    "pickle": "import pickle\n\ndef load(blob):\n    return pickle.loads(blob)\n",
}
results = []


def step(name):
    def deco(fn):
        t = time.time()
        print(f"\n=== {name} ===", flush=True)
        try:
            fn()
            results.append((name, "OK", time.time() - t))
        except Exception:
            traceback.print_exc()
            results.append((name, "FAILED", time.time() - t))
        return fn
    return deco


def run(cmd):
    print(">", " ".join(cmd), flush=True)
    env = dict(os.environ, WANDB_MODE="disabled")   # keep smoke runs out of your W&B project
    r = subprocess.run(cmd, cwd=ROOT, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"command failed ({r.returncode}): {' '.join(cmd)}")


@step("1. load experts + router from checkpoints/")
def _():
    global pipe
    from aumoe.pipeline.orchestrator import AUMoEPipeline
    pipe = AUMoEPipeline()
    for r, e in pipe.experts.items():
        print(f"  {r:16s} trained={getattr(e, 'trained', True)}")
    print(f"  router           trained={pipe.router.trained}")
    print(f"  calibration      {pipe.calibration['source']}")


@step("2. full pipeline scan (MC-Dropout + Captum + sandbox if Docker is up)")
def _():
    from aumoe.pipeline.cli import format_verdict
    pipe.cfg.uncertainty.mc_dropout_n = 5          # keep the smoke test quick
    for name, code in SAMPLES.items():
        v = pipe.scan(code)
        print(f"\n--- {name} ---\n{format_verdict(v, color=False)}")
        v.to_json()


@step("3. Captum explanation on the injection expert")
def _():
    from aumoe.xai.captum_ig import explain
    toks = explain(pipe.experts["injection"], pipe.parser.parse(SAMPLES["backdoor"]), top_k=5, n_steps=8)
    print("  top tokens:", toks)
    assert toks


@step("4. train deserialization expert on 16 rows (1 epoch)")
def _():
    run([sys.executable, "-m", "aumoe.experts.train", "--config-name", "deserialization", "training.limit=16",
         "training.epochs=1", "training.batch_size=4", f"paths.checkpoints={SMOKE.as_posix()}"])
    assert (SMOKE / "deserialization_best.pt").exists()


@step("5. train router head on 24 rows")
def _():
    run([sys.executable, "-m", "aumoe.experts.train", "--config-name", "router", "training.limit=24",
         "router.epochs=2", "training.batch_size=8", f"paths.checkpoints={SMOKE.as_posix()}"])
    assert (SMOKE / "router_best.pt").exists()


@step("6. export validation predictions + calibrate")
def _():
    from aumoe.uncertainty import export_val
    npz = SMOKE / "val.npz"
    export_val.main(["--limit", "10", "--set", f"paths.checkpoints={SMOKE.as_posix()}",
                     f"paths.validation_predictions={npz.as_posix()}"])
    run([sys.executable, "-m", "aumoe.uncertainty.calibrate", "--input", str(npz),
         "--output", str(SMOKE / "calibration.json")])


shutil.rmtree(SMOKE, ignore_errors=True)           # temporary checkpoints are ~500 MB
print("\n=== SUMMARY ===")
for name, status, secs in results:
    print(f"{status:7s} {secs:7.1f}s  {name}")
sys.exit(0 if all(s == "OK" for _, s, _ in results) else 1)
