"""Request schemas for the OpenAI-compatible subset (ADR 0012).

Supported: model, messages (system/user/assistant with string content), max_tokens or
max_completion_tokens, stream, n=1, and the optional ``throvex`` extension object.
Everything else is reported as unsupported rather than silently ignored, because accepting a
sampling parameter we do not apply would change results without telling the caller.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatMessageIn(BaseModel):
    """One incoming chat message (string content only).

    Attributes:
        role: ``system``, ``user`` or ``assistant``.
        content: Message text.
    """

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant"]
    content: str


class ThrovexExtension(BaseModel):
    """The optional ``throvex`` object in a request body. Wins over the matching headers.

    Attributes:
        priority: Scheduling priority; lower is served first by the ``priority`` policy.
        deadline_ms: Total time budget from receipt in milliseconds.
        client_id: Client identity, 1 to 128 characters.
    """

    model_config = ConfigDict(extra="forbid")

    priority: int | None = None
    deadline_ms: float | None = Field(default=None, gt=0)
    client_id: str | None = Field(default=None, min_length=1, max_length=128)


class ChatCompletionIn(BaseModel):
    """Body of ``POST /v1/chat/completions`` (the supported OpenAI subset).

    Unknown fields are kept so the handler can report them as unsupported instead of silently
    ignoring them.

    Attributes:
        model: Any string; the response reports the configured model name.
        messages: At least one message.
        max_tokens: Output cap. ``max_completion_tokens`` is accepted as a synonym.
        max_completion_tokens: Synonym for ``max_tokens``. Must agree if both are sent.
        stream: Stream the answer as server-sent events.
        throvex: THROVEX extension object.
    """

    model_config = ConfigDict(extra="allow")  # unsupported fields are detected in the handler

    model: str
    messages: list[ChatMessageIn] = Field(min_length=1)
    max_tokens: int | None = Field(default=None, ge=1)
    max_completion_tokens: int | None = Field(default=None, ge=1)
    stream: bool = False
    throvex: ThrovexExtension | None = None

    def unsupported_fields(self) -> list[str]:
        """Return the sorted names of fields THROVEX does not support (``n=1`` is allowed)."""
        extra = self.model_extra or {}
        return sorted(k for k, v in extra.items() if not (k == "n" and v == 1))
