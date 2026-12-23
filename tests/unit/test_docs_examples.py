"""Run every example in ``examples/`` so the documentation cannot describe code that is broken."""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

# Substrings that must appear in each example's output. Only deterministic parts are checked.
EXPECTED = {
    "01_submit_in_process.py": ["r0 completed ['t0', 't1', 't2']", "peak slots in use: 1"],
    "02_custom_scheduling_policy.py": [
        "fcfs: ['r0', 'r1', 'r2', 'r3', 'r4']",
        "lifo: ['r0', 'r4', 'r3', 'r2', 'r1']",
    ],
    "03_custom_admission_policy.py": ["short completed None", "long rejected prompt_too_long"],
    "04_read_a_trace.py": ["counts: {'completed': 3}"],
    "05_http_in_process.py": ["200", "t0t1t2", "trace written: True"],
    "06_astgraph_agent.py": ["map within budget: True", "locate-1 completed"],
}


def test_every_example_is_covered() -> None:
    assert {p.name for p in EXAMPLES.glob("0*.py")} == set(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_example_runs(name: str, capsys: pytest.CaptureFixture[str]) -> None:
    runpy.run_path(str(EXAMPLES / name), run_name="__main__")
    out = capsys.readouterr().out
    for fragment in EXPECTED[name]:
        assert fragment in out
