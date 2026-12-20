# 03 - Research Hypotheses and Experimental Questions

Status: Stage 0 draft. No experiment has been run. No result is claimed.

## 1. Protocol (applies to every hypothesis)

1. **Two phases.** An *exploratory* phase (pilot runs, characterization questions EQ1-EQ4) may
   change thresholds. A *confirmatory* phase tests a hypothesis with thresholds frozen beforehand.
2. **Freeze.** Before a confirmatory run, the hypothesis file, workload definitions, policy
   configurations, metric definitions, and decision thresholds are committed and git-tagged
   (`prereg/Hn-vK`). Deviations are logged in the report, not silently applied.
3. **Paired design.** Policies are compared on identical arrival traces (same request sequence and
   arrival times), same model, flags and commit.
4. **Repeats and statistics.** At least 5 independent repeats per cell; median with bootstrap
   confidence intervals; at least 1000 requests per cell when p99 is reported. Effect-size
   thresholds are placeholders (marked **[T]**) to be fixed after the exploratory phase.
5. **Open-loop load** (Poisson arrivals, plus on-off bursts) for latency claims. Closed-loop
   load only to measure capacity.
6. **Controlled decode length.** Output length is fixed by request configuration so it is not a
   hidden variable (mechanism to be verified at the pinned llama.cpp commit).
7. **Negative results are published** in `bench/reports/` with the same detail as positive ones.
8. **Raw traces first.** Every reported number must be regenerable from stored per-request traces.

## 2. Exploratory characterization questions

| ID | Question | Output |
|---|---|---|
| EQ1 | How do capacity (max sustainable rate within SLO), TTFT and TPOT vary with slot count, thread count, batch size and context per slot on the target CPU? | Capacity surface; candidate for H4 |
| EQ2 | What does THROVEX add to latency versus calling llama-server directly? | Overhead per request and per token, with CI |
| EQ3 | How well does a calibrated heuristic predict request cost (rank correlation, error) at admission? | Baseline estimator quality; informs H1 |
| EQ4 | What are the measured prefill and decode rates on this CPU as a function of prompt length and concurrency? | Calibration inputs; informs H5 |

## 3. Hypotheses

### H1 - Cost-aware ordering helps short requests under heavy-tailed load (CPU, external, non-preemptive)

- **Background.** Estimate-based ordering reduced latency in GPU, engine-integrated systems
  (Fu et al.; FastServe). Transfer to an external non-preemptive scheduler on shared CPU slots is untested.
- **Hypothesis.** At offered load between 0.7 and 0.95 of measured capacity on a heavy-tailed
  mixed workload, estimate-based shortest-job-first with ageing reduces p95 queue wait of
  short requests versus FCFS by at least **[T]**, without raising p99 end-to-end latency of long
  requests by more than **[T]**.
- **Independent variables.** Policy (FCFS, estimate-SJF, estimate-SJF+ageing), load level, slot count.
- **Metrics.** p95 queue wait and p95 TTFT per size class; p99 E2E for long requests; goodput under a fixed SLO.
- **Controls.** Same traces, model, flags; admission limits identical.
- **Competing explanations.** (a) Gain comes from effectively lower load due to rejected or
  timed-out requests; report goodput and failure rate alongside. (b) Gain depends on slot
  count rather than the policy. (c) Gain is an artifact of an oracle-like estimator;
  H2 covers realistic error.
- **Disproved if.** Bootstrap CI of the p95 queue-wait difference includes zero or is smaller
  than **[T]**, or the long-request tail penalty exceeds its bound.
- **Depends on.** EQ1, EQ3.

### H2 - Estimator error tolerance

- **Hypothesis.** The H1 benefit persists when estimates are replaced by estimates with
  controlled synthetic error, down to a rank-quality level (Kendall tau between estimated and
  measured cost) of at least **[T]**; below it the policy is no better than FCFS.
- **Design.** Inject noise into oracle costs at graded levels; measure benefit as a function of tau.
  Compare the real heuristic estimator's measured tau (EQ3) against the break-even tau.
- **Disproved if.** Benefit vanishes at a tau the real estimator already exceeds (then error is
  not the limiting factor) or never appears even with oracle costs (then ordering is not the lever).
