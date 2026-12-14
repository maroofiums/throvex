# ADR 0004: Backend as managed subprocess over HTTP
Status: Accepted (Stage 0 sign-off, 2026-12-12)
## Context
llama.cpp can be used via `llama-server` (HTTP) or in-process bindings. A native crash inside
an in-process engine takes down the whole process.
## Decision
The llama.cpp adapter launches and supervises `llama-server` as a child process and talks to it
over HTTP/SSE using HTTPX. THROVEX pins and records the llama.cpp commit and build flags in every run manifest.
## Consequences
Crash isolation, backend swapping behind the same interface, no GIL interaction with compute.
Cost: an HTTP hop per request (measured in EQ2), dependency on server API stability (contract tests, pinned commit).
## Alternatives
In-process Python bindings (rejected for V1: crash coupling, GIL handling); embedding via C++ (rejected: violates ADR 0003).
