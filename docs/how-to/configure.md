# Configure THROVEX

**Goal:** choose a backend, scheduler and limits, and check the result before serving.

## Start from an example

Copy one of the files in `config/`:

- `example.fake.toml`: fake backend, for trying things out.
- `example.llamacpp.toml`: a real llama.cpp backend. Edit the two paths.

## Choose components

Each component is selected by name. Options go in an `options` table, never beside `name`:

```toml
[backend]
name = "fake"
[backend.options]
slots = 2

[scheduler]
name = "priority"

[[admission.policies]]
name = "feasibility"
[admission.policies.options]
clamp = true
```

Several `[[admission.policies]]` entries run in the order written. The first rejection wins.

## Policies that need an estimator

`sjf-estimate` and `backlog-budget` set `requires_estimator`. Without an `[estimator]` section
THROVEX refuses to start instead of silently doing nothing:

```toml
[estimator]
name = "heuristic-v1"
[estimator.options]
prefill_tokens_per_s = 200.0     # from `throvex calibrate`, never guessed
decode_tokens_per_s = 12.0
```

## Check before serving

```bash
throvex validate-config my.toml
```

Every unknown key, wrong type or unknown component name is reported with its dotted path. Fix
them until you see `OK`.

## Override host and port without editing the file

```bash
throvex serve my.toml --host 127.0.0.1 --port 9000
```

## See also

[Configuration keys](../reference/configuration.md) lists every key and default.
