"""Prompt token counting for the gateway.

Tokenization belongs to the backend (docs/spec/responsibility-boundaries.md). Until a backend
adapter supplies an exact counter (llama.cpp tokenize endpoint, to be verified), THROVEX uses
a clearly labeled approximation. Every response states which kind of count was used in the
``X-Throvex-Token-Count`` header, so approximate admission decisions are never silent.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from throvex.sdk.types import ChatMessage


class TokenCounter(Protocol):
    def count(self, messages: Sequence[ChatMessage]) -> tuple[int, str]:
        """Return (prompt token count, kind) where kind is 'exact' or 'approximate'."""
        ...


class ApproxTokenCounter:
    """About 4 characters per token plus a small per-message overhead. Approximate only."""

    def __init__(self, chars_per_token: float = 4.0, per_message_overhead: int = 4) -> None:
        if chars_per_token <= 0 or per_message_overhead < 0:
            raise ValueError("invalid approximation parameters")
        self._cpt = chars_per_token
        self._overhead = per_message_overhead

    def count(self, messages: Sequence[ChatMessage]) -> tuple[int, str]:
        total = sum(self._overhead + (len(m.content) + len(m.role)) / self._cpt for m in messages)
        return max(1, round(total)), "approximate"
