# Command line

THROVEX installs two commands. Both also run as modules: `python -m throvex` and
`python -m throvex_bench.cli`. Run any command with `--help` for the authoritative text.

## `throvex`

### `throvex validate-config CONFIG`

Check a configuration file and build, without starting, every component it names. Prints one
`OK` line summarising the choices, or exits non-zero with the offending key.

### `throvex serve CONFIG [--host H] [--port P]`

Start the HTTP server. The run directory (`manifest.json`, `trace.jsonl`) is created at startup
and is never reused. `--host` and `--port` override `server.host` and `server.port`.

### `throvex hardware`

Print discovered hardware facts (not performance) and benchmark-reliability warnings such as a
battery or an unreadable CPU governor.

### `throvex calibrate CONFIG [--out FILE] [--repeats N]`

Start the configured backend, measure prefill and decode rates, write them to `FILE` (default
`calibration.json`) and print estimator options. `--repeats` defaults to 3, the minimum for a
prefill rate to be reported. See [Calibrate the estimator](../how-to/calibrate-estimator.md).

## `throvex-bench`

Requires the `bench` extra (`pip install -e ".[bench]"`).

| Command | Purpose |
|---|---|
| `make-trace WORKLOAD OUT` | Generate a seeded arrival trace. `WORKLOAD` is `W1` to `W5`. Options: `--rate`, `--n` (1000), `--seed` (0), `--arrival` (`poisson`, `uniform` or `onoff`), `--on-s`, `--off-s`, `--clients`. |
| `run TRACE OUT` | Replay a trace open-loop against a running server and write a client log. Options: `--url` (default `http://127.0.0.1:8000`), `--speed` (time compression, 1.0 is real time), `--body-extra` (JSON merged into every body). |
| `report CLIENT_LOG OUT_DIR` | Build `report.json` and `report.md` from stored files. Options: `--run-dir` (server run directory), `--slo-ttft-s` (5.0), `--slo-tpot-s` (0.5), `--label`, `--synthetic/--no-synthetic`. |
| `compare CLIENT_A CLIENT_B` | Paired bootstrap comparison of two runs of the same trace. Options: `--metric` (`client_ttft` or `client_e2e`), `--cls`, `--stat` (percentile, default 95). |

See [Benchmark and compare policies](../how-to/benchmark.md) for a complete session.

## Helper scripts

These live in `scripts/` and need only Python and `httpx`.

| Script | Purpose |
|---|---|
| `verify_llamacpp.py` | Check the llama-server behaviours the adapter assumes. See [Use llama.cpp and verify it](../how-to/use-llamacpp.md). |
| `measure_overhead.py` | Measure THROVEX's own per-request overhead against the fake backend. |
| `demo.py` | End-to-end demonstration against the fake backend. |
