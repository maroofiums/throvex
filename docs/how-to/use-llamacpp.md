# Use llama.cpp and verify it

**Goal:** run THROVEX in front of a real `llama-server`, and confirm that the behaviours the
adapter assumes actually hold on *your* build.

!!! warning "Verify before you trust"
    Several adapter assumptions were unverified against real llama.cpp when this guide was
    written. In the one real check so far, 8 of 11 checks passed and slot pinning (C3) failed with
    an undetermined cause. Run the verification on your own machine and build.

## 1. Prepare the machine

Plug in the power, set the CPU governor to `performance`, close heavy programs, and build
llama.cpp from one commit. Write the commit down; use the same binary for everything.
`throvex hardware` shows what THROVEX sees and warns about battery and governor.

## 2. Verify the build

```bash
python scripts/verify_llamacpp.py --binary /path/to/llama-server --model /path/to/model.gguf \
    --slots 2 --ctx 4096 --threads 4 --out llamacpp-verification.json
```

To check an already running server instead, start it with `-np 2 -c 4096 --metrics` and pass
`--base-url http://127.0.0.1:8080`.

Each check reports `PASS`, `FAIL`, `INCONCLUSIVE` or `INFO` with the evidence seen. Treat any
`FAIL` or `INCONCLUSIVE` as a reason to change the adapter or the documentation, not as noise.
The script is not a benchmark: do not quote its timings.

To re-run only the slot-pinning probe (C3) on an idle server:

```bash
python scripts/verify_llamacpp.py --binary ... --model ... --c3-only --out c3.json
```

## 3. Write the configuration

Start from `config/example.llamacpp.toml` and set `binary`, `model_path`, `slots`, `ctx_total`
and `threads`. Leave one physical core free for THROVEX and the load generator. Fill
`[tokens].chars_per_token` from the check C10 result for your model.

```bash
throvex validate-config my-llamacpp.toml
throvex serve my-llamacpp.toml
```

THROVEX starts the server, waits for `/health`, reads `/props` for the real slot count and
supervises the process. If it crashes, THROVEX restarts it with backoff and gives up after
`max_restarts` consecutive failures; `/readyz` then reports unhealthy.

## 4. Attach to a server you run yourself instead

Set `base_url` in place of `binary` and `model_path`. THROVEX then does not start, supervise or
restart anything. You are responsible for the server's flags, including `-np` and `-c`.

## Things the adapter refuses

`--kv-unified` (or `-kvu`) in `extra_args` is rejected, because a unified KV cache removes the
fixed per-slot context that the feasibility check assumes.

## Next

[Calibrate the estimator](calibrate-estimator.md) once the verification is clean.
