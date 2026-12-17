# 01 - Literature Review

Status: Stage 0 draft. Search conducted December 2026.

## 0. Method and honesty about depth

Every entry carries a **reading depth**:

- **R0**: seen via abstract, search snippet, or another paper's citation. Not read.
- **R1**: skimmed.
- **R2**: read in full, claims checked.

Almost everything below is **R0**. Findings are therefore leads, not conclusions. A gating task
before any novelty claim is an R2 read of every entry tagged *priority* (see section 8).
A reference with "from citation only" was found in another paper's reference list and not
independently confirmed.

Update 2026-12-14: arXiv:2612.02487, slim-serve, Narwhal and Fu et al. (learning to rank) have now
been read; see `04-reading-notes.md` for what was read, depth and corrections. Those four entries
below keep their original R0 summaries; where a summary was wrong or overstated, section 9 says so.

## 1. Engine-level scheduling (the layer THROVEX does NOT own)

| Work | Core idea | Venue | Depth |
|---|---|---|---|
| Orca (Yu et al.) | Iteration-level scheduling and selective batching: the batch is rebuilt every iteration, so finished requests return immediately and new ones wait one iteration. | OSDI 2022, pp. 521-538 | R0 |
| vLLM / PagedAttention (Kwon et al.) | Paged KV-cache memory management enabling large continuous batches. | SOSP 2023, pp. 611-626 (from citation only) | R0 |
| Sarathi-Serve (Agrawal et al.) | Chunked prefills and stall-free batching to trade off throughput against time-between-tokens tail latency. arXiv:2403.02310. | OSDI 2024 | R0 |
| DistServe (Zhong et al.) | Disaggregates prefill and decode onto different GPUs; optimizes per-GPU *goodput* (max rate within TTFT and TPOT SLO attainment). arXiv:2401.09670. | OSDI 2024 | R0 |

**Implication.** Batching, KV paging, and prefill/decode interference are engine concerns. THROVEX
sits outside the engine, so it can influence them only through admission, ordering, concurrency
limits, and configuration. The *goodput* metric from DistServe is adopted for evaluation.

## 2. Request ordering under unknown output length

| Work | Core idea | Venue | Depth |
|---|---|---|---|
| FastServe (Wu et al.) | Token-granularity preemption with a skip-join MLFQ; exploits that input length is known but output length is not ("semi information-agnostic"). arXiv:2305.05920. | NSDI 2026 (arXiv v1 2023) | R0, priority |
| Efficient LLM Scheduling by Learning to Rank (Fu et al.) | Exact output length is hard to predict, but *relative ranking* can be predicted by a small model; approximates SJF/SRTF. Reports 2.8x lower chatbot latency and 6.5x higher synthetic-data throughput on their setup. arXiv:2408.15792. | NeurIPS 2024 | R0, priority |
| PARS | Pairwise learning-to-rank with margin ranking loss for SJF-like scheduling. arXiv:2510.03243. | preprint | R0 |
| Response Length Perception and Sequence Scheduling (Zheng et al.) | LLM-based output-length prediction used to group requests. | NeurIPS 2023 (from citation only) | R0 |
| Multi-Bin Batching | Bins requests by estimated output length under static batching; queueing-theoretic treatment. arXiv:2412.04504. | preprint | R0 |

**Implication.** The leading evidence for estimate-based ordering is GPU, engine-integrated, and
mostly preemptive or iteration-level. Whether it transfers to a non-preemptive, external,
CPU-slot setting is open and is exactly what THROVEX can test.

## 3. Fairness

| Work | Core idea | Venue | Depth |
|---|---|---|---|
| Fairness in Serving LLMs (Sheng et al.) | Virtual Token Counter (VTC): per-client weighted-token counters, serve the least-served backlogged client, counter lift on re-entry. Proves a 2x tight bound on service difference between backlogged clients. Variants: weighted VTC, VTC with length prediction. arXiv:2401.00588. | OSDI 2024, pp. 965-988 | R0, priority |

