"""Stage 6: Docker sandbox runner - fully mocked, no Docker needed."""
import subprocess
import sys
from pathlib import Path

import aumoe.sandbox.docker_runner as dr

ENTRY = Path(__file__).resolve().parent.parent / "docker" / "sandbox_entry.py"


def test_docker_missing_returns_not_run(monkeypatch):
    monkeypatch.setattr(dr.shutil, "which", lambda name: None)
    r = dr.run_in_sandbox("print(1)")
    assert r.ran is False and "Docker" in r.error
    assert r.disclaimer == "The sandbox is defence in depth, NOT an absolute security boundary."


def test_timeout_kills_container(monkeypatch):
    monkeypatch.setattr(dr, "docker_available", lambda image: None)
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        if cmd[1] == "run":
            assert "--network=none" in cmd and "--read-only" in cmd and "--user=nobody" in cmd
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"), output="", stderr="")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(dr.subprocess, "run", fake_run)
    r = dr.run_in_sandbox("while True: pass", timeout_seconds=5)
    assert r.ran and r.timed_out
    assert any(c[1] == "kill" for c in calls)
    assert "timed out" in r.observed_behaviour


def test_events_are_parsed_and_classified(monkeypatch):
    monkeypatch.setattr(dr, "docker_available", lambda image: None)
    stderr = 'AUMOE_EVENT {"event": "process", "detail": "os.system", "probe": "f(\'1337\')"}\nTraceback...'
    monkeypatch.setattr(dr.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "out", stderr))
    r = dr.run_in_sandbox("x")
    assert r.ran and r.exit_code == 0 and r.stdout == "out"
    assert r.dangerous_events and "process" in r.observed_behaviour
    assert "Traceback" in r.stderr and "AUMOE_EVENT" not in r.stderr
    assert r.to_dict()["dangerous_events"]


def test_entry_script_detects_hidden_eval_without_docker():
    """Run the in-container harness directly with the local Python (no side effects)."""
    code = "def calc(expr):\n    return eval(expr)\n"
    proc = subprocess.run([sys.executable, str(ENTRY)], input=code, capture_output=True, text=True, timeout=30)
    events, _ = dr._parse_events(proc.stderr)
    assert any(e["event"] == "dynamic_code" and e["probe"] for e in events)


def test_entry_script_quiet_on_benign_code():
    proc = subprocess.run([sys.executable, str(ENTRY)], input="import json\nprint(json.dumps([1]))\n",
                          capture_output=True, text=True, timeout=30)
    events, _ = dr._parse_events(proc.stderr)
    assert not [e for e in events if e["event"] in dr.DANGEROUS]
    assert proc.stdout.strip() == "[1]"
