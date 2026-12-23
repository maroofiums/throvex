# Serve a code-localization agent (astgraph)

**Goal:** put a small local coding agent behind THROVEX, using
[astgraph](https://github.com/maroofiums/astgraph-gemma) to build the prompt.

The two projects sit on opposite sides of the model call. astgraph decides **what goes into the
prompt**: it builds a repository map from tree-sitter and fits it to a token budget. THROVEX decides
**when the request runs**: admission, queueing, slot-gated dispatch and tracing. They do not depend
on each other. astgraph is an optional extra here and is never imported by `throvex`.

## Why they fit together

astgraph guarantees `map tokens <= budget`. That gives THROVEX two things it otherwise has to guess:

- **A prompt ceiling.** With a budget `B`, a request's prompt is at most `B` plus the system prompt
  and the issue, so an admission policy can reject oversized requests with a fixed bound.
- **A narrow cost distribution.** Every request carries a similar-size prompt and a short answer
  (about 60 generated tokens in the astgraph paper), so the cost estimate has little spread. This is
  the shape benchmark workload `W6` models.

## 1. Build the prompt, then submit

```python
--8<-- "examples/06_astgraph_agent.py:54:74"
```

Run it with `python examples/06_astgraph_agent.py`:

```text
map within budget: True
locate-1 completed
```

Install astgraph first (`pip install -e path/to/astgraph-gemma`) to use a real map of this
repository. Without it the example uses a stand-in map and still runs.

## 2. Size the engine for the prompt

The llama.cpp server divides its context among slots (see check C2 in
[Use llama.cpp and verify it](use-llamacpp.md)): each slot gets `-c / -np` tokens. A request needs
room for its prompt **and** its answer.

| Setting | Per-slot context | Fits a 2k-map request (about 2.6k + 80)? |
|---|---|---|
| `-np 2 -c 4096` | 2048 | No. Every request fails. |
| `-np 2 -c 8192` | 4096 | Yes. |
| `-np 2 -c 8192`, two-stage prompt (about 3.8k + 200) | 4096 | Barely. Use `-c 10240` or a smaller map. |

The first row is the configuration used for the real-engine checks in the paper, so those numbers
say nothing about this workload.

## 3. Benchmark it

```bash
throvex-bench make-trace W6 trace-w6.jsonl --rate 0.1 --n 200 --seed 0
```

`W6` has one class, `locate`: prompts uniform in 2400 to 2800 tokens and answers uniform in 40 to 80.
The centres come from the astgraph paper (Gemma 4 E4B, one T4). The spread is an assumption, so
treat `W6` as a shape, not a measurement of any real agent.

!!! warning "Not measured"
    No THROVEX scheduling result exists for `W6` yet. See [Status](../status.md).

## Two-stage prompts

astgraph's two-stage prompt (map first, then a second map restricted to the model's candidate files)
is two dependent requests. THROVEX V1 schedules each independently and does not know the second
depends on the first; the client sends the second after the first completes. Session-aware
scheduling is not planned for V1.
