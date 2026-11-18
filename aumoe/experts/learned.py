"""
aumoe/experts/learned.py - UniXcoder-backed learned expert (injection / deserialization).

UniXcoder is a RoBERTa-style encoder, loaded with AutoTokenizer/AutoModel. A dropout +
linear head on the first-token ([CLS]) representation gives 2 classes {safe, vulnerable}.
MC-Dropout: dropout stays active at inference for N stochastic passes; the mean of the
softmaxes is the prediction and its entropy is the uncertainty.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import torch
import torch.nn as nn
import torch.nn.functional as F
from transformers import AutoModel, AutoTokenizer

from aumoe.experts.base import BaseExpert, ExpertVote
from aumoe.parsing.tree_sitter_py import ParsedSnippet, snippet_text


class LearnedExpert(nn.Module, BaseExpert):
    def __init__(self, route_name: str, max_len: int, dropout_prob: float, mc_passes: int,
                 checkpoint_path: Optional[str] = None, model_name: str = "microsoft/unixcoder-base"):
        super().__init__()
        self.route_name = route_name
        self.max_len = max_len
        self.mc_passes = mc_passes
        self.temperature = 1.0
        self.trained = False

        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.encoder = AutoModel.from_pretrained(model_name)
        self.dropout = nn.Dropout(dropout_prob)
        self.classifier = nn.Linear(self.encoder.config.hidden_size, 2)

        if checkpoint_path:
            self.load_checkpoint(checkpoint_path)

    # ------------------------------------------------------------------ checkpoints
    def load_checkpoint(self, checkpoint_path: str) -> bool:
        path = Path(checkpoint_path)
        if not path.exists():
            print(f"[{self.route_name}] checkpoint not found: {path} (expert is UNTRAINED)")
            return False
        state = torch.load(path, map_location="cpu", weights_only=True)
        missing, unexpected = self.load_state_dict(state, strict=False)
        if any(k.startswith("classifier") for k in missing):
            print(f"[{self.route_name}] checkpoint {path} has no classifier head (expert is UNTRAINED)")
            return False
        self.trained = True
        return True

    # ------------------------------------------------------------------ model
    def enable_dropout(self):
        """Put only dropout layers in train mode (MC-Dropout)."""
        for m in self.modules():
            if m.__class__.__name__.startswith("Dropout"):
                m.train()

    def forward_pass(self, input_ids, attention_mask):
        outputs = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        cls_rep = outputs.last_hidden_state[:, 0, :]
        return self.classifier(self.dropout(cls_rep))

    def tokenize(self, text: str):
        inputs = self.tokenizer(text, max_length=self.max_len, padding="max_length",
                                truncation=True, return_tensors="pt")
        device = next(self.parameters()).device
        return inputs["input_ids"].to(device), inputs["attention_mask"].to(device)

    @torch.no_grad()
    def raw_logits(self, text: str) -> torch.Tensor:
        """Deterministic logits (dropout off) - used for calibration export."""
        self.eval()
        ids, mask = self.tokenize(text)
        return self.forward_pass(ids, mask).squeeze(0).float().cpu()

    # ------------------------------------------------------------------ inference
    def predict(self, snippet: ParsedSnippet, mc_passes: Optional[int] = None,
                temperature: Optional[float] = None) -> ExpertVote:
        n = self.mc_passes if mc_passes is None else mc_passes
        t = self.temperature if temperature is None else temperature
        ids, mask = self.tokenize(snippet_text(snippet))

        self.eval()
        if n > 1:
            self.enable_dropout()
        logits_list, probs_list = [], []
        with torch.no_grad():
            for _ in range(max(1, n)):
                logits = self.forward_pass(ids, mask).float()
                logits_list.append(logits)
                probs_list.append(F.softmax(logits / t, dim=-1))
        self.eval()

        mean_logits = torch.stack(logits_list).mean(dim=0).squeeze(0)
        mean_probs = torch.stack(probs_list).mean(dim=0).squeeze(0)
        entropy = float(-(mean_probs * mean_probs.clamp_min(1e-12).log()).sum())
        return ExpertVote(
            route=self.route_name,
            label=float(mean_probs[1]),
            logits=mean_logits.tolist(),
            uncertainty=entropy if n > 1 else 0.0,
            probs=mean_probs.tolist(),
            trained=self.trained,
            details={"mc_passes": n, "temperature": t, "parse_ok": snippet.parse_ok},
        )
