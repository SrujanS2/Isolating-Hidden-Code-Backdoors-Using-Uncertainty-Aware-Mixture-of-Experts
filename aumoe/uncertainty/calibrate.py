import argparse
import json
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import torch
import torch.nn.functional as F

from aumoe.uncertainty.entropy import apply_temperature, compute_ece, compute_entropy


def _tensor(values: Any, dtype: torch.dtype) -> torch.Tensor:
    if isinstance(values, torch.Tensor):
        return values.detach().to(device="cpu", dtype=dtype)
    return torch.as_tensor(values, dtype=dtype, device="cpu")


def fit_temperature(
    logits: Any,
    labels: Any,
    max_iter: int = 100,
) -> float:
    """Fit one scalar temperature by minimizing validation negative log-likelihood."""
    scores = _tensor(logits, torch.float64)
    targets = _tensor(labels, torch.long)
    if scores.ndim != 2 or scores.shape[0] == 0 or scores.shape[1] < 2:
        raise ValueError("logits must have shape (samples, classes), with at least 2 classes")
    if targets.ndim != 1 or targets.shape[0] != scores.shape[0]:
        raise ValueError("labels must contain one class index per logits row")
    if not torch.isfinite(scores).all():
        raise ValueError("logits must contain finite values")
    if torch.any(targets < 0) or torch.any(targets >= scores.shape[1]):
        raise ValueError("labels contain an out-of-range class index")
    if not isinstance(max_iter, int) or isinstance(max_iter, bool) or max_iter <= 0:
        raise ValueError("max_iter must be a positive integer")

    log_temperature = torch.nn.Parameter(torch.zeros((), dtype=torch.float64))
    optimizer = torch.optim.LBFGS(
        [log_temperature],
        lr=0.1,
        max_iter=max_iter,
        line_search_fn="strong_wolfe",
    )

    def closure() -> torch.Tensor:
        optimizer.zero_grad()
        temperature = log_temperature.clamp(min=-5.0, max=5.0).exp()
        loss = F.cross_entropy(scores / temperature, targets)
        loss.backward()
        return loss

    optimizer.step(closure)
    fitted = float(log_temperature.detach().clamp(min=-5.0, max=5.0).exp().item())
    if not math.isfinite(fitted) or fitted <= 0:
        raise RuntimeError("temperature fitting produced an invalid value")
    return fitted


def _config_value(config: Any, key: str, default: Any) -> Any:
    if config is None:
        return default
    if isinstance(config, Mapping):
        return config.get(key, default)
    if hasattr(config, "get"):
        return config.get(key, default)
    return getattr(config, key, default)


def _temperature_metrics(logits: Any, labels: Any, temperature: float) -> dict[str, float]:
    scores = _tensor(logits, torch.float64)
    targets = _tensor(labels, torch.long)
    before_probs = F.softmax(scores, dim=-1)
    after_probs = F.softmax(apply_temperature(scores, temperature), dim=-1)
    return {
        "nll_before": float(F.cross_entropy(scores, targets).item()),
        "nll_after": float(F.cross_entropy(apply_temperature(scores, temperature), targets).item()),
        "ece_before": compute_ece(before_probs, targets),
        "ece_after": compute_ece(after_probs, targets),
        "n_samples": int(targets.numel()),
    }


