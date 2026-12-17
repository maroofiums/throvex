# References

Verification column: **search** = confirmed in a December 2026 search result (title, authors or venue seen);
**citation** = seen only inside another paper's reference list; **unread** = not yet searched.
No entry has been read in full (R0). See 01-literature-review.md.

| Ref | Citation | Verification |
|---|---|---|
| Orca | Yu, Jeong, Kim, Kim, Chun. Orca: A Distributed Serving System for Transformer-Based Generative Models. OSDI 2022, pp. 521-538 | search |
| vLLM | Kwon et al. Efficient Memory Management for LLM Serving with PagedAttention. SOSP 2023, pp. 611-626 | citation |
| Sarathi-Serve | Agrawal et al. Taming Throughput-Latency Tradeoff in LLM Inference with Sarathi-Serve. OSDI 2024. arXiv:2403.02310 | search |
| DistServe | Zhong et al. DistServe: Disaggregating Prefill and Decoding for Goodput-optimized LLM Serving. OSDI 2024. arXiv:2401.09670 | search |
| FastServe | Wu et al. FastServe: Iteration-Level Preemptive Scheduling for LLM Inference. NSDI 2026 (arXiv:2305.05920, 2023) | search |
| LTR | Fu, Zhu, Su, Qiao, Stoica, Zhang. Efficient LLM Scheduling by Learning to Rank. NeurIPS 2024. arXiv:2408.15792 | search |
| PARS | Tao et al. PARS: Low-Latency LLM Serving via Pairwise Learning-to-Rank. arXiv:2510.03243 | search |
| Length perception | Zheng et al. Response Length Perception and Sequence Scheduling. NeurIPS 2023 | citation |
| Multi-Bin | Multi-Bin Batching for Increasing LLM Inference Throughput. arXiv:2412.04504 | search |
| VTC | Sheng et al. Fairness in Serving Large Language Models. OSDI 2024, pp. 965-988. arXiv:2401.00588 | search |
| Throughput-optimal | Li, Dai, Peng. Throughput-Optimal Scheduling Algorithms for LLM Inference and AI Agents. arXiv:2504.07347 | search |
| Fluid-guided | Ao et al. Optimizing LLM Inference: Fluid-Guided Online Scheduling with Memory Constraints. arXiv:2504.11320 | search |
| Optimal sched. | Bari, Hegde, de Veciana. Optimal Scheduling Algorithms for LLM Inference: Theory and Practice. arXiv:2508.01002 | search |
| Robust predictions | Adaptively Robust LLM Inference Optimization under Prediction Uncertainty. arXiv:2508.14544 | search |
| Robust KV | Robust KV Cache Management for LLM Serving. arXiv:2607.16892 (alphaXiv listing) | search |
| WRR | Write, Return, Reserve: KV Memory for Multi-User CPU LLM Servers under a Memory Budget. arXiv:2612.02487 | search (snippets only; full fetch blocked) |
| Melange | Griggs et al. Melange: Cost Efficient LLM Serving by Exploiting GPU Heterogeneity. arXiv:2404.14527 | search |
| BOute | Quality-aware scheduling over heterogeneous models and GPUs. arXiv:2602.10729 | search |
| Arrow | Wu et al. Arrow: Adaptive Scheduling Mechanisms for Disaggregated LLM Inference Architecture | citation |
| slim-serve | PyPI project slim-serve 0.1.0 | search (self-reported) |
| Narwhal | PyPI project narwhal-inference 0.9 to 0.13 | search (self-reported) |
| Mesh-LLM | GitHub release v0.76.0, 2026-09-10 | search (self-reported) |
| llama.cpp server | llama.cpp HTTP server README (version-dependent) | search; verify at pinned commit |
| Not yet searched | SGLang (RadixAttention), Splitwise, Andes, Llumnix, Mooncake, Vidur, GuideLLM, vLLM benchmark tooling | unread |

## Added 2026-12-14

| Ref | Citation | Verification |
|---|---|---|
| WRR | Kethisvarasuthan, Peiris. Write, Return, Reserve. arXiv:2612.02487 v1 (27 Nov 2026) | **read in full (R2)** |
| LTR | Fu et al. arXiv:2408.15792v1 | **read in full (R2, v1 text)** |
| slim-serve | PyPI slim-serve 0.1.0 (13 Oct 2026) README | R2-README |
| Narwhal | PyPI narwhal-inference 0.13.0 README and changelog; 0.58.0 exists 11 Dec 2026 | R2-README |
| Arrow | Wu et al. arXiv:2505.11916 (named on Narwhal's page) | citation only |
| Service-induced congestion | Ao et al. arXiv:2606.15555 (cited by WRR) | citation only |
| SLINFER | Xu et al. HPCA 2026 (cited by WRR) | citation only |

## Read 2026-12-15

| Ref | Citation | Verification |
|---|---|---|
| FastServe | Wu et al. arXiv:2305.05920 (later PDF version; NSDI 2026) | **read in full (R2)** |
| Sarathi-Serve | Agrawal et al. OSDI 2024 (Princeton-hosted PDF) | **read in full (R2)** |
| Throughput-optimal | Dai, Deng, Li, Peng. arXiv:2504.07347v3 (18 May 2026) | **read (R2), appendix D not read** |
| VTC | Sheng et al. arXiv:2401.00588 (full PDF) | **read (R2), proofs skimmed** |
