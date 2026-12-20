# Real llama.cpp verification and calibration, 2026-12-18 (REAL engine, one small machine)

Two artifacts, each produced once, on the author's Windows machine (CPU model, governor and power
state were NOT recorded: the scripts did not capture them when these ran; they do now).

| File | Produced by | When (UTC) |
|---|---|---|
| `llamacpp-verification.json` | `scripts/verify_llamacpp.py` | 2026-12-18 10:14 |
| `calibration.json` | `throvex calibrate` (external mode, already-running server) | 2026-12-18 18:55 |

Engine: llama.cpp build `b13368-7b923e60a`; model Qwen2.5-0.5B-Instruct Q4_K_M; `-np 2 -c 4096 -t 3`
(2048 tokens of context per slot).

## Verification: 8 PASS, 1 FAIL, 2 INFO

C3 (`id_slot` pins a request to a slot) FAILED: slot 1 was requested, slots 0 and 1 were both busy.
The artifact cannot say whether the build ignores `id_slot` or whether the probe overlapped an earlier
request. The probe has since been rewritten (waits for idle slots, samples twice, INCONCLUSIVE when
the baseline was not idle; `--c3-only` re-runs it alone). Re-run it before relying on slot pinning (H6).
C9 confirmed the engine queues surplus requests itself (first-chunk times 4.0, 5.8, 29.1, 39.3 s with
2 slots), the premise of slot-gated dispatch.

## Calibration: DO NOT USE these rates

Prefill 2.33 tokens/s, decode 3.07 tokens/s (1 stream) and 1.93 per stream (2 streams). These are far
below what a 0.5B 4-bit model should reach, prefill is slower per token than decode (reversed), and the
fit has intercept -12.9 s with R^2 = 0.979, which the old R^2-only gate accepted. The environment was
disturbed (cause unknown). One sample per prompt length. Treat this file as evidence that the pipeline
works end to end, not as a characterization of llama.cpp. The gate now also rejects this data
(`tests/unit/test_calibration_gate.py`). Re-measure on a quiet, plugged-in machine.
