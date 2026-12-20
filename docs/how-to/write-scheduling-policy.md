# Write a scheduling policy plugin

**Goal:** add a policy that can be chosen with `[scheduler] name = "..."`, from your own package.

Before this, work through the tutorial [Write your first scheduling policy](../tutorials/first-policy.md).

## 1. Implement the protocol

You need the attribute `name` and the methods `push`, `pop`, `remove` and `__len__`.
If you only need to order requests by a number, subclass `KeyedHeapPolicy` and implement `_key`:

```python
from throvex.scheduler.heap import KeyedHeapPolicy


class ShortestPromptFirst(KeyedHeapPolicy):
    name = "shortest-prompt"

    def _key(self, req):
        return float(req.prompt_tokens)   # smaller is served first
```

`KeyedHeapPolicy` already provides O(log n) push and pop, O(1) removal, a deterministic
tie-break (arrival time, then push order) and duplicate-id detection.

The rules your policy must follow:

- `pop` returns `None` only when the queue is empty. It must not return a request that
  `remove` has dropped.
- `remove(request_id)` returns whether the request was present. It is called on cancellation and
  timeout.
- Treat `req.estimate` as optional. It is `None` when no estimator is configured.
- Never block, never do I/O, never touch the backend. A policy decides order only.
- If the policy cannot work without estimates, set `requires_estimator = True`.

## 2. Register it with an entry point

In your package's `pyproject.toml`:

```toml
[project.entry-points."throvex.scheduler"]
shortest-prompt = "my_package.policies:ShortestPromptFirst"
```

The entry-point name must equal the class's `name` attribute. THROVEX checks this and refuses a
mismatch. A plugin may not reuse a built-in name, and two plugins may not claim the same name.
Install your package (`pip install -e .`) so the entry point is discovered.

## 3. Select it

```toml
[scheduler]
name = "shortest-prompt"
```

Constructor options go in `[scheduler.options]` and are passed as keyword arguments.

## 4. Check it

```bash
python -c "from throvex.registry import SCHEDULERS; print(SCHEDULERS.names())"
throvex validate-config my.toml
```

Your name should be in the list, and `validate-config` should print `OK`.

## Test it

Write the check that matters most: given a sequence of pushes, pops and removes, the order is
what you expect and `len` stays correct. `tests/unit/` contains examples for the built-ins.

## See also

- [Extension model](../explanation/extension-model.md)
- [`SchedulingPolicy` reference](../reference/python/sdk.md)
