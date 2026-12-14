# 02 - Research Gap Analysis

Status: Stage 0 draft. Based on R0-depth reading (see 01-literature-review.md). Every strength
rating below is provisional until the R2 reading plan is complete.

## 1. Positioning decision

A server that adds queueing, admission control, deadlines, cancellation and metrics on top of
llama.cpp already exists in several forms (slim-serve, Narwhal, Mesh-LLM, course projects). A
V1 that only does that would be a re-implementation, not a contribution.

THROVEX is therefore positioned as:

1. **An extensible orchestration framework**: stable extension points for scheduling policies,
   admission mechanisms, workload estimators, resource managers, backend adapters and
   hardware-aware optimizers, so researchers can swap one component and hold the rest fixed.
2. **A reproducible experiment platform**: pre-registered hypotheses, identical arrival traces,
   environment manifests, raw-trace-derived reports.
3. **An empirical study** of orchestration-layer decisions on llama.cpp-class backends, CPU first.

The contribution is the framework plus measured findings. Algorithmic novelty is **not** assumed.

## 2. Candidate contributions

Strength key: **Weak** = already done or low expected value. **Moderate** = adjacent work exists,
a specific untested condition remains. **Unknown** = not enough evidence either way.

| # | Candidate | Existing work found | What appears unsolved | Strength |
|---|---|---|---|---|
| C1 | Worst-case KV/token admission external to llama.cpp | arXiv:2612.02487 (CPU, external proxy, cgroup budget); Robust KV (2607.16892); Narwhal slot-wait refusal | Combining it with cost-aware ordering; its own stated weakness is short requests delayed behind long ones | Weak as a standalone claim; Moderate as part of C2 |
| C2 | Estimate-based ordering for non-preemptive external schedulers on CPU slots | FastServe, Fu et al., PARS, Zheng et al. (all GPU, mostly engine-integrated or preemptive) | Transfer to an external, non-preemptive, shared-CPU-slot regime; tolerance to estimator error; interplay with C1 | Moderate |
| C3 | Hardware-calibrated fairness cost weights | VTC (token-weighted counters) | Whether CPU prefill/decode cost ratios change fairness outcomes and whether calibration beats fixed weights | Unknown |
| C4 | Concurrency (slot count, threads) selection | llama-bench exists for single-process throughput; general tuning folklore | Serving-level, load-aware selection of slot count and thread split on CPU; interior optimum is a hypothesis, not a fact | Moderate |
| C5 | Orchestrator-level preemption via slot save/restore | FastServe (engine-level); Narwhal uses slot files to move KV between engines | Whether an *external* orchestrator can preempt cheaply enough on CPU for short-request benefit | Unknown, exploratory |
| C6 | CPU/GPU request placement on one node, partial offload | Melange (offline GPU provisioning), Narwhal (profile-based placement), BOute | Per-request cost-based routing between CPU and GPU instances on one host | Unknown; hardware-gated |
| C7 | Extensible policy SDK with trace replay | Vidur-style simulators (unverified, not read), slim-serve pluggable backends only | A policy-level SDK that runs identically against a fake backend and a real one | Moderate, mainly an engineering contribution |
| C8 | Online adaptive scheduling | Learning-to-rank schedulers; adaptive systems in Narwhal/Arrow | Benefit over a well-tuned static policy | Unknown; Research phase only |

## 3. Constraint that shapes every hypothesis

THROVEX is **non-preemptive** by default: once a slot is running, the only tools are cancel (wasting
prefill) or, experimentally, slot save/restore (C5). Classical results (SJF minimizes mean wait for
non-preemptive single-server queues when sizes are known) apply in modified form. With several
slots sharing one CPU, per-request service rate falls as concurrency rises, so the system is closer to
processor sharing during decode than to independent servers. That interaction is why C4 is
investigated before C2.

Theory also says throughput does not need clever ordering: work-conserving policies are
throughput-optimal in the model of Li, Dai and Peng (R0). Gains from ordering must therefore be
claimed in latency, tail latency, goodput under SLO, or fairness, never in raw throughput.

## 4. What we will not claim

- That any scheduling policy is novel. We claim measured behavior in a specified regime.
- That results on one CPU generalize to other hardware. Every result is tied to an environment manifest.
- That simulation results are measurements. Simulated numbers are labeled as such.
- Anything about GPU or hybrid performance until measured on GPU hardware.
- That the gap list above is complete. It reflects a bounded search in December 2026.

## 5. Decision rules

- A candidate moves from "Research" to a V2 feature only when its hypothesis is confirmed in a
  confirmatory run with the pre-registered criteria.
- A candidate with a negative result is kept in the repository as a documented negative result.
- A candidate found to duplicate prior work after R2 reading is reclassified as "reproduction"
  (still valuable if it replicates on a new regime) and described as such.
