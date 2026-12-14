# Policy: fcfs

Status: implemented (unit-tested). Source: `src/throvex/scheduler/fcfs.py`.

- **Algorithm.** Serve requests in arrival order.
- **Data structure.** `OrderedDict` keyed by request id.
- **Complexity.** push O(1), pop O(1), remove O(1), memory O(n).
- **Trade-offs.** Predictable and starvation-free, but a long request blocks short ones behind it (head-of-line blocking). This is the baseline the other policies are compared against.
- **Benchmark methodology.** Baseline cell in every policy comparison; also the "no features" configuration used to measure THROVEX overhead (EQ2).
- **Tests.** Order, removal, duplicate id, protocol conformance, and a property test checking queue bound (I3) and FCFS order against a reference model.