**Implication.** VTC is the baseline fair policy. Its cost function (token weights) is
hardware-dependent; on CPU the prefill-to-decode cost ratio may differ from GPU assumptions.

## 4. Theory of LLM scheduling

| Work | Finding | Depth |
|---|---|---|
| Li, Dai, Peng. Throughput-Optimal Scheduling for LLM Inference and AI Agents. arXiv:2504.07347 | Work-conserving policies are throughput-optimal in their queueing model; Orca and Sarathi-Serve qualify, while FasterTransformer and non-mixed-batching vLLM can be unstable under moderate load. Frames latency optimization as choosing among throughput-optimal policies. | R0 |
| Ao et al. Fluid-Guided Online Scheduling with Memory Constraints. arXiv:2504.11320 | KV growth breaks classical SJF assumptions; WAIT / NestedWAIT threshold policies near fluid optimum; FCFS can trigger cascading evictions. | R0 |
| Bari, Hegde, de Veciana. Optimal Scheduling Algorithms for LLM Inference. arXiv:2508.01002 | Routing and scheduling model, throughput-optimal scheduler, SLO-aware design across user tiers. | R0 |
| Adaptively Robust LLM Inference under Prediction Uncertainty. arXiv:2508.14544 | Scheduling from interval predictions of output length; conservative (upper-bound) versus optimistic (lower-bound, refine online) algorithms. | R0 |
| Mitzenmacher and Shahout (2025), as quoted by Li et al. | Position that LLM serving opens many unexplored queueing problems. | citation only |

**Implication.** Throughput-optimality is cheap (be work-conserving). Latency, fairness and tail
behavior are where policy choice matters. This directly motivates measuring policies by
latency-under-load and goodput, not raw throughput.

## 5. Memory-aware admission

| Work | Finding | Depth |
|---|---|---|
| Write, Return, Reserve: KV Memory for Multi-User CPU LLM Servers under a Memory Budget. arXiv:2612.02487 (Dec 2026) | Modifies llama.cpp multi-slot serving to commit KV pages on first write and return them after requests; an external proxy admits a request only if its worst-case KV requirement (from the model header) fits a cgroup budget. Own stated limitations: handles completion endpoints only, relies on a measured margin, and can delay short requests behind long ones. | R0 (snippets), priority |
| Robust KV Cache Management for LLM Serving (alphaXiv 2607.16892) | Frames KV reservation under output-length uncertainty as a trade-off between preemption (under-reservation) and waste (over-reservation). | R0 |

**Implication.** Worst-case, backend-external KV admission for CPU llama.cpp already exists. It is
not a THROVEX novelty. Its self-reported weakness (short requests delayed behind long ones) is a
documented, testable gap.

## 6. Heterogeneity and placement

| Work | Finding | Depth |
|---|---|---|
| Melange (Griggs et al.). arXiv:2404.14527 | Cost-aware bin packing (ILP) over GPU types using request size, rate, SLO; up to 77% cost reduction in conversational settings versus one GPU type. Offline provisioning, not per-request routing. | R0 |
| BOute. arXiv:2602.10729 | Joint heterogeneous model routing and GPU deployment. | R0 |
| Arrow (Wu et al.), as cited by Narwhal | Adaptive scheduling for disaggregated architectures. | citation only |

**Implication.** Datacenter work targets GPU-type provisioning. CPU+GPU placement on one node
with partial offload is less covered in what was found, but that is an absence in a small search,
not proof of a gap.

## 7. Practical llama.cpp orchestration projects (self-reported, not peer reviewed)

These matter because they overlap THROVEX V1. Claims are from PyPI/GitHub pages (R0).

- **slim-serve 0.1.0** (PyPI): small server over llama.cpp and MLX with admission control,
  deadlines, cancellation, Prometheus metrics, pluggable backends, a deterministic fake engine
  for tests and overhead benchmarks. It reports about 28 ms added per request and about 0.7 ms
  per streamed token on its test setup. Overlaps most of V1 infrastructure.
