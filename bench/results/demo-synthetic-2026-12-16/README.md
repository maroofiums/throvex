# Instrument sanity check, 2026-12-16 (SYNTHETIC)

Output of `python scripts/demo.py --n 400 --rate 18`. The fake backend sleeps 0.1 ms per prompt token and
1 ms per output token, and the estimator is configured with exactly those rates (an oracle-like
setting). It shows that the harness can detect a known ordering effect. It is NOT evidence for
hypothesis H1. The client logs were written to a temporary directory and are not stored; the
per-policy `report.json` / `report.md` and the arrival trace are.