- **Depends on.** H1 pilot.

### H3 - Cost-aware ordering mitigates the "short behind long" weakness of worst-case admission

- **Background.** The external worst-case KV admission approach on CPU llama.cpp (arXiv:2612.02487)
  reports that admission can delay short requests behind long ones.
- **Hypothesis.** Under a memory-constrained configuration where worst-case admission queues
  requests, adding cost-aware ordering reduces short-request p95 queue wait versus
  worst-case admission with FCFS ordering, with no increase in admission-induced failures.
- **Disproved if.** No reduction beyond **[T]**, or failures increase.
- **Depends on.** R2 read of the paper; H1 implemented.

### H4 - Interior optimum for concurrency on CPU

- **Hypothesis.** For a fixed model and CPU, goodput as a function of slot count has an interior
  maximum, and goodput at that maximum exceeds goodput at one slot and at the maximum
  configurable slots by at least **[T]**.
- **Design.** Sweep slot count x thread split under open-loop load across rate levels (EQ1 grid).
- **Competing explanations.** Thread oversubscription; thermal throttling; memory-bandwidth
  saturation; context-per-slot shrinking.
- **Disproved if.** Goodput is flat or monotone in slot count within CI across all tested rates.
- **Depends on.** EQ1.

### H5 - Hardware-calibrated fairness weights

- **Hypothesis.** In multi-client serving with VTC, using measured per-token cost weights
  (from EQ4) reduces the observed service difference between backlogged clients versus default
  fixed weights by at least **[T]**.
- **Metric.** Maximum observed service difference between backlogged clients (in calibrated
  cost units); Jain's index as secondary.
- **Disproved if.** No difference beyond CI, in which case default weights suffice on the tested CPU.
- **Depends on.** EQ4, V2 fair policy.

### H6 (exploratory) - External preemption via slot save/restore

- **Question first.** What are save and restore latency and disk or memory cost versus KV size on CPU?
- **Hypothesis.** If measured save+restore overhead is below **[T]** of a typical long-request
  residual time, preempting a running long request for a short one reduces short-request p95
  TTFT without raising long-request completion time by more than **[T]**.
- **Disproved if.** Overhead exceeds the benefit at all tested KV sizes, or the mechanism is
  unreliable at the pinned commit (then record as infeasible).
- **Depends on.** Slot save/restore support verified at the pinned commit.

### H7 (deferred, GPU-gated) - Per-request CPU/GPU placement

- **Hypothesis.** Routing by estimated cost between a CPU and a GPU instance on one host yields higher goodput than the best single backend and than round-robin.
- **Disproved if.** Goodput does not exceed the best single backend.
- **Status.** Not startable until CUDA hardware is available. No work planned.

## 4. Experiment ordering

EQ2 (overhead) and EQ1 (capacity surface) first, because every later hypothesis depends on
knowing capacity and overhead. EQ3 and EQ4 next. Then H4, H1, H2, H3. H5 and H6 after V2 features
exist. H7 when hardware exists.

## 5. Amendments before any experiment (2026-12-14, after reading)

These amend the pre-registration before any run exists, so they are not post-hoc.

- **H1 variants.** Compare four orderings on identical traces: (a) FCFS; (b) prompt-length-only
  (known exactly); (c) `max_tokens`-only; (d) the heuristic estimator (prompt and output together).
  Then add ageing where starvation appears. Reason: on CPU the known prompt cost may carry most of
  the benefit (Fu et al. report prefill as 5% to 8% of time on GPU, a ratio that does not hold on CPU).
  Report per-class p95 queue wait, and `max_wait_s` (max of TTFT and the largest inter-token gap).
- **H2 error shapes.** Inject at least two error shapes at each tau level: uniform rank shuffle
  and "shuffle only the shortest 70%" versus "only the longest 70%". Fu et al. found equal tau with
  1.8x different latency, so tau alone is not an adequate explanatory variable; report latency against
  both tau and error shape.
- **H3 premise.** The only evidence is a pilot (FIFO admission moved median TTFT from 1.3 s to 6.8 s
  with 10k-token documents). Run the FIFO baseline first and confirm the effect exists on our setup
  before testing a fix; if it does not appear, H3 is dropped, not rescued.
