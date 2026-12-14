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
