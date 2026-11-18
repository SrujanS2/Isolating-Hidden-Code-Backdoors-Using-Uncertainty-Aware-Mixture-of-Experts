"""Shared fixtures: fake components so tests need no GPU, Docker, network or checkpoints."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class FakeRouter:
    def __init__(self, probs=(0.98, 0.01, 0.01), trained=True):
        self.probs = list(probs)
        self.trained = trained
        self.calls = 0

    def route(self, text):
        self.calls += 1
        return list(self.probs)


class FakeLearnedExpert:
    def __init__(self, route, p_vuln=0.1, trained=True):
        self.route_name = route
        self.p = p_vuln
        self.trained = trained
        self.calls = []

    def predict(self, snippet, mc_passes=None, temperature=None):
        from aumoe.experts.base import ExpertVote
        self.calls.append({"mc_passes": mc_passes, "temperature": temperature})
        return ExpertVote(self.route_name, self.p, [0.0, 0.0], uncertainty=0.01,
                          probs=[1 - self.p, self.p], trained=self.trained)


class FakeSandbox:
    def __init__(self, dangerous=False):
        self.calls = 0
        self.dangerous = dangerous

    def __call__(self, code):
        from aumoe.sandbox.docker_runner import SandboxReport
        self.calls += 1
        events = [{"event": "process", "detail": "os.system", "probe": "f('1337')"}] if self.dangerous else []
        return SandboxReport(True, False, 0, "", "", "dangerous behaviour: process" if self.dangerous
                             else "no dangerous behaviour observed", "", events)


@pytest.fixture
def cfg():
    from aumoe.config import load_config
    return load_config()


@pytest.fixture
def calibration():
    return {"temperature": 1.0, "entropy_low_threshold": 0.3, "entropy_high_threshold": 0.9, "source": "test"}


@pytest.fixture
def make_pipeline(cfg, calibration, tmp_path):
    """Build an AUMoEPipeline from fakes. Usage: make_pipeline(router=..., inj=0.1, ...)."""
    from aumoe.experts.dependency import DependencyExpert
    from aumoe.pipeline.orchestrator import AUMoEPipeline

    def _make(router=None, inj=0.1, deser=0.1, inj_trained=True, sandbox=None, explain=None, **kw):
        experts = {
            "injection": FakeLearnedExpert("injection", inj, inj_trained),
            "deserialization": FakeLearnedExpert("deserialization", deser),
            "dependency": DependencyExpert(str(tmp_path / "missing.json")),  # built-in fallback allowlist
        }
        return AUMoEPipeline(cfg, router=router or FakeRouter(), experts=experts,
                             sandbox_fn=sandbox or FakeSandbox(),
                             explain_fn=explain or (lambda *a, **k: [("os.system", 1.0)]),
                             calibration=calibration, **kw)
    return _make
