# Configuration, Run Directory and CLI

Status: implemented (tested with the fake backend). Source: `config.py`, `runtime.py`,
`manifest.py`, `hardware/profile.py`, `cli.py`. Example: `config/example.fake.toml`.

## Commands

```
throvex validate-config CONFIG.toml   # build every component without starting anything
throvex serve CONFIG.toml [--host H] [--port P]
throvex hardware                      # print discovered hardware facts and warnings
```

`python -m throvex ...` is equivalent. `validate-config` exits 2 with a message naming the
offending key or component; there is no silent fallback to a default.

## Rules

- Unknown keys are errors at every level (a typo cannot silently change behavior).
- The `[backend]` section is required. There is no implicit backend.
- Components are chosen by name from the registry (`docs` ADR 0006). Each section has `name` and
  optional `options`, which are passed to the constructor; the constructor validates them.
- A component that needs cost estimates (`sjf-estimate`, `backlog-budget`) is rejected at startup
  unless an `[estimator]` section exists, because it would otherwise degrade silently.
- The server listens on 127.0.0.1 by default. V1 has no authentication; do not expose it.

## Sections

| Section | Keys |
|---|---|
| `[server]` | `host`, `port`, `model_name`, `default_max_tokens`, `retry_after_s`, `disconnect_poll_s`, `ignore_unsupported_params` |
| `[backend]` | `name` (required), `options` |
| `[queue]` | `max_size` |
| `[scheduler]` | `name` (default `fcfs`), `options` |
| `[estimator]` | `name`, `options` (optional section) |
| `[[admission.policies]]` | `name`, `options`; several policies are combined in order |
| `[timeouts]` | `queue_s`, `execution_s` |
| `[limits]` | `stream_buffer` (0 means unbounded; set it in production) |
| `[telemetry]` | `trace`, `include_token_times` |
| `[run]` | `output_dir`, `run_id` |

## Run directory

At startup THROVEX creates `<output_dir>/<run_id>/` and refuses to reuse an existing one. If no
`run_id` is configured it is `YYYYMMDDTHHMMSSZ-xxxx` (UTC plus 4 random hex characters). It
contains:

- `manifest.json` (schema `throvex.manifest/0`), written after the backend starts and before
  traffic is accepted: run id and time, THROVEX version, git commit and dirty flag when run from
  a checkout, Python version, the full effective configuration and its SHA-256, discovered
  hardware, the backend's name, capacity and `describe()` facts, and benchmark-reliability
  warnings.
- `trace.jsonl` (schema `throvex.trace/0`, see `trace-schema.md`) unless `telemetry.trace = false`.

The manifest never contains prompt text.

## Hardware discovery

CPU model, architecture, physical and logical cores, selected instruction-set flags, maximum
frequency, scaling governor, RAM total and available, battery state, OS and kernel. These are
facts, not performance predictions. `benchmark_warnings` flags a non-`performance` governor,
running on battery, or an unreadable governor, because each makes benchmark numbers unreliable
(ADR 0009). GPU discovery is not implemented (V2); the profile is device-agnostic so it can be added.

## Not implemented yet

Environment-variable overrides, config reload without restart, secrets handling, and backend
options for llama.cpp (the adapter does not exist yet).
