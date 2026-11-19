# Milestone F — measured performance and bounded processing

Spec: `docs/architecture/visualsync-v0.5.md`, Milestone F and §3/§8.
Base: `5f5b1c030512e64f86f8ea0196c67f21e0e70124`. Execute inline using Superpowers.

## Global constraints

Keep source media immutable, rational source offsets, conservative unmatched outcomes, model signatures and approval/export boundaries. No lowered evidence thresholds. Production data is unavailable: generated fixtures and the upstream demo are engineering evidence only; the 600-second B1 gate remains unvalidated. Cold means no reusable feature cache, not an empty OS filesystem cache. Warm measurements must be separate. Do not enable an accelerator without accuracy and timing evidence. Reuse the clean checkout on `codex/milestone-f`; stack the PR on E without merging main.

## Task 1: Detailed profiling and repeatable performance reports

Add a headless `profile` command that creates a new output directory, runs three isolated cold analyses and one cache-seed/warm pair, records cProfile details, process resource counters, complete timing contracts and accuracy reports. Include whole-command elapsed time, platform information, missing-system-telemetry disclosure, cache hit counts and per-asset/stage timings. Persist final timing/metrics in SQLite as well as JSON. Never label a small or unqualified corpus a passing B1 run.

Interfaces: existing manifest + model folder in; independent run databases/reports, JSON summary and profile artifacts out. Tests cover run classification, incomplete/failed results, refusal to overwrite output, final persisted report and resource units. Run fixtures and demo baseline before optimization.

## Task 2: Bounded audio preprocessing and reusable retrieval descriptors

Preserve the upstream MFCC recipe and absolute sample/frame alignment while computing bounded blocks with global pre-emphasis and identical final padding. Test chunk boundaries, short/tail samples, silence, VAD/timestamp preservation and numerical parity against the upstream whole-signal recipe. Pool retrieval descriptors once per asset; retain only compact visual descriptors in collection memory, process one audio descriptor at a time, retain existing candidate ties, coverage and ordering. Skip mathematically impossible offsets/insufficient evidence without heuristic changes. Avoid recompressing a validated cache hit into the temporary feature bank. Test old/new retrieval parity including gaps, tracks, fractional search bounds, ties and empty sequences; record measured load/pool counts.

Interfaces: feature arrays and cache signature stay compatible; batch output gains additive profiling fields. Validate corruption and changing-source behavior still fail safely.

## Task 3: Apple Silicon inference and Core ML evaluation

Measure CPU thread configurations with verified local weights and realistic input shapes. Add an explicitly selected, validated CPU-thread override only if useful, record it in reports, keep a portable default. Evaluate Core ML conversion, FP32 output parity and latency in an isolated optional environment; archive machine-readable success or failure and exact versions. Keep accelerators experimental until full-pipeline quality is validated. No runtime downloads.

Interfaces: benchmark tooling consumes model directory; does not alter installed models or production inference backend. Test invalid configuration and numerical comparison failure handling. Record conversion limitations rather than inventing a speedup.

## Task 4: Regression evidence, app integration and branch review

Run Python 3.13/3.11 full suites, frontend workflows and real-model cold/warm profiles; compare predictions, offsets and alternatives to E. Exercise a long audio preprocessing workload and collection retrieval scaling. Document machine, times, memory measurement scope, cache behavior, production-data gap and remaining B1–B5 gates. Rebuild/verify native bundled runtime if core changes warrant it. Get one fresh whole-branch review, fix Important/Critical findings test-first in one pass, run final checks, publish a stacked PR and verify CI. Do not claim full Milestone F acceptance until qualifying reference benchmarks exist.
