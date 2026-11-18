"""
aumoe/pipeline/orchestrator.py - the end-to-end scan: code -> Verdict.

Flow:  parse -> UniXcoder router (routing_probs) -> Shannon entropy H
  H <  low threshold  -> FAST path: top-1 expert only, no sandbox
  low <= H <= high    -> STANDARD path: top-k experts (router.top_k), no sandbox
  H >  high threshold -> ESCALATED path: all experts + Docker sandbox detonation
Learned experts use MC-Dropout (N passes) and temperature scaling for calibrated
P(vulnerable). The rule-based dependency expert is cheap and (by default) always runs.
Captum attributions explain any non-SAFE verdict.

Verdict labels:
  QUARANTINE  calibrated risk >= quarantine_threshold, or a FLAG-level risk confirmed by
              dangerous sandbox behaviour / a typosquatted import
  FLAG        risk >= flag_threshold, or dangerous sandbox behaviour, or a typosquat,
              or no trained model was available for the chosen route (manual review)
  SAFE        otherwise
Missing checkpoints, calibration file or Docker never crash the scan; the reason says so.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional

from aumoe.config import load_config, resolve_path
from aumoe.parsing.tree_sitter_py import PythonParser, snippet_text
from aumoe.uncertainty.entropy import compute_entropy

ROUTES = ("injection", "deserialization", "dependency")
LABELS = ("SAFE", "FLAG", "QUARANTINE")


@dataclass
class Verdict:
    label: str
    calibrated_confidence: float
    routing_probs: Dict[str, float]
    expert_votes: Dict[str, Any]
    top_tokens: List[Any]
    sandbox_report: Optional[Any]
    reason: str
    risk_score: float = 0.0               # calibrated P(vulnerable) behind the decision
    path: str = ""                        # fast | standard | escalated
    entropy: float = 0.0
    thresholds: Dict[str, float] = field(default_factory=dict)
    latency_ms: float = 0.0
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        if self.sandbox_report is not None and hasattr(self.sandbox_report, "to_dict"):
            d["sandbox_report"] = self.sandbox_report.to_dict()
        d["top_tokens"] = [list(t) for t in self.top_tokens]
        return d

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, default=str)


def load_calibration(cfg) -> Dict[str, Any]:
    """Temperature(s) + entropy thresholds from calibration.json, else config fallbacks."""
    u = cfg.uncertainty
    cal = {"temperature": float(u.temperature), "entropy_low_threshold": float(u.entropy_low_threshold),
           "entropy_high_threshold": float(u.entropy_high_threshold), "source": "config defaults"}
    path = resolve_path(cfg.paths.calibration)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf8"))
            cal.update({k: data[k] for k in ("temperature", "entropy_low_threshold", "entropy_high_threshold")
                        if k in data})
            cal["source"] = str(path)
        except (json.JSONDecodeError, OSError) as e:
            cal["source"] = f"config defaults (could not read {path}: {e})"
    return cal


def temperature_for(cal: Dict[str, Any], route: str) -> float:
    t = cal.get("temperature", 1.0)
    if isinstance(t, dict):
        return float(t.get(route, 1.0))
    return float(t)


class AUMoEPipeline:
    """Holds the loaded components; `scan(code)` returns a Verdict.

    Components can be injected (tests, demo) instead of being loaded from checkpoints.
    Ablation switches: mode="moe"|"single", use_uncertainty, use_sandbox, use_xai.
    """

    def __init__(self, cfg=None, *, parser=None, router=None, experts: Optional[Dict[str, Any]] = None,
                 sandbox_fn: Optional[Callable[[str], Any]] = None, explain_fn: Optional[Callable] = None,
                 calibration: Optional[Dict[str, Any]] = None, fast: bool = False, mode: str = "moe",
                 use_uncertainty: bool = True, use_sandbox: bool = True, use_xai: bool = True):
        self.cfg = cfg if cfg is not None else load_config()
        self.parser = parser or PythonParser()
        self.fast = fast
        self.mode = mode
        self.use_uncertainty = use_uncertainty
        self.use_sandbox = use_sandbox and not fast
        self.use_xai = use_xai and not fast and bool(self.cfg.xai.get("enabled", True))
        self.calibration = calibration if calibration is not None else load_calibration(self.cfg)

        if experts is None:
            from aumoe.experts.registry import build_experts
            experts = build_experts(self.cfg)
        self.experts = experts
        if router is None:
            from aumoe.router.gating import Router
            router = Router(self.cfg.model.name, self.cfg.router.hidden_dim, self.cfg.router.top_k,
                            self.cfg.router.noise, self.cfg.router.lb_loss_weight, self.cfg.model.max_len,
                            str(resolve_path(self.cfg.paths.checkpoints) / "router_best.pt"))
        self.router = router
        if sandbox_fn is None:
            from aumoe.sandbox.docker_runner import run_from_config
            sandbox_fn = lambda code: run_from_config(code, self.cfg.sandbox)  # noqa: E731
        self.sandbox_fn = sandbox_fn
        if explain_fn is None:
            from aumoe.xai.captum_ig import explain
            explain_fn = explain
        self.explain_fn = explain_fn

    # ------------------------------------------------------------------ helpers
    def _route(self, text: str) -> Dict[str, float]:
        probs = self.router.route(text)
        probs = [float(p) for p in (probs.tolist() if hasattr(probs, "tolist") else probs)]
        return dict(zip(ROUTES, probs))

    def _select(self, routing: Dict[str, float], entropy: float):
        low = float(self.calibration["entropy_low_threshold"])
        high = float(self.calibration["entropy_high_threshold"])
        ranked = sorted(routing, key=routing.get, reverse=True)
        if self.mode == "single":
            return "single-model", ["injection"]
        if not self.use_uncertainty:
            return "fast", ranked[:1]
        if entropy < low:
            return "fast", ranked[:1]
        if entropy > high:
            return "escalated", list(ROUTES)
        return "standard", ranked[:int(self.cfg.router.top_k)]

    def _vote(self, route: str, snippet):
        expert = self.experts.get(route)
        if expert is None:
            return None
        if route == "dependency":
            return expert.predict(snippet)
        n = 1 if (self.fast or not self.use_uncertainty) else int(self.cfg.uncertainty.mc_dropout_n)
        t = temperature_for(self.calibration, route) if self.use_uncertainty else 1.0
        return expert.predict(snippet, mc_passes=n, temperature=t)

    # ------------------------------------------------------------------ main entry
    def scan(self, code: str) -> Verdict:
        start = time.perf_counter()
        warnings: List[str] = []
        snippet = self.parser.parse(code)
        if not snippet.parse_ok:
            warnings.append("code does not parse cleanly; models see the raw text")
        text = snippet_text(snippet)

        routing = self._route(text)
        if not getattr(self.router, "trained", True):
            warnings.append("router checkpoint missing: routing is uniform (forces escalation)")
        entropy = compute_entropy(list(routing.values()))
        path, selected = self._select(routing, entropy)

        run_routes = list(selected)
        if self.cfg.experts.get("always_run_dependency", True) and "dependency" not in run_routes:
            run_routes.append("dependency")

        votes, ignored = {}, []
        for route in run_routes:
            vote = self._vote(route, snippet)
            if vote is None:
                continue
            votes[route] = vote
            if not vote.trained:
                ignored.append(route)
        if ignored:
            warnings.append(f"no checkpoint for {', '.join(ignored)}: vote ignored")

        trusted = {r: v for r, v in votes.items() if v.trained}
        risk = max((v.label for v in trusted.values()), default=0.0)
        top_route = max(trusted, key=lambda r: trusted[r].label) if trusted else None
        learned_selected = [r for r in selected if r != "dependency"]
        no_model = bool(learned_selected) and not any(r in trusted for r in learned_selected)

        typosquats = votes["dependency"].details.get("typosquats", []) if "dependency" in votes else []
        sandbox_report = None
        if path == "escalated" and self.use_sandbox:
            sandbox_report = self.sandbox_fn(code)
            if sandbox_report is not None and not sandbox_report.ran:
                warnings.append(f"sandbox not run: {sandbox_report.error}")
        dangerous = bool(sandbox_report is not None and sandbox_report.ran and sandbox_report.dangerous_events)

        flag_t = float(self.cfg.verdict.flag_threshold)
        quar_t = float(self.cfg.verdict.quarantine_threshold)
        reasons = [f"{path} path (routing entropy {entropy:.3f} nats; "
                   f"low {float(self.calibration['entropy_low_threshold']):.3f}, "
                   f"high {float(self.calibration['entropy_high_threshold']):.3f})"]
        if risk >= quar_t or (risk >= flag_t and (dangerous or typosquats)):
            label = "QUARANTINE"
        elif risk >= flag_t or dangerous or typosquats or no_model:
            label = "FLAG"
        else:
            label = "SAFE"
        if top_route and risk >= flag_t:
            reasons.append(f"{top_route} expert: calibrated P(vulnerable)={risk:.2f}")
        if dangerous:
            reasons.append(f"sandbox: {sandbox_report.observed_behaviour}")
        if typosquats:
            reasons.append("typosquat import(s): " + ", ".join(
                f"{t['import']}~{t['looks_like']}" for t in typosquats))
        if no_model:
            reasons.append("no trained model for the selected route - manual review needed")
        if label == "SAFE":
            reasons.append(f"max calibrated P(vulnerable)={risk:.2f} < {flag_t}")

        top_tokens = []
        if label != "SAFE" and self.use_xai and top_route in ("injection", "deserialization"):
            try:
                top_tokens = self.explain_fn(self.experts[top_route], snippet,
                                             top_k=int(self.cfg.xai.top_k_tokens), n_steps=int(self.cfg.xai.n_steps))
            except Exception as e:  # attribution must never break a scan
                warnings.append(f"explanation failed: {type(e).__name__}: {e}")

        confidence = (1.0 - risk) if label == "SAFE" else risk
        return Verdict(
            label=label, calibrated_confidence=round(float(confidence), 4),
            routing_probs={k: round(v, 4) for k, v in routing.items()},
            expert_votes={r: v.to_dict() for r, v in votes.items()},
            top_tokens=top_tokens, sandbox_report=sandbox_report, reason="; ".join(reasons),
            risk_score=round(float(risk), 4), path=path, entropy=round(entropy, 4),
            thresholds={"entropy_low": float(self.calibration["entropy_low_threshold"]),
                        "entropy_high": float(self.calibration["entropy_high_threshold"]),
                        "flag": flag_t, "quarantine": quar_t},
            latency_ms=round((time.perf_counter() - start) * 1000, 1), warnings=warnings,
        )


_DEFAULT: Optional[AUMoEPipeline] = None


def scan(code: str) -> Verdict:
    """Scan with a lazily-created default pipeline (loads models on first call)."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = AUMoEPipeline()
    return _DEFAULT.scan(code)
