# Use THROVEX from Python

**Goal:** run requests through the dispatcher without HTTP, for tests, experiments or embedding.

## Submit requests directly

The `Dispatcher` is the whole scheduling core. Give it a queue (which holds a policy) and a
backend:

```python
--8<-- "examples/01_submit_in_process.py:15:31"
```

Run the full script with `python examples/01_submit_in_process.py`. Things to know:

- Use the dispatcher from one running asyncio event loop.
- `submit` never blocks. It returns a `Ticket`; a rejected request comes back already terminal.
- Consume a ticket with `async for event in ticket.stream()` and wait for the outcome with
  `await ticket.wait()`.
- `dispatcher.gate.peak` is the highest number of slots ever in use. It must never exceed the
  backend's slot count.

## Call the HTTP app without a network port

`build_runtime` wires a configuration into a dispatcher and a FastAPI app. Wrap the app in
`httpx.ASGITransport` to call it in-process:

```python
--8<-- "examples/05_http_in_process.py:15:43"
```

`runtime.start()` creates the run directory and starts the backend. Under uvicorn the app's
startup hook does this for you, so call it yourself only when you bypass uvicorn.

## Control time in tests

`Dispatcher` takes a `clock`, and `FakeBackend` takes a `sleep` function. Pass fakes to run a
scenario without real waiting. The repository's own tests in `tests/unit/` do this.

## See also

- [Dispatcher and queue](../reference/python/dispatch.md) (API reference)
- [Write a scheduling policy plugin](write-scheduling-policy.md)
