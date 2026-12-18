# Knowledge graph readiness

**Generated:** 2026-11-23T05:38:43Z

**Current:** Relational evidence store + in-memory registry; no Neo4j/NetworkX persistence in production path.

| Technology | Fit | Recommendation |
|------------|-----|----------------|
| NetworkX in-memory | Prototype relationships claim→source→section | **Later** (P3) |
| SQLite graph tables | Audit trail, provenance edges | **Later** (P2) |
| Neo4j | Multi-study enterprise | **Not now** — ops cost |
| PyTorch Geometric GNN | — | **Not now** — no training data claim |

A clinical evidence graph would help **traceability** and **duplicate table detection** once TLF placement parity is fixed (see correctness audit).
