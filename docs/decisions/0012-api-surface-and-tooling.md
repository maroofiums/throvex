# ADR 0012: Public API surface and tooling baseline
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
Clients and benchmark tools need a stable API; contributors need reproducible tooling.
## Decision
API: an OpenAI-compatible chat-completions subset with streaming, plus THROVEX request metadata (priority, deadline, client id) via headers or an extension field. Python 3.11+, uv for environments and a committed lockfile, ruff, mypy, pytest with asyncio and property-based tests, pre-commit. License: Apache-2.0 proposed; the maintainer decides before the first public release.
## Consequences
Existing clients work; metadata stays optional. Compatibility is a subset, documented explicitly.
## Alternatives
Custom API only (rejected: breaks existing tooling); full OpenAI compatibility (rejected: scope).
