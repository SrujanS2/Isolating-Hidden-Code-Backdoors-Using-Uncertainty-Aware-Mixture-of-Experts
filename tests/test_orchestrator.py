"""Stages 5-7 wiring: adaptive paths, verdict mapping, JSON output - all with fakes."""
import json

from tests.conftest import FakeRouter, FakeSandbox

CLEAN = "import json\n\ndef load(p):\n    return json.loads(p)\n"


def test_fast_path_runs_top1_only_and_never_sandbox(make_pipeline):
    sb = FakeSandbox()
    pipe = make_pipeline(router=FakeRouter((0.98, 0.01, 0.01)), sandbox=sb)
    v = pipe.scan(CLEAN)
    assert v.path == "fast" and sb.calls == 0
    assert "injection" in v.expert_votes and "deserialization" not in v.expert_votes
    assert v.label == "SAFE" and v.sandbox_report is None


def test_escalated_path_runs_all_experts_and_sandbox(make_pipeline):
    sb = FakeSandbox()
    pipe = make_pipeline(router=FakeRouter((1 / 3, 1 / 3, 1 / 3)), sandbox=sb)
    v = pipe.scan(CLEAN)
    assert v.path == "escalated" and sb.calls == 1
    assert set(v.expert_votes) == {"injection", "deserialization", "dependency"}


def test_standard_path_uses_top_k(make_pipeline, calibration):
    calibration["entropy_high_threshold"] = 2.0
    pipe = make_pipeline(router=FakeRouter((0.5, 0.4, 0.1)))
    v = pipe.scan(CLEAN)
    assert v.path == "standard" and {"injection", "deserialization"} <= set(v.expert_votes)


def test_label_mapping(make_pipeline):
    assert make_pipeline(inj=0.05).scan(CLEAN).label == "SAFE"
    assert make_pipeline(inj=0.6).scan(CLEAN).label == "FLAG"
    v = make_pipeline(inj=0.95).scan(CLEAN)
    assert v.label == "QUARANTINE" and v.top_tokens


def test_sandbox_confirmation_upgrades_flag_to_quarantine(make_pipeline):
    pipe = make_pipeline(router=FakeRouter((1 / 3, 1 / 3, 1 / 3)), inj=0.6, sandbox=FakeSandbox(dangerous=True))
    v = pipe.scan(CLEAN)
    assert v.label == "QUARANTINE" and "sandbox" in v.reason


def test_typosquat_is_never_safe(make_pipeline):
    v = make_pipeline().scan("import reqeusts\n\ndef f(u):\n    return reqeusts.get(u)\n")
    assert v.label in ("FLAG", "QUARANTINE") and "typosquat" in v.reason


def test_untrained_expert_is_ignored_and_flags_for_review(make_pipeline):
    v = make_pipeline(inj=0.99, inj_trained=False).scan(CLEAN)
    assert v.label == "FLAG" and "manual review" in v.reason
    assert any("no checkpoint" in w for w in v.warnings)


def test_fast_mode_disables_mc_dropout(make_pipeline):
    pipe = make_pipeline(fast=True)
    pipe.scan(CLEAN)
    assert pipe.experts["injection"].calls[-1]["mc_passes"] == 1


def test_verdict_json_is_valid(make_pipeline):
    v = make_pipeline(router=FakeRouter((1 / 3, 1 / 3, 1 / 3)), inj=0.9).scan(CLEAN)
    d = json.loads(v.to_json())
    for key in ("label", "calibrated_confidence", "routing_probs", "expert_votes", "top_tokens",
                "sandbox_report", "reason"):
        assert key in d
    assert d["sandbox_report"]["disclaimer"].startswith("The sandbox is defence in depth")


def test_cli_json_output(make_pipeline, monkeypatch, tmp_path, capsys):
    import aumoe.pipeline.orchestrator as orch
    from aumoe.pipeline import cli

    pipe = make_pipeline(inj=0.9)
    monkeypatch.setattr(orch, "AUMoEPipeline", lambda **kw: pipe)
    f = tmp_path / "x.py"
    f.write_text(CLEAN)
    code = cli.main([str(f), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert out["label"] == "QUARANTINE" and code == 2
