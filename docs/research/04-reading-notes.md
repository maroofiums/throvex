# 04 - Reading Notes (Stage 0 gate, package 2)

Read on 2026-12-14. Depth labels: **R2** = read in full and claims checked against the text;
**R2-README** = the project's own README and changelog read in full, source code and linked
documentation not read. Papers and projects NOT yet read are listed at the end. Nothing here is
a result of ours; these are notes on other people's work, and numbers are theirs.

## 1. Write, Return, Reserve (arXiv:2612.02487, v1, 27 Nov 2026, cs.OS) - R2

Authors: Kethisvarasuthan and Peiris (Informatics Institute of Technology, Colombo).

**What it is.** A ~230-line patch to llama.cpp (commit c060ca97) that commits KV pages on first
write, discards pages when the cache is wiped or a request finishes, plus an external proxy that
admits a request only if its worst-case KV bytes (prompt + 1 + `n_predict`, or the slot context if
unbounded, from the model header) fit a cgroup memory budget. Waiting is FIFO; over-budget gets 507.

**Verified claims.** Stock llama.cpp zero-fills the whole KV buffer at start-up (their kernel
measurement: 86,030 page faults against 86,016 predicted). On identical work with 16k context per
slot, stock peaks at 12.3x the patched server's memory (prompt cache off); no statistically
detectable throughput difference (ratio 0.996, 95% CI 0.915 to 1.077 over three sessions); 179 of
199 outcomes predicted before testing matched.

**Findings that change THROVEX plans.**
1. *KV-memory admission is not a THROVEX contribution and is nearly moot on stock llama.cpp.*
   Stock commits all KV at start-up, so memory is fixed by `slots x context`; the only live check
   is per-slot feasibility (`P + N_max <= ctx_per_slot`), which V1 already has. The paper's memory
   result needs a patched server.
2. *Concurrency trades TTFT for per-token speed, and saturates.* On 15 cores, throughput
   saturates at about 10 concurrent sequences; running 64 slots versus 10 queued changed median
   TTFT from 362 s to 2.6 s but per-token time from 0.11 s to 1.1 s. On 4 cores, extra concurrency
   raised throughput 1.17x to 1.26x below saturation. This supports H4 (interior optimum) and
   says the headline metric must include BOTH TTFT and per-token latency.
3. *The "short behind long" weakness is quantified, once.* In a pilot, FIFO admission raised
   median TTFT from 1.3 s to 6.8 s with 10k-token documents in the mix. It is a pilot with no
   alternative ordering tested, so it supports H3's premise without settling it.
4. *Closing the proxy's connection cancels the request in llama-server* (their proxy relies on
   it at their pinned commit). Supportive of our C4 assumption; still to be verified on our build.
5. *Method.* Predictions were committed before each run; comparisons are within a session
   because sessions differ; users were closed-loop. Adopted below (ADR 0009 addendum).
6. *Harness hazards.* Host prompt cache grows stock memory (2,006 MiB, or 227 MiB with
   `--cache-ram 0`); weight repacking duplicates weights per process (`--no-repack`); observer
   processes slow decode (6.1% with all vCPUs busy, about 0.5% with one vCPU left free); greedy
   output differs between runs under concurrent load because batch composition changes, so
   output text must never be compared across policies.
