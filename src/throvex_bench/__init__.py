"""THROVEX benchmark harness: arrival traces, open-loop load generation, trace-derived reports.

Status: implemented and tested against the fake backend and a stub; no real-inference result
exists yet. It talks to the public HTTP API as an external client (ADR 0009) and reads server
traces only for analysis.
"""

__version__ = "0.0.0"
