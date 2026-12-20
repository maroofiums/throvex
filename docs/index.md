# THROVEX

THROVEX is an **orchestration layer in front of one CPU `llama-server`** (llama.cpp). It is not
an inference engine and not a model. It owns the waiting line, decides who runs next, keeps the
engine from being overloaded, and writes a trace of every request so that scheduling ideas can be
tested and compared on identical traffic.

!!! warning "Status: read this before you quote a number"
    V1 is implemented and tested against a fake backend and a stub. The first real llama.cpp
    checks passed 8 of 11 (slot pinning, check C3, is unresolved) and the one real calibration was
    unrepresentative. **No scheduling-performance result exists yet.** Timings from the fake
    backend measure the framework, never inference. See [Status](status.md).

## What you can do with it

| You want to… | Go to |
|---|---|
| See it run in five minutes, no model needed | [Get started](tutorials/getting-started.md) |
| Write your own scheduling policy and compare it with FCFS | [Your first scheduling policy](tutorials/first-policy.md) |
| Point it at a real llama.cpp build | [Use llama.cpp and verify it](how-to/use-llamacpp.md) |
| Look up a class, config key, CLI flag or HTTP field | [Reference](reference/cli.md) |
| Understand why dispatch waits for a free slot | [Slot-gated dispatch](explanation/slot-gated-dispatch.md) |

## How this documentation is organised

The pages follow the [Diátaxis](https://diataxis.fr/) split, because a reader who wants to
*learn* needs something different from a reader who wants to *get a job done* or *look a fact up*.

| Section | Reader's need | Written as |
|---|---|---|
| **Tutorials** | "I am new, teach me." | A guided lesson with a result at the end. |
| **How-to guides** | "I know what I want to achieve." | Steps for one goal, no theory. |
| **Reference** | "What exactly does this do?" | Dry, complete, generated from the code where possible. |
| **Explanation** | "Why is it built this way?" | Discussion, trade-offs, diagrams of ideas. |
| **Project** | "What is the state of the research?" | Status, specs, ADRs, hypotheses. |

The Python API reference is generated from the docstrings in `src/`, so it cannot drift from the
code. Every runnable example in the tutorials and guides lives in `examples/` and is executed by
the test suite.

## The idea in one picture

```text
client ──HTTP──▶ gateway ──▶ admission ──▶ bounded queue ──▶ scheduling policy
                                                                  │ (only when a slot is free)
                                              trace + metrics ◀── dispatcher ──▶ backend adapter ──▶ llama-server
```

Requests are scheduled **as whole requests, not token by token**, and **non-preemptively**: once
a request holds a slot it runs to the end, is cancelled, or times out. Read
[Architecture](explanation/architecture.md) for the details.

## Install

THROVEX needs Python 3.11 or newer.

```bash
uv sync --group dev        # or: pip install -e ".[bench]"
throvex --help
```

## Project documents

The research and decision records that came before the code are part of the project and are kept
in the **Project** section: [literature review](research/01-literature-review.md),
[gap analysis](research/02-gap-analysis.md), [hypotheses](research/03-hypotheses.md),
[technical specification](spec/v1-technical-specification.md) and the
[decision records](decisions/README.md).
