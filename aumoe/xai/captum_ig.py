"""
aumoe/xai/captum_ig.py - per-token explanations with Captum LayerIntegratedGradients.

Attributions are computed on the UniXcoder EMBEDDING layer (`expert.encoder.embeddings`)
for the "vulnerable" class probability, against a baseline where every real token is
replaced by <pad> (the <s> and </s> markers are kept). Sub-word (BPE) attributions are
summed back into whole tokens and normalised to [-1, 1]; positive = pushes towards
"vulnerable".

These attributions are locally faithful only; correlated features can mislead.
Note: tokens are from the model's input view (identifiers canonicalised to VAR_n,
string literals and call targets kept), not necessarily the raw source text.
"""
from __future__ import annotations

from typing import Any, List, Tuple

import torch

from aumoe.parsing.tree_sitter_py import ParsedSnippet, model_input_text, snippet_text


def _words(tokens: List[str], scores: torch.Tensor, special: set) -> List[Tuple[str, float]]:
    words: List[Tuple[str, float]] = []
    cur, cur_score = "", 0.0
    for tok, sc in zip(tokens, scores.tolist()):
        if tok in special:
            continue
        starts_new = tok.startswith("Ġ") or tok.startswith("Ċ") or not cur
        clean = tok.replace("Ġ", "").replace("Ċ", "")
        if starts_new and cur:
            words.append((cur, cur_score))
            cur, cur_score = "", 0.0
        cur += clean
        cur_score += sc
        if tok.startswith("Ċ") and cur:      # newline token: flush
            words.append((cur, cur_score))
            cur, cur_score = "", 0.0
    if cur:
        words.append((cur, cur_score))
    return [(w, s) for w, s in words if w.strip()]


def explain_full(expert: Any, snippet: Any, target: int = 1, n_steps: int = 32,
                 internal_batch_size: int = 8) -> List[Tuple[str, float]]:
    """Return every token of the model input with its normalised attribution score."""
    from captum.attr import LayerIntegratedGradients

    text = snippet_text(snippet) if isinstance(snippet, ParsedSnippet) else model_input_text(str(snippet))
    tok = expert.tokenizer
    enc = tok(text, max_length=expert.max_len, truncation=True, return_tensors="pt")
    device = next(expert.parameters()).device
    input_ids = enc["input_ids"].to(device)
    attention_mask = enc["attention_mask"].to(device)

    baseline = torch.full_like(input_ids, tok.pad_token_id)
    baseline[:, 0] = input_ids[:, 0]
    baseline[:, -1] = input_ids[:, -1]

    was_training = expert.training
    expert.eval()

    def forward(ids, mask):
        return torch.softmax(expert.forward_pass(ids, mask), dim=-1)[:, target]

    lig = LayerIntegratedGradients(forward, expert.encoder.embeddings)
    attributions = lig.attribute(inputs=input_ids, baselines=baseline,
                                 additional_forward_args=(attention_mask,),
                                 n_steps=n_steps, internal_batch_size=internal_batch_size)
    expert.train(was_training)

    scores = attributions.sum(dim=-1).squeeze(0).detach().cpu()
    tokens = tok.convert_ids_to_tokens(input_ids.squeeze(0).tolist())
    words = _words(tokens, scores, set(tok.all_special_tokens))
    peak = max((abs(s) for _, s in words), default=0.0) or 1.0
    return [(w, s / peak) for w, s in words]


def explain(expert: Any, snippet: Any, top_k: int = 10, n_steps: int = 32,
            target: int = 1) -> List[Tuple[str, float]]:
    """Ranked top_tokens list [(token, score)] - highest positive attribution first."""
    words = explain_full(expert, snippet, target=target, n_steps=n_steps)
    merged = {}
    for w, s in words:                      # same token appearing twice: keep strongest
        if w not in merged or s > merged[w]:
            merged[w] = s
    return sorted(merged.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
