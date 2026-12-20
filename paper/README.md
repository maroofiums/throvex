# Paper

`THROVEX-paper.pdf` is the compiled paper; `THROVEX-paper.tex` is its source (pdfLaTeX, natbib,
TikZ and pgfplots; no external bibliography file).

```bash
cd paper && latexmk -pdf THROVEX-paper.tex
```

The paper reports what was **measured** (real-engine checks, one calibration, orchestration
overhead) separately from what is **pre-registered but not yet measured** (hypotheses H1 to H6).
The numbers it cites from `bench/results/llamacpp-real-2026-12-18/` are checksummed there.
