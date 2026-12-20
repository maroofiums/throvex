# Runbook: first real measurements (needs your machine)

Everything before this point was verified against a fake backend and a stub. These steps are what
turns THROVEX V1 into something measured. Do them in order; stop and report at any failure.
Record every deviation. Never edit a result after the fact.

## 0. Prepare the machine (benchmark hygiene, ADR 0009)

- Plug in power; set the CPU governor to `performance` (`sudo cpupower frequency-set -g performance`
  or your distribution's equivalent); close other heavy programs; note the room is not hot.
- `throvex hardware` prints what THROVEX sees and warns about governor and battery.
- Build llama.cpp from ONE commit and write the commit hash down. Use the same binary for every step.

### Additions from the reading (2026-12-14)

- Leave one physical core free for THROVEX and the load generator: pass `threads = physical cores - 1`
  in `[backend.options]` (or `taskset`) so they do not steal cycles from llama-server.
- Run every comparison within the same session, back to back, laptop plugged in, governor
  `performance`; note the warnings `throvex hardware` prints.
- Prompts are now unique per request, so TTFT includes real prefill. Do not set a fixed prompt.
- For capacity runs, consider `--cache-ram 0` in `extra_args` so the host prompt cache does not grow
  memory during the run (it is reported to add about 2 GiB in one setup). Do not pass `--kv-unified`.
- Do not compare generated text across runs; only lengths and timings.

### Additions from the second reading round (2026-12-15)

- After `throvex calibrate`, take the SLOs from `suggested_slo` in `calibration.json` (strict = 5x,
  relaxed = 25x of the per-token time at concurrency 1) and pass them to `throvex-bench report`
  (`--slo-tpot-s`). Do not use an arbitrary constant.
- When you have time, add a long-prompt interference run: one decode-heavy request streaming while a
  long prompt arrives on another slot, and record the largest inter-token gap (question EQ5).

## 1. Verify llama.cpp behavior (package 10 sign-off)

```
python scripts/verify_llamacpp.py --binary /path/to/llama-server --model /path/to/model.gguf \
    --slots 2 --ctx 4096 --threads 4 --out llamacpp-verification.json
```

Send me `llamacpp-verification.json`. Any FAIL or INCONCLUSIVE changes the adapter or the docs; I
will not mark package 10 complete until each of C1 to C9 is PASS or has an agreed workaround.
If C3 FAILs, re-run it alone on an idle server with `--c3-only` before concluding anything.
Copy the C10 suggestion into `[tokens]` in your config.

## 2. Validate and calibrate

```
cp config/example.llamacpp.toml my.toml        # edit paths, threads, slots
throvex validate-config my.toml
throvex calibrate my.toml --out calibration.json
```

Add the printed `[estimator]` section to `my.toml` only if rates were reported. If the output says
"no reliable rates", do not invent them; send me `calibration.json`. Use `--repeats 3` or more: with
fewer, no prefill rate is reported. The artifact now records the CPU model, governor, power state and
background CPU load; close other programs first and check `warnings`. Rates of a few tokens/s for a
small model, or a prefill that is slower per token than decode, mean the machine was disturbed: fix
the environment and repeat (the first real run on 2026-12-18 was like this).

## 3. EQ2: what does THROVEX add? (same trace, two targets)

```
throvex-bench make-trace W1 w1.jsonl --rate 0.5 --n 200 --seed 1 --arrival uniform
# A: llama-server directly, same flags as THROVEX launches (see runs/*/manifest.json "command")
throvex-bench run w1.jsonl direct.jsonl --url http://127.0.0.1:8080 \
    --body-extra '{"temperature":0,"ignore_eos":true,"cache_prompt":true}'
# B: through THROVEX with scheduler fcfs and no admission policies
throvex serve my.toml &
throvex-bench run w1.jsonl thx.jsonl --url http://127.0.0.1:8000
throvex-bench compare thx.jsonl direct.jsonl --metric client_ttft --stat 50
throvex-bench report thx.jsonl reports/eq2-thx --run-dir runs/<run_id> --label EQ2-throvex
```

Use a rate well below capacity so queueing does not hide the overhead. Report the numbers whatever
they are; EQ2 has no target.

## 4. EQ1: capacity surface (before any scheduling claim)

Find the arrival rate where TTFT starts to climb (sweep `--rate`), for slot counts 1, 2, 4 and a
few thread splits. Each configuration needs a fresh run directory. Keep the traces and reports.

## 5. What to send back

`llamacpp-verification.json`, `calibration.json`, the EQ2 client logs and the two run directories
(manifest.json and trace.jsonl), and `reports/`. With those I can finish package 14 and write the
V1 acceptance review.
