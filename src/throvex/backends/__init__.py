"""Inference backends.

Status: FakeBackend implemented; LlamaCppBackend implemented but UNVERIFIED against real
llama.cpp (see scripts/verify_llamacpp.py).
"""

from throvex.backends.fake import FakeBackend, SlotOverflow
from throvex.backends.llamacpp import BackendError, LlamaCppBackend

__all__ = ["BackendError", "FakeBackend", "LlamaCppBackend", "SlotOverflow"]
