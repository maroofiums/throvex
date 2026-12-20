# Write an admission policy

**Goal:** refuse or shrink requests before they enter the queue.

## 1. Implement `decide`

An admission policy has a `name` and one method, `decide(req, state)`, returning an
`AdmissionDecision`:

```python
--8<-- "examples/03_custom_admission_policy.py:16:30"
```

Run the complete example with `python examples/03_custom_admission_policy.py`:

```text
short completed None
long rejected prompt_too_long
```

The three possible answers are `AdmissionDecision.accept()`, `AdmissionDecision.clamp(n)` (accept
but lower `max_tokens`) and `AdmissionDecision.reject(reason)`.

## Rules

- **Rejection reasons come from a small fixed set.** The reason becomes a Prometheus label and a
  field in the trace; free text would create unbounded label values.
- `state` carries queue length, queued cost, in-flight count and slot context. It is read-only.
- Treat `req.estimate` as optional. A policy that is useless without estimates sets
  `requires_estimator = True` so a missing `[estimator]` is an error, not silent.
- Keep `decide` fast and free of I/O. It runs on every submit.

## 2. Register and select

Register through the `throvex.admission` entry-point group, exactly as in
[Write a scheduling policy plugin](write-scheduling-policy.md), then:

```toml
[[admission.policies]]
name = "prompt-limit"
[admission.policies.options]
max_prompt_tokens = 2048
```

## How a rejection looks to a client

An admission rejection becomes an HTTP error with the reason in the body. See the
[HTTP API reference](../spec/api.md) for the status code of each built-in reason.
