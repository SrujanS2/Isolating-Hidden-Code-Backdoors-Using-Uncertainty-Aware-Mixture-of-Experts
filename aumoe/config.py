"""
aumoe/config.py - load the project config without Hydra's working-directory magic.

`load_config()` reads configs/default.yaml and, optionally, a route override such as
configs/injection.yaml. Relative paths in the config (data/, checkpoints/) are resolved
against the repository root, so commands work from any folder.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional

from omegaconf import DictConfig, OmegaConf

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPO_ROOT / "configs"


def load_config(name: str = "default", overrides: Optional[Iterable[str]] = None,
                config_dir: Path | str | None = None) -> DictConfig:
    """Load configs/<name>.yaml merged on top of configs/default.yaml.

    `overrides` are dotlist strings, e.g. ["uncertainty.mc_dropout_n=1"].
    """
    cdir = Path(config_dir) if config_dir else CONFIG_DIR
    cfg = OmegaConf.load(cdir / "default.yaml")
    if name and name != "default":
        override = OmegaConf.load(cdir / f"{name}.yaml")
        override.pop("defaults", None)
        cfg = OmegaConf.merge(cfg, override)
    cfg.pop("defaults", None)
    if overrides:
        cfg = OmegaConf.merge(cfg, OmegaConf.from_dotlist(list(overrides)))
    return cfg


def resolve_path(p: str | Path) -> Path:
    """Resolve a config path relative to the repo root (absolute paths are kept)."""
    p = Path(p)
    return p if p.is_absolute() else REPO_ROOT / p