7. *Unified KV (`-kvu`)* removes fixed per-slot context and, at their pinned commit, was
   0.60x to 0.65x slower; a fix merged on 2 Nov 2026 (PR #29510) postdates their measurements.
   The adapter now refuses `--kv-unified`.

**Limits of the paper.** Patched server, AWS Intel/Graviton instances, Q4_K_M models of 1 to 14B,
synthetic and Azure-trace lengths, closed-loop load, throughput gains below 8% not detectable.

## 2. slim-serve 0.1.0 (PyPI README, released 13 Oct 2026) - R2-README

Single maintainer, MIT, about 1,100 lines of Python. In-process llama-cpp-python (threads, one
engine per replica), no batching, FIFO bounded queue, 503 + Retry-After, one deadline per request,
cancellation within about a token, Prometheus, completions API only, closed-loop benchmark client
(open-loop listed as roadmap). Priority queues and prefix-affinity routing are on its "10x" list.

**Useful facts.** Measured on one Windows laptop (Core Ultra 7 165U): serving overhead about
28 ms per request and 0.7 ms per streamed token; prefill about 115 prompt tokens/s for a 0.5B
model (so a 1.2k-token prompt took about 10.7 s versus 57 ms when the prefix was cached);
4 threads decoded as fast as 8; two replicas cut TTFT but each stream decoded slower and an
aggregate-throughput gain was not established within noise. Its `completion_tokens` counts
streamed chunks, which can undercount tokens for non-Latin text.

**Consequences.** (a) Our benchmark prompts were identical per size, which would have made
llama.cpp's prefix cache hide prefill cost: fixed (unique prompts, regression-tested). (b) On
CPU, prompt length can dominate job size, unlike the GPU traces where prefill is 5% to 8%. (c)
Chunk counts are not token counts: keep checking usage (verification check C6).

**Differentiation.** THROVEX targets `llama-server` slots (batching stays in the engine), has a
policy SDK, open-loop traces and pre-registered comparisons, which slim-serve lists as future work.
The admission, deadline, cancellation and metrics layer overlaps and is not a contribution.

## 3. Narwhal (PyPI 0.13.0 README and changelog; 0.58.0 exists by 11 Dec 2026) - R2-README

Single maintainer, Apache-2.0, very fast release cadence. Disaggregated prefill/decode with role
hot-swap (GPU focus; vLLM, SGLang, TensorRT-LLM; a llama.cpp dev mode moves KV between
`llama-server` processes through slot files). It has measured engine profiles, SLO-based
predictive admission (refusing a queued request when its decode-slot wait would exceed the TTFT
budget), cache-aware placement, journals, HA routers, Prometheus and Grafana. Algorithms are based
on Arrow (arXiv:2505.11916, not read). Its own evaluation reports SLO attainment of 76.2% and
45.6% against two baselines on two workloads, one run each, with a worse p95 TTFT on mixed traffic.

**Consequences.** Profile-based, SLO-aware admission and per-engine profiling are not novel; they
exist in a fast-moving project. THROVEX's distinct ground is CPU-first single-node orchestration
of one llama-server, a pluggable policy surface, and controlled, pre-registered experiments. The
docs site and evaluation post were not read.

## 4. Efficient LLM Scheduling by Learning to Rank (Fu et al., arXiv:2408.15792v1; NeurIPS 2024) - R2

Read the v1 text; the NeurIPS version may differ.

**Verified, with corrections to my earlier summary.** The "2.8x lower latency" is P90 per-token
latency versus the Perception-Only baseline in a 2k-request burst (up to 6.9x on mean latency
versus FCFS at 64 req/s). The "6.5x higher throughput" is time to generate 1k samples in a
synthetic-data setting that PREFERS short responses (so fewer tokens are generated); the paper
says gains are minor when short outputs are not preferred.

**Method and numbers.** A 125M/350M OPT predictor trained with ListMLE ranks requests by output
length; Kendall's tau (tau-b) between predicted and true order correlates with latency. Tau 0.54
(ShareGPT) and 0.62 (LMSYS) for their ranker, 0.74 and 0.84 for an "oracle" (one sampling seed
predicting another), 0.24 and 0.17 for a 10-bucket classifier, which had much worse latency.
Tau fell to 0.45 and 0.40 across datasets (distribution shift). Predictor overhead was under 2%
of prefill time. Scheduling is iteration-level and preemptive (re-sorted every step) in vLLM
0.4.1 on A100s. Starvation prevention (priority promotion with a quantum) cut mean
`max_waiting_time` 3.3x to 3.4x for under 10% (worst under 30%) latency cost.

**Limitations they state.** Tau can hide large latency differences (two shuffles with equal tau 0.5
differed 1.8x in latency). They ignore prompt length because prefill was 5% to 8% of time, and note
that long prompts are easy because prompt length is known and prefill time can be profiled.

**Consequences.** (a) H2 must inject several error shapes, not only random noise. (b) H1 should
include a prompt-length-only ordering, since on CPU the known prompt length may carry most of
the signal at zero estimation cost. (c) Their per-request starvation measure
`max(TTFT, max inter-token gap)` is now a derived metric (`max_wait_s`). (d) Their gains rest on
preemption; THROVEX is non-preemptive, so transfer is still open.

## 5. Not yet read (still R0 or abstract level)

FastServe (NSDI 2026 version), VTC / Fairness in Serving LLMs, Li-Dai-Peng throughput-optimal
scheduling, Sarathi-Serve, Fluid-Guided scheduling, Bari et al., the robust-prediction paper,
Arrow, and the newly found Ao et al. 2606.15555 (service-induced congestion under memory limits,
cited by 2612.02487). Also unsearched: SGLang, Splitwise, Andes, Llumnix, Mooncake, Vidur, SLINFER.

## 6. FastServe (arXiv:2305.05920, later version of the PDF; NSDI 2026) - R2

Peking University. Preemption at token granularity with a **skip-join MLFQ**: input length is known, so
the profiled first-iteration time picks the initial queue (higher queues skipped); quanta double per
level; a job that exhausts its quantum is demoted; starved jobs are promoted to the top (threshold
tuned to the SLO, 300 ms by default). Preemption needs KV state kept or swapped (peak KV up to 7x
FCFS in their small test), so they swap proactively over PCIe: swap-out of a 2.3 GB state took about
36 ms against a 60 ms token on their GPU testbed.

**Numbers (this version; versions differ, do not quote without one).** Up to 31.4x (average latency)
and 17.9x (tail) higher throughput than vLLM under the same SLO; recompute-on-preempt was 2.7x
worse and reactive swapping 1.7x worse than proactive swapping; swap time under 5% of latency.
Up to 90% of end-to-end latency was queueing delay on ShareGPT and Alpaca. Metrics: average
per-token latency (mean of latency / output length), P95 tail, and "P95 goodput" (rate at which 95%
of jobs meet both a first-phase and a decode-phase SLO).

**Consequences.** (a) Their fixed-priority-by-input-length strawman wins when the first iteration
dominates and loses when decode dominates; naive MLFQ is the reverse; skip-join is good across
ratios (Figure 14). That is the decomposition planned for H1, and it gives falsifiable predictions
by workload (W2 prefill-heavy, W3 decode-heavy). (b) The profiled-first-iteration idea is what
`calibrate` provides. (c) For H6 (external preemption), "kill and recompute" is the baseline to beat
and the swap-to-token-time ratio is the deciding quantity. (d) Normalized latency (e2e / output
tokens) is added as a metric for comparability.

## 7. Sarathi-Serve (OSDI 2024) - R2

Engine-level: chunked prefills and stall-free batching (decodes packed first, prefill chunks fill the
rest of a token budget). Shows prefill-prioritizing batching causes multi-second "generation stalls"
for running requests, and that a token budget trades TBT tail against chunking overhead (up to
about 25% at 512-token chunks, negligible at 2048). Capacity is defined as the maximum QPS that meets
latency targets while the **median scheduling delay stays under 2 s**; SLOs are P99 TBT set to 5x
(strict) and 25x (relaxed) of a decode iteration without prefill interference.

**Consequences.** (a) Chunked prefill is a backend concern (boundary doc); THROVEX can only measure
it and tune `-b` / `-ub`. New question EQ5: how long do running slots stall when a long prompt
arrives on CPU llama.cpp, as a function of those flags. (b) Adopt the capacity definition and
relative SLOs as defaults (ADR 0009 addendum). (c) `calibrate` now suggests SLOs as 5x and 25x of
the measured per-token time at concurrency 1.

## 8. Throughput-optimal scheduling (Dai, Deng, Li, Peng; arXiv:2504.07347v3, 18 May 2026) - R2

(Appendix D, the fork-join proof, not read.) Model: iteration-level batching with a token budget
`b_max` and batch time `t_b = c + a*ceil(b/b0)` (R^2 above 0.97 on A100 GPUs). A **work-conserving**
policy (always fills the batch to the budget when enough tokens wait) is stable iff
`lambda * (m_p + m_d) < b_max / t_{b_max}`; Orca and Sarathi-Serve qualify, FasterTransformer and
vanilla vLLM can be unstable. With a batch-size limit `k_max` the stability region becomes a convex
hull and always filling to `b_max` can fail: at one operating point a smaller budget stayed stable
while a larger one diverged. A simple Lyapunov proof of the single-server result needs only
work-conservation, not bounded overtaking.

**Consequences.** (a) THROVEX's dispatcher is work-conserving over slots, so ordering policies are
judged on latency and fairness, never raw throughput (already adopted). (b) This is an engine-level
GPU model; mapping it onto an external slot queue on CPU is an analogy, not a theorem, so no
stability claim is made. (c) The `k_max` result is theory-level support for H4: slot count,
concurrency cap and `-b` / `-ub` belong in the EQ1 grid. (d) The ideal-rate benchmark suggests EQ6:
compare measured saturation with the rate implied by calibrated costs.

## 9. Fairness in Serving LLMs (VTC; OSDI 2024) - R2

Algorithm 2 read in full, plus appendices A to C; the theorem proofs were skimmed. Per-client counters;
select the client with the smallest counter and its earliest request; charge `w_p * input_length` at
dispatch and `w_q` per decoded token as generated; on a client's re-entry lift its counter to the
minimum of active counters (or the last departed client's if the queue was empty). Weights follow
API pricing (`w_p = 1`, `w_q = 2`). Theorem 4.4: for backlogged clients the service difference is at
most `2 * max(w_p * L_input, w_q * M)`, where `M` is the largest token count that fits a running
batch. Theorem 4.8: **any work-conserving non-preemptive scheduler can be forced to a difference of
at least `w_q * M`**, so a tighter bound needs preemption, length prediction, or per-client caps.

**Variants and results.** Weighted VTC (weights 1:2:3:4 gave service in those ratios); a profiled
non-linear cost function for Llama-2-7B on A10G, which on real traces showed an insignificant gap to
baselines while keeping low-rate clients' response times low; length prediction (average of a
client's last five outputs, or an oracle) cut max service difference from 192.9 to 34.0 (with 50%
prediction error) and 5.9 (oracle) in a 2-client synthetic run. Request-rate limits cost throughput.
Least-counter-first without the counter lift inherits old deficits. The paper says it is not seeking
the optimal cost function, and that VTC conflicts with prefix-cache-aware scheduling unless
fairness bounds are set.

**Consequences.** (a) H5 is narrower than first written: VTC with a profiled cost function is
already demonstrated; the open parts are a CPU measurement, an external non-preemptive
implementation, and calibrated versus default weights compared directly. (b) VTC with length
prediction maps onto THROVEX's estimator (charge the estimate at dispatch, correct at completion).
(c) `SchedulingPolicy` lacks per-request hooks (`on_dispatch`, `on_complete`) that VTC needs; see the
spec's known gaps. (d) Theorem 4.8 is a fairness reason to test preemption (H6). (e) Metrics to
reuse: service rate per client in windows, first-token latency per client, and the paper's
"service difference" definition.

## 10. Reading status after this round

All eight priority readings are done. Depth caveats: slim-serve and Narwhal were read at README level
only (no source, no Narwhal evaluation post); Li et al. appendix D not read. Still unread: Fluid-Guided
scheduling (2504.11320), Bari et al. (2508.01002), the robust-prediction paper (2508.14544), Arrow
(2505.11916), Ao et al. (2606.15555), SLINFER, and SGLang, Splitwise, Andes, Llumnix, Mooncake, Vidur.