- **H4 metric and prior.** Sweep slots below and above saturation and report BOTH TTFT and
  per-token latency plus goodput with both SLO terms. Prior from 2612.02487 (not our result): extra
  concurrency lifts throughput only while spare CPU capacity exists, and raises per-token time.
- **Protocol additions.** Compare policies within one session (same warm state, thermals); never
  assert output-text equality across policies (batch composition changes greedy output); reserve one
  core for THROVEX and the load generator; optionally commit numeric outcome predictions per
  experiment grid before running it.

## 6. Amendments before any experiment (2026-12-15, after the second reading round)

Still before any run exists.

- **H1 predictions (falsifiable, from FastServe Figure 14).** Prompt-length-only ordering should do
  best on W2 (prefill-heavy) and no better than output-aware orderings on W3 (decode-heavy); the
  combined estimator should be competitive on both. If prompt-only wins W3 or loses W2, the
  prediction fails and is reported as such.
- **H4 factors.** Add `-b` / `-ub` (batch size) and a concurrency cap below the slot count to the EQ1
  grid. Capacity is defined as the highest offered rate where P99 inter-token latency meets the SLO
  and the median queue wait stays below 2 s [T] (Sarathi-Serve).
- **H5 restated.** H5a: reproduce basic VTC versus FCFS on CPU (replication; service difference as
  defined in the VTC paper, compared with its bound `2*max(w_p*L_input, w_q*M)`). H5b: calibrated
  weights from `calibrate` versus default weights, compared directly. H5c: VTC charged with the
  THROVEX estimate at dispatch and corrected at completion. Also run VTC's isolation test (a
  well-behaved client's first-token latency while another client's rate increases). Needs the SDK
  hooks listed in the spec before it can be implemented.
- **H6 baseline.** The comparison point is "cancel and recompute". Measure save and restore time
  against remaining work; per FastServe, the ratio decides. Fairness motivation: VTC Theorem 4.8.
- **EQ5 (new).** Generation stalls: the largest inter-token gap of running slots when a long prompt
  arrives, as a function of prompt length and `-b` / `-ub`, on CPU llama.cpp.
- **EQ6 (new).** Measured saturation rate versus the rate implied by calibrated per-token costs.
  Reported as a ratio; no threshold.
- **SLO defaults.** Strict and relaxed TPOT SLOs are 5x and 25x the per-token time measured at
  concurrency 1 by `calibrate` (Sarathi-Serve), instead of arbitrary constants.
- **Metrics.** Also report normalized latency (e2e / output tokens) for comparison with the literature.

## 7. Amendments before any experiment (2026-12-19, after the first real llama.cpp checks)

Still before any inference-level experiment. These add **prerequisites**; no hypothesis, disproof
criterion or threshold changes. (Artifacts: `bench/results/llamacpp-real-2026-12-18/`.)

- **H6 is blocked** until C3 (slot pinning) is resolved and C7 (slot save/restore) is repeated at
  realistic KV sizes. C3 FAILED on build b13368 with busy slots [0, 1]; the artifact cannot say
  whether `id_slot` is ignored or the probe overlapped an earlier request. The probe was rewritten
  (idle baseline, two samples, INCONCLUSIVE when not idle, `--c3-only`).
- **H4 and EQ1 need at least four slots** and enough cores: with two slots there is almost no room
  for a concurrency cap below the slot count.
- **H1 to H3 need a machine with plausible per-token costs.** The first calibration (prefill 2.3,
  decode 3.1 tokens/s for a 0.5B Q4 model) is treated as a disturbed environment and is not used. By
  arithmetic, a 400-request replay at 64 output tokens would take about 1.8 hours of decode alone.
- **Calibration gate tightened.** A prefill rate is reported only with at least 3 repeats per prompt
  length, a monotone median TTFT and a non-implausibly-negative intercept, in addition to
  slope > 0 and R^2 >= 0.8. `calibrate` also warns when prefill costs more per token than decode.
- **Measurement hygiene.** Verification and calibration artifacts now record the CPU model, OS,
  governor, power state and background CPU load, so a slow result can be interpreted afterwards.
