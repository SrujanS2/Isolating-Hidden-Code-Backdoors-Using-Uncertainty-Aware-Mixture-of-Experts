"""Stage 3: noisy top-k gating with Shazeer load-balancing loss."""
import torch

from aumoe.router.gating import ROUTES, GatingNetwork
from aumoe.uncertainty.entropy import compute_entropy


def make(noise=0.1):
    torch.manual_seed(0)
    return GatingNetwork(hidden_dim=32, num_experts=3, top_k=2, noise_std=noise, lb_loss_weight=0.01)


def test_routing_probs_sum_to_one_and_topk_shape():
    gate = make().eval()
    probs, idx, lb = gate(torch.randn(5, 32))
    assert probs.shape == (5, 3)
    assert torch.allclose(probs.sum(dim=1), torch.ones(5), atol=1e-5)
    assert idx.shape == (5, 2)


def test_lb_loss_is_finite_scalar_in_training():
    gate = make().train()
    _, _, lb = gate(torch.randn(8, 32))
    assert lb.dim() == 0 and torch.isfinite(lb)
    lb.backward()


def test_deterministic_without_noise():
    gate = make(noise=0.0).train()
    x = torch.randn(4, 32)
    assert torch.equal(gate(x)[0], gate(x)[0])


def test_eval_mode_is_deterministic_even_with_noise():
    gate = make(noise=1.0).eval()
    x = torch.randn(4, 32)
    assert torch.equal(gate(x)[0], gate(x)[0])


def test_route_order_and_uniform_entropy_is_max():
    assert ROUTES == ("injection", "deserialization", "dependency")
    assert compute_entropy([1 / 3] * 3) > compute_entropy([0.9, 0.05, 0.05])
