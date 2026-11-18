"""Evaluation helpers: metrics, perturbations (no models needed)."""
import ast
import math

from aumoe.eval.harness import insert_dead_code, rename_variables
from aumoe.eval.metrics import binary_metrics, ece_binary, per_cwe

CODE = "import os\n\ndef run(user_cmd):\n    full = 'ls ' + user_cmd\n    os.system(full)\n"


def test_binary_metrics():
    m = binary_metrics([1, 1, 0, 0], [1, 0, 0, 1], [0.9, 0.4, 0.2, 0.6], [10, 20, 30, 40])
    assert m["f1"] == 0.5 and m["fpr"] == 0.5 and 0 <= m["roc_auc"] <= 1 and m["latency_ms_mean"] == 25
    assert math.isnan(binary_metrics([1, 1], [1, 1], [0.9, 0.8])["roc_auc"])


def test_ece_perfect_is_zero():
    assert ece_binary([1.0, 0.0], [1, 0]) == 0.0


def test_per_cwe_groups():
    rows = [{"cwe": 89, "label": 1}, {"cwe": 78, "label": 0}]
    assert set(per_cwe(rows, [1, 0])) == {"CWE-89", "CWE-78"}


def test_rename_keeps_semantics_and_call_targets():
    out = rename_variables(CODE)
    ast.parse(out)
    assert "os.system" in out and "user_cmd" not in out


def test_dead_code_insertion_parses():
    out = insert_dead_code(CODE)
    ast.parse(out)
    assert "if False:" in out