- **Narwhal** (PyPI, versions 0.9 to 0.13): llama.cpp fleet plus router on one machine (CPU or
  NVIDIA GPU), latency-aware admission, profile-based placement, prefill/decode on separate
  llama-server processes with KV moved through slot files, role switching under load, and
  vLLM/SGLang/TensorRT-LLM engine backends. Cites Arrow for its algorithms. Overlaps the
  hardware-aware placement and multi-backend vision.
- **Mesh-LLM** release notes (Sep 2026): scheduler lab, cache-aware radix scheduling, bounded KV
  admission.
- **Memory-Aware-Agent-Edge-Serving** (course project): scheduler with concurrency cap and
  admission over llama-server on CPU.
- **llama-server itself**: parallel slots (`--parallel`), continuous batching, per-request
  `cache_prompt` prefix reuse, `/slots` introspection, Prometheus `/metrics`, slot save/restore
  when a slot path is configured. Total context is split across slots. Exact flags and defaults
  differ by version and must be verified at a pinned commit.

**Implication.** A generic "scheduler plus admission plus metrics server over llama.cpp" is already
built by others. THROVEX's defensible position is elsewhere (see gap analysis).

## 8. Reading plan (gating for Stage 0 sign-off of any novelty claim)

R2-read, in order: (1) arXiv:2612.02487, (2) slim-serve source and docs, (3) Narwhal evaluation
page and its Arrow reference, (4) Fu et al. learning-to-rank, (5) FastServe NSDI 2026 version,
(6) VTC, (7) Li/Dai/Peng, (8) Sarathi-Serve. Still unread and not yet searched: SGLang
(RadixAttention), Splitwise, Andes (QoE), Llumnix, Mooncake, Vidur (simulator), GuideLLM and vLLM
benchmark tooling.

## 9. Corrections and updates after reading (2026-12-14)

- **Fu et al. (learning to rank):** the headline "2.8x" is P90 per-token latency against the
  Perception-Only baseline in a 2k-request burst, and "6.5x" is for generating synthetic data when
  short responses are preferred (it generates fewer tokens). Do not quote them as general speedups.
  The method is preemptive and iteration-level. Now R2 (v1 text).
- **arXiv:2612.02487:** summary above was accurate. Added: it needs a patched llama.cpp; stock
  llama.cpp commits all KV at start-up; CPU throughput saturates near 10 concurrent sequences on
  15 cores; the FIFO "short behind long" delay was a pilot (TTFT 1.3 s to 6.8 s). Now R2.
- **slim-serve and Narwhal:** README-level reads. Narwhal is far more capable than the earlier
  one-line summary suggested (SLO-aware predictive admission, measured profiles, HA routers,
  version 0.58.0 by 11 Dec 2026). Neither is peer reviewed.
- **New leads:** Ao et al. arXiv:2606.15555; SLINFER (HPCA 2026); Arrow arXiv:2505.11916.

## 10. Corrections and updates after the second reading round (2026-12-15)

- **FastServe:** the arXiv PDF I read reports up to 31.4x average and 17.9x tail throughput gains over
  vLLM; other versions report different figures, so quote only with a version. Preemptive, GPU.
- **Li et al. (arXiv:2504.07347):** authors are Dai, Deng, Li, Peng in v3 (18 May 2026), not "Li, Dai,
  Peng". The stability result is for an engine-level batch model; with a batch-size limit the stability
  region changes and filling the batch is not always optimal.
- **VTC:** the "2x tight bound" is an upper bound of twice `max(w_p*L_input, w_q*M)` against a lower
  bound of `w_q*M` for any non-preemptive work-conserving scheduler. The paper includes a profiled cost
  function variant and a length-prediction variant.
- **Sarathi-Serve:** engine-level; defines capacity with a 2 s median scheduling-delay bound and TBT
  SLOs at 5x and 25x of an uninterfered decode iteration.
- Depth tags in the tables above are superseded: these four, plus arXiv:2612.02487 and Fu et al., are
  now R2 (see `04-reading-notes.md`).
