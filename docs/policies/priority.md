# Policy: priority

Status: implemented (unit-tested). Source: `src/throvex/scheduler/priority.py`, `heap.py`.

- **Algorithm.** Serve the lowest integer priority first. Ties: earlier arrival, then push order.
- **Data structure.** Min-heap with lazy deletion; `remove` drops the live record and the stale heap entry is skipped later. The heap is rebuilt in O(n) when stale entries outnumber live ones.
- **Complexity.** push O(log n); pop amortized O(log n); remove O(1); memory O(n).
- **Trade-offs.** Important traffic jumps the queue. With no ageing, a steady flow of high-priority requests can starve low-priority ones indefinitely (ageing is a V2 policy). Priority comes from the client, so public exposure needs authentication or caps, which V1 does not provide.
- **Benchmark methodology.** Compare with fcfs on identical traces with mixed priorities; report queue wait per priority class and the starvation tail.
- **Tests.** Ordering and tie-breaks, negative priorities, re-push after removal, compaction, a property test against a reference model, and real dispatch order through the dispatcher.
