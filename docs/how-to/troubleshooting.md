# Troubleshoot

Find the symptom, then the cause. For each, the check says how to confirm it.

## `throvex serve` or `validate-config` fails with a ConfigError

The message names the key, as `server.prot: Extra inputs are not permitted`. Unknown keys are
errors on purpose. Fix the spelling, or move component options under `options`.
See [Configuration keys](../reference/configuration.md).

## "needs cost estimates: add an [estimator] section"

`sjf-estimate` and `backlog-budget` need a `[estimator]` section. Calibrate first
([guide](calibrate-estimator.md)) and add it.

## Plugin name not found, or a name mismatch error

Check `python -c "from throvex.registry import SCHEDULERS; print(SCHEDULERS.names())"`. Your
package must be installed in the same environment as THROVEX, and the entry-point name must equal
the class's `name` attribute. A plugin cannot reuse a built-in name.

## FileExistsError on start

A run directory is never reused. Remove `run.run_id` from the config, or choose a new one.

## Clients get HTTP 429

The queue is full (`queue_full`) or admission refused the request. The body gives the reason.
This is the intended behaviour under overload. If it is unexpected, check `queue.max_size`,
`throvex_queue_depth` in `/metrics`, and that the backend's slot count is what you expect.

## Requests wait much longer than the queue depth suggests

The engine may be queuing requests internally, which hides waiting from THROVEX. In the one real
check, surplus requests reached the engine and waited there (first chunks at about 4, 6, 29 and
39 seconds). Confirm that `capacity().slots` equals the engine's real parallelism. Run
`scripts/verify_llamacpp.py` (check C9).

## The calibration returned no rate

`prefill.reason` in `calibration.json` says why. Usually: too few repeats, a busy machine, or a
non-monotone time-to-first-token. Re-run on an idle, plugged-in machine with `--repeats 3` or more.

## A report says SYNTHETIC

The backend was `fake` or a stub. The numbers measure THROVEX itself. This is correct behaviour,
not an error.

## A report says the load generator fell behind

The client could not send on schedule, so the run is not a valid open-loop run. Lower `--rate`,
use a faster machine for the client, or reduce `--speed`.

## Server cancels a streaming request with reason `slow_client`

The consumer fell more than `limits.stream_buffer` tokens behind. Raise the limit or speed up
the consumer.

## Still stuck

Collect `manifest.json` and `trace.jsonl` from the run directory and the output of
`throvex hardware`. They contain everything needed to reproduce the setup and contain no prompt
text.
