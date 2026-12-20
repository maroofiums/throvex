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
    """Counts the prompt tokens of a chat. Implement it to plug in an exact tokenizer."""

    def count(self, messages: Sequence[ChatMessage]) -> tuple[int, str]:
        """Count prompt tokens.

        Args:
            messages: The chat messages.

        Returns:
            ``(count, kind)`` where ``kind`` is ``"exact"`` or ``"approximate"``. The kind is
            reported to clients in the ``X-Throvex-Token-Count`` header.
        """
        ...


class ApproxTokenCounter:
    """About 4 characters per token plus a small per-message overhead. Approximate only.

    Args:
        chars_per_token: Average characters per token.
        per_message_overhead: Tokens added per message for role markers.

    Raises:
        ValueError: If ``chars_per_token`` is not positive or the overhead is negative.

    Example:
        >>> from throvex.sdk import ChatMessage
        >>> ApproxTokenCounter().count([ChatMessage("user", "hello world, how are you?")])
        (11, 'approximate')
    """

    def __init__(self, chars_per_token: float = 4.0, per_message_overhead: int = 4) -> None:
        if chars_per_token <= 0 or per_message_overhead < 0:
            raise ValueError("invalid approximation parameters")
        self._cpt = chars_per_token
        self._overhead = per_message_overhead

    def count(self, messages: Sequence[ChatMessage]) -> tuple[int, str]:
        """Return ``(estimated_tokens, "approximate")``; never less than 1."""
        total = sum(self._overhead + (len(m.content) + len(m.role)) / self._cpt for m in messages)
        return max(1, round(total)), "approximate"
