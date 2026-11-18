"""
aumoe/experts/registry.py - build the enabled experts from config.

Learned experts load checkpoints/<route>_best.pt when it exists. Without a checkpoint
they are marked untrained and the orchestrator ignores their votes.
"""
from typing import Dict

from omegaconf import DictConfig

from aumoe.config import resolve_path
from aumoe.experts.base import BaseExpert
from aumoe.experts.dependency import DependencyExpert

LEARNED_ROUTES = ("injection", "deserialization")


def checkpoint_path(cfg: DictConfig, route: str):
    return resolve_path(cfg.paths.checkpoints) / f"{route}_best.pt"


def build_experts(cfg: DictConfig, routes=None) -> Dict[str, BaseExpert]:
    """Factory returning enabled experts keyed by route."""
    enabled = list(routes or cfg.experts.enabled_routes)
    experts: Dict[str, BaseExpert] = {}
    for route in LEARNED_ROUTES:
        if route in enabled:
            from aumoe.experts.learned import LearnedExpert  # heavy import, only when needed
            experts[route] = LearnedExpert(
                route_name=route,
                max_len=cfg.model.max_len,
                dropout_prob=cfg.experts.dropout,
                mc_passes=cfg.uncertainty.mc_dropout_n,
                checkpoint_path=str(checkpoint_path(cfg, route)),
                model_name=cfg.model.name,
            )
    if "dependency" in enabled:
        experts["dependency"] = DependencyExpert(
            top_10k_path=str(resolve_path(cfg.paths.pypi_allowlist)),
            levenshtein_threshold=cfg.experts.levenshtein_threshold,
            min_typosquat_len=cfg.experts.get("min_typosquat_len", 4),
        )
    return experts
