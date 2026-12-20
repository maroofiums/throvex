# Write your first scheduling policy

You will write a small scheduling policy, run it next to FCFS on the same five requests, and see
the order change. You need the install from [Get started](getting-started.md) and nothing else.

## What a scheduling policy is

When the backend has no free slot, new requests wait in THROVEX's queue. A **scheduling policy**
is the object that stores those waiting requests and decides which one goes next. It has four
methods: `push`, `pop`, `remove` and `__len__`. It never touches the backend.

## 1. The policy

We will write the least fair policy we can think of: last in, first out (LIFO).

```python
--8<-- "examples/02_custom_scheduling_policy.py:16:40"
```

Notice what the policy does *not* do. It does not inherit from anything. THROVEX defines
`SchedulingPolicy` as a `typing.Protocol`, so any object with the right attributes qualifies.
The class attribute `name` is what appears in traces.

## 2. Run it against FCFS

The complete script is `examples/02_custom_scheduling_policy.py`. Run it:

```bash
python examples/02_custom_scheduling_policy.py
```

```text
fcfs: ['r0', 'r1', 'r2', 'r3', 'r4']
lifo: ['r0', 'r4', 'r3', 'r2', 'r1']
```

Five requests arrive at once and the backend has a single slot. `r0` gets the slot immediately,
because the queue was empty. The other four wait, and now the policy matters: FCFS serves them in
arrival order, LIFO serves the newest first.

??? info "How the script runs both policies"
    ```python
    --8<-- "examples/02_custom_scheduling_policy.py:54:62"
    ```
    The same function runs both policies. Only the object passed to `BoundedQueue` differs. That
    is what makes a comparison fair.

## 3. What you learned

- A policy is a small object that orders waiting requests. THROVEX gives it a snapshot, never the
  backend.
- Policies are swappable because the dispatcher only calls the four protocol methods.
- Ordering only matters while requests are waiting, which is why a slot-gated dispatcher keeps
  the queue in THROVEX rather than in the engine ([why](../explanation/slot-gated-dispatch.md)).

## Where next

- Make your policy selectable from the config file: [Write a scheduling policy plugin](../how-to/write-scheduling-policy.md).
- Measure it properly instead of eyeballing it: [Benchmark and compare policies](../how-to/benchmark.md).
