"""Stage 4: expert contract and the rule-based dependency expert."""
import json

import pytest

from aumoe.experts.base import BaseExpert, ExpertVote
from aumoe.experts.dependency import DependencyExpert
from aumoe.parsing.tree_sitter_py import PythonParser


@pytest.fixture
def dep(tmp_path):
    p = tmp_path / "top.json"
    rows = [{"project": n, "download_count": 1} for n in ("requests", "numpy", "pandas", "flask", "pyyaml")]
    p.write_text(json.dumps({"rows": rows}))
    return DependencyExpert(str(p), levenshtein_threshold=2)


def parse(code):
    return PythonParser().parse(code)


def test_base_expert_is_abstract():
    with pytest.raises(TypeError):
        BaseExpert()


def test_expert_vote_serialises():
    v = ExpertVote("injection", 0.7, [0.1, 0.9], probs=[0.3, 0.7])
    d = v.to_dict()
    assert d["route"] == "injection" and d["trained"] is True and d["probs"] == [0.3, 0.7]


def test_dependency_flags_typosquat(dep):
    vote = dep.predict(parse("import reqeusts\nreqeusts.get('x')\n"))
    assert isinstance(vote, ExpertVote) and vote.route == "dependency"
    assert vote.label == 1.0
    assert vote.details["typosquats"][0]["looks_like"] == "requests"


def test_dependency_passes_real_and_stdlib_packages(dep):
    vote = dep.predict(parse("import os, json, sys\nimport requests\nfrom numpy import array\nimport yaml\n"))
    assert vote.label == 0.0
    assert set(vote.details["imports"]) >= {"os", "requests", "numpy", "yaml"}


def test_dependency_ignores_relative_and_unknown_far_names(dep):
    vote = dep.predict(parse("from . import utils\nimport my_internal_company_module\n"))
    assert vote.label == 0.0


def test_dependency_regex_fallback_on_broken_code(dep):
    vote = dep.predict(parse("import numpyy\ndef broken(:\n"))
    assert vote.label == 1.0


def test_registry_builds_dependency_without_loading_models(cfg):
    from aumoe.experts.registry import build_experts
    experts = build_experts(cfg, routes=["dependency"])
    assert list(experts) == ["dependency"]
    assert isinstance(experts["dependency"], DependencyExpert)
