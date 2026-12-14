# Runbook: first real measurements (needs your machine)

Everything before this point was verified against a fake backend and a stub. These steps are what
turns THROVEX V1 into something measured. Do them in order; stop and report at any failure.
Record every deviation. Never edit a result after the fact.

## 0. Prepare the machine (benchmark hygiene, ADR 0009)

- Plug in power; set the CPU governor to `performance` (`sudo cpupower frequency-set -g performance`
  or your distribution's equivalent); close other heavy programs; note the room is not hot.
- `throvex hardware` prints what THROVEX sees and warns about governor and battery.
- Build llama.cpp from ONE commit and write the commit hash down. Use the same binary for every step.

## 1. Verify llama.cpp behavior (package 10 sign-off)

```
python scripts/verify_llamacpp.py --binary /path/to/llama-server --model /path/to/model.gguf \
    --slots 2 --ctx 4096 --threads 4 --out llamacpp-verification.json
```

Send me `llamacpp-verification.json`. Any FAIL or INCONCLUSIVE changes the adapter or the docs; I
will not mark package 10 complete until each of C1 to C9 is PASS or has an agreed workaround.
Copy the C10 suggestion into `[tokens]` in your config.

## 2. Validate and calibrate

```
cp config/example.llamacpp.toml my.toml        # edit paths, threads, slots
throvex validate-config my.toml
throvex calibrate my.toml --out calibration.json
```

Add the printed `[estimator]` section to `my.toml` only if rates were reported. If the output says
"no reliable rates", do not invent them; send me `calibration.json`.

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
