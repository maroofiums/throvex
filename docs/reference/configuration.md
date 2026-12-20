# Configuration keys

Every key, its type and default. Unknown keys at any level are errors. File-format rules, the
precedence of overrides and the run-directory layout are in [Configuration file rules](../spec/config.md).
The classes behind this page are documented in [Configuration and runtime](python/runtime.md).

## Top-level sections

| Section | Required | Purpose |
|---|---|---|
| `[backend]` | **yes** | Which backend and its options. There is no implicit backend. |
| `[server]` | no | HTTP listener and gateway behaviour. |
| `[queue]` | no | Waiting-line size. |
| `[scheduler]` | no | Scheduling policy. Default `fcfs`. |
| `[[admission.policies]]` | no | Zero or more admission policies, run in order. |
| `[estimator]` | no | Cost estimator. Required by components that need one. |
| `[timeouts]` | no | Queue and execution limits. |
| `[limits]` | no | Resource guards. |
| `[telemetry]` | no | Trace settings. |
| `[tokens]` | no | Prompt token approximation. |
| `[run]` | no | Run directory. |

A component section has the form `name = "..."` plus an `[x.options]` table passed to the
component's constructor.

```toml
[scheduler]
name = "priority"
```

## Plain keys

| Key | Type | Default | Meaning |
|---|---|---|---|
| `server.host` | string | `127.0.0.1` | Listen address. Keep loopback: V1 has no authentication. |
| `server.port` | int 1 to 65535 | `8000` | TCP port. |
| `server.model_name` | string | `throvex-model` | Name echoed in responses. |
| `server.default_max_tokens` | int ≥ 1 | `256` | Used when a client sends no `max_tokens`. |
| `server.retry_after_s` | int ≥ 0 | `1` | `Retry-After` on 429 responses. |
| `server.disconnect_poll_s` | float > 0 | `0.1` | Disconnect polling for non-streaming requests. |
| `server.ignore_unsupported_params` | bool | `false` | Drop unsupported OpenAI parameters instead of answering 400. |
| `queue.max_size` | int ≥ 1 | `64` | Maximum waiting requests. A full queue rejects with `queue_full`. |
| `timeouts.queue_s` | float > 0 or unset | unset | Longest queue wait. |
| `timeouts.execution_s` | float > 0 or unset | unset | Longest run time after dispatch. |
| `limits.stream_buffer` | int ≥ 0 | `0` | Tokens a slow client may lag before cancellation. 0 is unbounded; set it in production. |
| `telemetry.trace` | bool | `true` | Write `trace.jsonl`. |
| `telemetry.include_token_times` | bool | `true` | Record each token's time (needed for TPOT and ITL). |
| `tokens.chars_per_token` | float > 0 | `4.0` | Prompt token approximation. |
| `tokens.per_message_overhead` | int ≥ 0 | `4` | Tokens added per chat message. |
| `run.output_dir` | string | `runs` | Parent of run directories. |
| `run.run_id` | string or unset | generated | Fixed id (letters, digits, `._-`, at most 64). |

## Built-in components

### Backends (`[backend]`)

**`fake`**: deterministic test backend.

| Option | Type | Default | Meaning |
|---|---|---|---|
| `slots` | int | `2` | Concurrent generations. |
| `ctx_per_slot` | int | `4096` | Reported context per slot. |
| `prefill_s_per_token` | float | `0.0` | Simulated prefill delay per prompt token. |
| `decode_s_per_token` | float | `0.0` | Simulated delay per output token. |

**`llamacpp`**: supervised `llama-server`, or an external one.

| Option | Type | Default | Meaning |
|---|---|---|---|
| `binary`, `model_path` | string | none | Spawned mode: both required. |
| `base_url` | string | none | External mode. Cannot be combined with the two above. |
| `slots` | int | `1` | `-np`. |
| `ctx_total` | int | `4096` | `-c`, split evenly across slots (unverified assumption). |
| `threads` | int | unset | `-t`. |
| `host`, `port` | string, int | `127.0.0.1`, `0` | Where the spawned server binds. 0 picks a free port. |
| `extra_args` | list of strings | none | Extra flags. `--kv-unified` is refused. |
| `startup_timeout_s` | float | `120.0` | Model load deadline. |
| `restart` | bool | `true` | Restart a crashed spawned server. |
| `max_restarts` | int | `3` | Consecutive failed restarts before giving up. |
| `restart_backoff_s` | float | `0.5` | Base delay, doubled per failure. |
| `restart_wait_s` | float | `30.0` | How long a request waits for a restart. |
| `cache_prompt` | bool | `true` | Sent with every request. |
| `request_overrides` | table | none | Extra JSON fields for every request body. |
| `hash_model` | bool | `false` | Record the model SHA-256 in the manifest. |

### Scheduling policies (`[scheduler]`)

| Name | Options | Behaviour |
|---|---|---|
| `fcfs` | none | Arrival order. |
| `priority` | none | Lowest `priority` integer first, ties by arrival. |
| `sjf-estimate` | none | Smallest estimated service time first. Needs `[estimator]`. |

### Admission policies (`[[admission.policies]]`)

| Name | Options | Rejection reasons |
|---|---|---|
| `feasibility` | `clamp` (bool, default `false`) | `exceeds_slot_context`. With `clamp = true` the request is shrunk instead. |
| `backlog-budget` | `max_backlog_s` (float > 0, required) | `deadline_unreachable`, `backlog_budget`. Needs `[estimator]`. |

### Estimators (`[estimator]`)

| Name | Options |
|---|---|
| `heuristic-v1` | `prefill_tokens_per_s` and `decode_tokens_per_s` (required, from calibration), `min_history` (default 20), `history_len` (default 256). |

Plugins add names to these lists through entry points; see [Extension model](../explanation/extension-model.md).
