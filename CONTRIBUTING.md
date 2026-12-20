# Contributing

Thanks for looking. THROVEX is a research codebase, so the bar is **correctness and honest
reporting** before features.

## Set up

```bash
uv sync --group dev --group docs
uv run pre-commit install
```

## Before you open a pull request

```bash
uv run ruff check . && uv run ruff format --check src scripts tests examples
uv run mypy
uv run pytest            # includes doctests and the runnable docs examples
uv run mkdocs build --strict
```

## Rules

1. **Never fabricate performance.** A number needs a result directory, a manifest and a checksum.
   Fake-backend timings measure THROVEX, not inference.
2. **Public API needs a docstring** (Google style, enforced by ruff rule set `D`).
3. **Docs live with the code.** Change behaviour, change the page. See
   [Contributing to the docs](docs/development/writing-docs.md).
4. **Decisions with consequences get an ADR** in `docs/decisions/`. Do not edit an accepted one.
5. **Report negative results.** A policy that does not help is a finding.
