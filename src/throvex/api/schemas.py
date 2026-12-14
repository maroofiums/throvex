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
    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant"]
    content: str


class ThrovexExtension(BaseModel):
    model_config = ConfigDict(extra="forbid")

    priority: int | None = None
    deadline_ms: float | None = Field(default=None, gt=0)
    client_id: str | None = Field(default=None, min_length=1, max_length=128)


class ChatCompletionIn(BaseModel):
    model_config = ConfigDict(extra="allow")  # unsupported fields are detected in the handler

    model: str
    messages: list[ChatMessageIn] = Field(min_length=1)
    max_tokens: int | None = Field(default=None, ge=1)
    max_completion_tokens: int | None = Field(default=None, ge=1)
    stream: bool = False
    throvex: ThrovexExtension | None = None

    def unsupported_fields(self) -> list[str]:
        extra = self.model_extra or {}
        return sorted(k for k, v in extra.items() if not (k == "n" and v == 1))
