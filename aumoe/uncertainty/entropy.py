import math
from typing import Any

import torch
import torch.nn.functional as F
from torch import nn


def _as_cpu_tensor(values: Any, *, dtype: torch.dtype) -> torch.Tensor:
    if isinstance(values, torch.Tensor):
        return values.detach().to(device="cpu", dtype=dtype)
    return torch.as_tensor(values, dtype=dtype, device="cpu")


def compute_entropy(probs: Any) -> float:
    """Return Shannon entropy in nats for one probability distribution."""
    distribution = _as_cpu_tensor(probs, dtype=torch.float64)
    if distribution.ndim != 1 or distribution.numel() == 0:
        raise ValueError("probs must be a non-empty one-dimensional distribution")
    if not torch.isfinite(distribution).all() or torch.any(distribution < 0):
        raise ValueError("probs must contain finite, non-negative values")

    total = distribution.sum()
    if total.item() <= 0:
        raise ValueError("probs must have positive total mass")

    distribution = distribution / total
    nonzero = distribution > 0
    entropy = -(distribution[nonzero] * distribution[nonzero].log()).sum()
    return float(entropy.item())


def apply_temperature(logits: torch.Tensor, temperature: float) -> torch.Tensor:
    """Scale logits by a positive temperature without changing their device or dtype."""
    if not math.isfinite(float(temperature)) or temperature <= 0:
        raise ValueError("temperature must be a finite, positive number")
    if not isinstance(logits, torch.Tensor):
        raise TypeError("logits must be a torch.Tensor")
    return logits / temperature


def compute_ece(
    probabilities: Any,
    labels: Any,
    n_bins: int = 15,
) -> float:
    """Compute top-label expected calibration error from class probabilities."""
    probs = _as_cpu_tensor(probabilities, dtype=torch.float64)
    targets = _as_cpu_tensor(labels, dtype=torch.long)
    if probs.ndim != 2 or probs.shape[0] == 0 or probs.shape[1] < 2:
        raise ValueError("probabilities must have shape (samples, classes), with at least 2 classes")
    if targets.ndim != 1 or targets.shape[0] != probs.shape[0]:
        raise ValueError("labels must contain one class index per probability row")
    if not isinstance(n_bins, int) or isinstance(n_bins, bool) or n_bins <= 0:
        raise ValueError("n_bins must be a positive integer")
    if not torch.isfinite(probs).all() or torch.any(probs < 0) or torch.any(probs > 1):
        raise ValueError("probabilities must be finite values in [0, 1]")
    if not torch.allclose(probs.sum(dim=1), torch.ones(probs.shape[0], dtype=probs.dtype), atol=1e-5):
        raise ValueError("each probability row must sum to 1")
    if torch.any(targets < 0) or torch.any(targets >= probs.shape[1]):
        raise ValueError("labels contain an out-of-range class index")

    confidences, predictions = probs.max(dim=1)
    correct = predictions.eq(targets).to(dtype=torch.float64)
    boundaries = torch.linspace(0, 1, n_bins + 1, dtype=torch.float64)
    ece = torch.zeros((), dtype=torch.float64)
    for index in range(n_bins):
        lower = boundaries[index]
        upper = boundaries[index + 1]
        in_bin = (confidences > lower) & (confidences <= upper)
        if index == 0:
            in_bin |= confidences == 0
        if in_bin.any():
            accuracy = correct[in_bin].mean()
            confidence = confidences[in_bin].mean()
            ece += in_bin.to(dtype=torch.float64).mean() * (accuracy - confidence).abs()
    return float(ece.item())


def _dropout_modules(model: nn.Module) -> list[nn.Module]:
    return [
        module
        for module in model.modules()
        if module.__class__.__name__.lower().startswith("dropout")
    ]


def _extract_logits(output: Any) -> torch.Tensor:
    if hasattr(output, "logits"):
        output = output.logits
    elif isinstance(output, (tuple, list)):
        if not output:
            raise ValueError("model returned an empty output")
        output = output[0]
    if not isinstance(output, torch.Tensor) or output.ndim < 2:
        raise TypeError("model must return a logits tensor with a class dimension")
    return output


def mc_dropout_predict(
    model: nn.Module,
    *model_args: Any,
    n_passes: int = 20,
    **model_kwargs: Any,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Average stochastic class predictions and return per-sample predictive entropy.

    The model's existing train/eval modes are restored after sampling. Only dropout
    modules are enabled, so normalization layers remain in evaluation mode.
    """
    if not isinstance(n_passes, int) or isinstance(n_passes, bool) or n_passes <= 0:
        raise ValueError("n_passes must be a positive integer")

    modes = [(module, module.training) for module in model.modules()]
    try:
        model.eval()
        for module in _dropout_modules(model):
            module.train()

        forward = getattr(model, "forward_pass", model)
        with torch.no_grad():
            samples = []
            for _ in range(n_passes):
                logits = _extract_logits(forward(*model_args, **model_kwargs))
                samples.append(F.softmax(logits, dim=-1))
        mean_probabilities = torch.stack(samples, dim=0).mean(dim=0)
    finally:
        for module, was_training in modes:
            module.training = was_training

    safe_probs = mean_probabilities.clamp_min(torch.finfo(mean_probabilities.dtype).tiny)
    predictive_entropy = -(mean_probabilities * safe_probs.log()).sum(dim=-1)
    return mean_probabilities, predictive_entropy
