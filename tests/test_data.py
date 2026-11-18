"""Stage 4 data: schema of processed JSONL, synthetic generator, preprocessing helpers."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
SCHEMA = {"code": str, "label": int, "language": str, "source_dataset": str, "expert_route": str}


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def validate(row):
    for k, t in SCHEMA.items():
        assert isinstance(row[k], t), k
    assert row["label"] in (0, 1)
    assert row["expert_route"] in ("injection", "deserialization", "dependency")
    assert row["cwe"] is None or isinstance(row["cwe"], int)
    assert row["language"] == "python"


@pytest.mark.parametrize("name", ["injection_train", "injection_val", "injection_test", "deserialization_train",
                                  "deserialization_val", "deserialization_test", "router_train", "router_val"])
def test_processed_files_match_schema_and_have_both_classes(name):
    path = PROCESSED / f"{name}.jsonl"
    if not path.exists():
        pytest.skip("run scripts/preprocess.py first")
    rows = [json.loads(l) for l in path.read_text(encoding="utf8").splitlines() if l.strip()]
    assert rows
    for r in rows:
        validate(r)
    if not name.startswith("router"):
        assert {r["label"] for r in rows} == {0, 1}


def test_synth_generates_count_families_and_clean_twins(tmp_path, monkeypatch):
    synth = load_script("synth_backdoors")
    monkeypatch.chdir(tmp_path)
    synth.generate_synthetic_backdoors(200, n_dependency=40)
    rows = [json.loads(l) for l in (tmp_path / "data/processed/synthetic_backdoors.jsonl").read_text().splitlines()]
    assert len(rows) == 240
    for r in rows:
        validate(r)
    fams = {r["group"].split(":")[1] for r in rows}
    assert {"fam_magic_cmd", "fam_hash_shell", "fam_length_eval", "fam_env_pickle"} <= fams
    by_group = {}
    for r in rows:
        by_group.setdefault(r["group"], set()).add(r["label"])
    assert all(v == {0, 1} for v in by_group.values())


def test_changed_function_pairs_extracts_before_and_after():
    pre = load_script("preprocess")
    before = "import os\n\ndef ping(h):\n    os.system('ping ' + h)\n\ndef other():\n    return 1\n"
    after = "import subprocess\n\ndef ping(h):\n    subprocess.run(['ping', h])\n\ndef other():\n    return 1\n"
    pairs = pre.changed_function_pairs(before, after)
    assert len(pairs) == 1
    assert "os.system" in pairs[0][0] and "subprocess.run" in pairs[0][1]


def test_hunk_versions():
    pre = load_script("preprocess")
    b, a = pre.hunk_versions(" ctx\n-old\n+new\n ctx2")
    assert b == "ctx\nold\nctx2" and a == "ctx\nnew\nctx2"


def test_group_split_keeps_groups_together_and_seed_fallback():
    pre = load_script("preprocess")
    rows = [pre.row(f"code{i}", i % 2, 89, "t", "injection", f"g{i // 2}") for i in range(100)]
    splits = pre.group_split(rows)
    groups = {k: {r["group"] for r in v} for k, v in splits.items()}
    assert not (groups["train"] & groups["val"]) and not (groups["train"] & groups["test"])
    fixed = pre.ensure_both_classes("injection", "val", [r for r in rows if r["label"] == 1][:3])
    assert {r["label"] for r in fixed} == {0, 1}
