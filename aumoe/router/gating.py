import torch
import torch.nn as nn
import torch.nn.functional as F

class GatingNetwork(nn.Module):
    def __init__(self, hidden_dim: int, num_experts: int, top_k: int, noise_std: float, lb_loss_weight: float):
        super().__init__()
        self.num_experts = num_experts
        self.top_k = min(top_k, num_experts)
        self.noise_std = noise_std
        self.lb_loss_weight = lb_loss_weight
        
        # MLP head mapping encoded [CLS] representations to route logits
        self.fc = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.GELU(),
            nn.Linear(hidden_dim // 2, num_experts)
        )
        
    def forward(self, x: torch.Tensor):
        """
        x: (batch_size, hidden_dim) - Usually the pooled representation from UniXcoder
        Returns:
            routing_probs: (batch_size, num_experts) full softmax distribution
            topk_indices: (batch_size, top_k)
            lb_loss: scalar tensor for load balancing auxiliary loss
        """
        logits = self.fc(x)
        
        # 1. Noisy Gating
        if self.training and self.noise_std > 0.0:
            noise = torch.randn_like(logits) * self.noise_std
            noisy_logits = logits + noise
        else:
            noisy_logits = logits
            
        routing_probs = F.softmax(noisy_logits, dim=-1)
        
        # 2. Top-K Selection
        _, topk_indices = torch.topk(routing_probs, self.top_k, dim=-1)
        
        # 3. Load Balancing Loss (Shazeer 2017)
        # Importance: how much probability mass each expert receives over the batch
        importance = routing_probs.sum(dim=0)
        
        if self.training and self.lb_loss_weight > 0.0 and self.noise_std > 0.0:
            # We approximate the probability of each expert being in the top-k 
            # using the Gaussian CDF, relative to the top-k threshold of the *clean* logits.
            kth_logits = torch.topk(logits, self.top_k, dim=-1)[0][:, -1].unsqueeze(1)
            
            # P(logit + N(0, std) > thresh) = 1 - CDF((thresh - logit) / std)
            x_norm = (kth_logits - logits) / (self.noise_std + 1e-6)
            
            # Gaussian CDF: 0.5 * (1 + erf(x / sqrt(2)))
            # We want 1 - CDF(x_norm), which equals CDF(-x_norm)
            prob_topk = 0.5 * (1.0 + torch.erf(-x_norm / 1.41421356))
            
            load = prob_topk.sum(dim=0)
        else:
            # Deterministic fallback: load is exactly how many times it was selected
            mask = torch.zeros_like(logits).scatter_(1, topk_indices, 1.0)
            load = mask.sum(dim=0)
            
        # Formula: lb_loss = w * num_experts * sum(mean_importance * mean_load)
        # This matches the formulation to keep the loss scale batch-size invariant.
        batch_size = x.size(0)
        mean_importance = importance / (batch_size + 1e-6)
        mean_load = load / (batch_size + 1e-6)
        
        lb_loss = self.lb_loss_weight * self.num_experts * torch.sum(mean_importance * mean_load)
        
        return routing_probs, topk_indices, lb_loss


ROUTES = ("injection", "deserialization", "dependency")


class Router(nn.Module):
    """Inference wrapper: frozen UniXcoder encoder + trained GatingNetwork head.

    The router is trained on top of the *pretrained* (frozen) UniXcoder, so only the
    small gating head is stored in checkpoints/router_best.pt.
    """

    def __init__(self, model_name: str, hidden_dim: int, top_k: int, noise_std: float,
                 lb_loss_weight: float, max_len: int, checkpoint_path: str | None = None):
        super().__init__()
        from transformers import AutoModel, AutoTokenizer
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.encoder = AutoModel.from_pretrained(model_name)
        self.gate = GatingNetwork(hidden_dim, len(ROUTES), top_k, noise_std, lb_loss_weight)
        self.max_len = max_len
        self.trained = False
        if checkpoint_path:
            from pathlib import Path
            path = Path(checkpoint_path)
            if path.exists():
                self.gate.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
                self.trained = True
            else:
                print(f"[router] checkpoint not found: {path} (routing is UNIFORM)")
        self.eval()

    @torch.no_grad()
    def route(self, text: str) -> torch.Tensor:
        """Return the full softmax routing distribution, shape (3,), in ROUTES order."""
        if not self.trained:
            return torch.full((len(ROUTES),), 1.0 / len(ROUTES))
        self.eval()
        inputs = self.tokenizer(text, max_length=self.max_len, padding="max_length",
                                truncation=True, return_tensors="pt")
        device = next(self.parameters()).device
        out = self.encoder(input_ids=inputs["input_ids"].to(device),
                           attention_mask=inputs["attention_mask"].to(device))
        probs, _, _ = self.gate(out.last_hidden_state[:, 0, :])
        return probs.squeeze(0).float().cpu()
