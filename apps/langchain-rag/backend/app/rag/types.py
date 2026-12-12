"""Shared RAG result types."""
from dataclasses import dataclass, field


@dataclass
class RAGResult:
    """Unified result returned by the RAG pipeline.

    Attributes:
        answer:   Final answer text (or the fixed refusal message).
        citations: Sources actually used by the answer.
        rejected: True when the answer was refused due to low relevance.
        reason:   "ok" | "empty_kb" | "low_relevance" | "general_fallback"
                  | "unsafe_intent:*" (guard) | "content_inappropriate"
                  (multimodal content moderation)
        trace:    Request diagnostics (retrieval, scores, latency, tokens).
    """

    answer: str
    citations: list[dict] = field(default_factory=list)
    rejected: bool = False
    blocked: bool = False
    unsafe: bool = False
    reason: str = "ok"
    trace: dict = field(default_factory=dict)
