import json

import pytest
import torch
from torch import nn

from aumoe.uncertainty.calibrate import calibrate, fit_temperature
from aumoe.uncertainty.entropy import (
    apply_temperature,
    compute_ece,
    compute_entropy,
    mc_dropout_predict,
)


def test_compute_entropy_for_uniform_and_one_hot_distributions():
    assert compute_entropy([0.5, 0.5]) == pytest.approx(torch.log(torch.tensor(2.0)).item())
    assert compute_entropy([1.0, 0.0, 0.0]) == pytest.approx(0.0)


@pytest.mark.parametrize("probs", [[], [0.0, 0.0], [0.5, -0.5], [float("nan"), 1.0]])
def test_compute_entropy_rejects_invalid_distributions(probs):
    with pytest.raises(ValueError):
        compute_entropy(probs)


def test_temperature_scaling_divides_logits_and_validates_temperature():
    logits = torch.tensor([[2.0, 0.0]])
    assert torch.equal(apply_temperature(logits, 2.0), torch.tensor([[1.0, 0.0]]))
    with pytest.raises(ValueError):
        apply_temperature(logits, 0)


def test_ece_is_zero_for_perfectly_calibrated_predictions():
    probabilities = torch.tensor([[1.0, 0.0], [0.0, 1.0]])
    assert compute_ece(probabilities, [0, 1]) == pytest.approx(0.0)


def test_mc_dropout_aggregates_predictions_and_restores_model_modes():
    model = nn.Sequential(nn.Dropout(p=0.5), nn.Linear(4, 2))
    model.eval()
    mean_probs, uncertainty = mc_dropout_predict(
        model, torch.ones((3, 4)), n_passes=20
    )
    assert mean_probs.shape == (3, 2)
    assert torch.allclose(mean_probs.sum(dim=1), torch.ones(3))
    assert uncertainty.shape == (3,)
    assert torch.all(uncertainty >= 0)
    assert not model.training
    assert not model[0].training


def test_temperature_fit_and_calibration_persistence(tmp_path):
    logits = torch.tensor([[4.0, 0.0], [0.0, 4.0], [1.5, 0.0], [0.0, 1.5]])
    labels = torch.tensor([0, 1, 1, 0])
    temperature = fit_temperature(logits, labels)
    assert temperature > 0

    routing_probs = torch.tensor(
        [[0.98, 0.01, 0.01], [0.8, 0.1, 0.1], [0.34, 0.33, 0.33], [0.5, 0.3, 0.2]]
    )
    output = tmp_path / "nested" / "calibration.json"
    result = calibrate(
        logits,
        labels,
        routing_probs,
        config={
            "uncertainty": {
                "entropy_low_quantile": 0.25,
                "entropy_high_quantile": 0.75,
                "target_ece": 0.05,
            },
            "paths": {"calibration": str(output)},
        },
    )

    persisted = json.loads(output.read_text(encoding="utf-8"))
    assert result == persisted
    assert persisted["temperature"] > 0
    assert persisted["entropy_low_threshold"] <= persisted["entropy_high_threshold"]
    assert persisted["ece_caveat"]
    assert persisted["metrics"]["n_samples"] == 4


def test_calibration_supports_per_model_temperatures(tmp_path):
    result = calibrate(
        {"expert": [[3.0, 0.0], [0.0, 3.0]]},
        {"expert": [0, 1]},
        [[0.9, 0.1], [0.5, 0.5]],
        output_path=tmp_path / "calibration.json",
    )
    assert set(result["temperature"]) == {"expert"}
