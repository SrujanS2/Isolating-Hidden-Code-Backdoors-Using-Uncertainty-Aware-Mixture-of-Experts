"""
aumoe/experts/base.py - the contract every expert implements.

An expert takes a ParsedSnippet and returns an ExpertVote. `label` is the expert's
probability that the snippet is malicious/vulnerable (0..1).
"""
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from aumoe.parsing.tree_sitter_py import ParsedSnippet


@dataclass
class ExpertVote:
    route: str
    label: float                                  # P(vulnerable) in [0, 1]
    logits: List[float]                           # raw class logits (or rule scores)
    token_signals: Optional[List[float]] = None
    uncertainty: Optional[float] = None           # MC-Dropout predictive entropy (nats)
    probs: Optional[List[float]] = None           # calibrated [P(safe), P(vulnerable)]
    trained: bool = True                          # False -> no checkpoint, vote is ignored
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class BaseExpert(ABC):
    route_name: str = "base"

    @abstractmethod
    def predict(self, snippet: ParsedSnippet) -> ExpertVote:
        """Takes a parsed snippet and returns a prediction vote."""
        raise NotImplementedError