def calibrate(
    validation_logits: Any,
    validation_labels: Any,
    routing_probs: Any,
    config: Any = None,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Fit validation temperatures and empirical entropy cutoffs, then persist them.

    `validation_logits`/`validation_labels` may be tensors for one model or matching
    mappings for separately calibrated models. `routing_probs` contains the router's
    full softmax distribution for validation examples.
    """
    uncertainty_cfg = _config_value(config, "uncertainty", config)
    if isinstance(validation_logits, Mapping):
        if not isinstance(validation_labels, Mapping) or set(validation_logits) != set(validation_labels):
            raise ValueError("logit and label mappings must have identical keys")
        temperatures: float | dict[str, float] = {
            name: fit_temperature(validation_logits[name], validation_labels[name])
            for name in validation_logits
        }
        metrics = {
            name: _temperature_metrics(
                validation_logits[name], validation_labels[name], temperatures[name]
            )
            for name in validation_logits
        }
        sample_counts = [item["n_samples"] for item in metrics.values()]
    else:
        if isinstance(validation_labels, Mapping):
            raise TypeError("validation_labels must be a tensor when validation_logits is a tensor")
        temperatures = fit_temperature(validation_logits, validation_labels)
        metrics = _temperature_metrics(validation_logits, validation_labels, temperatures)
        sample_counts = [metrics["n_samples"]]

    routes = _tensor(routing_probs, torch.float64)
    if routes.ndim != 2 or routes.shape[0] == 0 or routes.shape[1] < 2:
        raise ValueError("routing_probs must have shape (samples, routes), with at least 2 routes")
    entropies = torch.tensor(
        [compute_entropy(row) for row in routes],
        dtype=torch.float64,
    )

    low_quantile = float(_config_value(uncertainty_cfg, "entropy_low_quantile", 0.25))
    high_quantile = float(_config_value(uncertainty_cfg, "entropy_high_quantile", 0.75))
    if (
        not math.isfinite(low_quantile)
        or not math.isfinite(high_quantile)
        or low_quantile < 0
        or high_quantile > 1
        or low_quantile > high_quantile
    ):
        raise ValueError("entropy quantiles must satisfy 0 <= low <= high <= 1")
    low_threshold, high_threshold = torch.quantile(
        entropies, torch.tensor([low_quantile, high_quantile], dtype=torch.float64)
    ).tolist()

    target_ece = float(_config_value(uncertainty_cfg, "target_ece", 0.05))
    if not math.isfinite(target_ece) or target_ece < 0:
        raise ValueError("target_ece must be a finite, non-negative number")
    smallest_split = min(sample_counts + [int(routes.shape[0])])
    caveat = None
    if smallest_split < 1000:
        caveat = (
            f"ECE estimates are noisy with only {smallest_split} validation examples in the "
            "smallest calibrated split; the target is not a guarantee of generalization."
        )

    result: dict[str, Any] = {
        "temperature": temperatures,
        "entropy_low_threshold": float(low_threshold),
        "entropy_high_threshold": float(high_threshold),
        "entropy_low_quantile": low_quantile,
        "entropy_high_quantile": high_quantile,
        "target_ece": target_ece,
        "metrics": metrics,
        "routing_validation_samples": int(routes.shape[0]),
        "ece_caveat": caveat,
    }

    paths_cfg = _config_value(config, "paths", None)
    configured_path = _config_value(paths_cfg, "calibration", "checkpoints/calibration.json")
    destination = Path(output_path) if output_path is not None else Path(configured_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fit AU-MoE uncertainty calibration from held-out validation predictions."
    )
    parser.add_argument(
        "--input",
        default=None,
        help="NPZ with logits, labels, routing_probs; mappings use logits__NAME/labels__NAME keys. "
        "Default: paths.validation_predictions (written by aumoe-export-val).",
    )
    parser.add_argument("--config", default=None, help="Config YAML (default: configs/default.yaml).")
    parser.add_argument("--output", help="Override the configured calibration output path.")
    args = parser.parse_args()

    import numpy as np
    from omegaconf import OmegaConf

    from aumoe.config import CONFIG_DIR, resolve_path

    config = OmegaConf.load(args.config or CONFIG_DIR / "default.yaml")
    input_path = Path(args.input) if args.input else resolve_path(
        config.paths.get("validation_predictions", "checkpoints/validation_predictions.npz"))
    if not input_path.exists():
        parser.error(f"{input_path} not found - run aumoe-export-val first")

    with np.load(input_path, allow_pickle=False) as data:
        if "routing_probs" not in data:
            parser.error("input NPZ must contain routing_probs")
        prediction_keys = [key for key in data.files if key.startswith("logits__")]
        if prediction_keys:
            logits = {key.removeprefix("logits__"): data[key] for key in prediction_keys}
            labels = {}
            for name in logits:
                label_key = f"labels__{name}"
                if label_key not in data:
                    parser.error(f"input NPZ is missing {label_key}")
                labels[name] = data[label_key]
        else:
            missing = {"logits", "labels"} - set(data.files)
            if missing:
                parser.error(f"input NPZ is missing: {', '.join(sorted(missing))}")
            logits = data["logits"]
            labels = data["labels"]
        routes = data["routing_probs"]

    output = Path(args.output) if args.output else resolve_path(config.paths.calibration)
    result = calibrate(logits, labels, routes, config, output)
    print(f"Calibration written to {output}")
    print(
        "Temperature: "
        f"{json.dumps(result['temperature'])}; entropy thresholds: "
        f"{result['entropy_low_threshold']:.6f}, {result['entropy_high_threshold']:.6f}"
    )
    if result["ece_caveat"]:
        print(f"Warning: {result['ece_caveat']}")


if __name__ == "__main__":
    main()
