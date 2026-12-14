# ADR 0011: Implementation status tracking
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
Rules require separating implemented, experimental and proposed features and never claiming unimplemented ones.
## Decision
`docs/status.md` lists every feature with status Proposed, Experimental or Implemented, the phase and the backing evidence (test, benchmark report). A CI check (added in Stage 1) fails if the README or docs mention a feature marked Proposed as available. Every feature also records whether it is THROVEX-owned or delegated to the backend.
## Consequences
Prevents drift; small documentation overhead per PR.
## Alternatives
Informal README (rejected).
