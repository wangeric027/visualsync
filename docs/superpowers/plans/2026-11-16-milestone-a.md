# Milestone A Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Measure a simple offline synchronization baseline from reproducible media through persisted assets and machine-readable quality/runtime reports without a GUI.

**Architecture:** A Python package under `packages/sync-core/src/visualsync` exposes CLI, media, storage, timing, and benchmark boundaries. A deliberately limited known-pair baseline compares a supplied visual anchor against a uniquely dominant PCM WAV peak. Ground truth is passed only to evaluation, never to the baseline.

**Tech Stack:** Python 3.11+, standard library, SQLite, external FFmpeg/FFprobe; unittest; setuptools packaging.

**Spec:** `docs/architecture/visualsync-v0.5.md` (user approved November 16, 2026).

## Global Constraints

- Fully offline on Apple Silicon.
- Original files remain untouched.
- `audio_source_time = video_source_time + offset`.
- One-to-one; unmatched files permitted.
- Use frame presentation timestamps, not assumed fixed frame intervals.
- All quality thresholds are proposed release targets, not existing experimental results.
- No export or GUI in this milestone; no inferred high-confidence automatic matches.

## Review Focus

- Missing, corrupt, unsupported, or changing media must fail clearly without partially importing an asset.
- Fractional frame rates, nonzero stream starts, multichannel WAV, and negative offsets retain exact timing metadata.
- Reimport and reopen must retain identity; a changed file must invalidate its old fingerprint.
- Duplicate assignments, invalid labels, and zero predictions must never inflate quality scores.
- Ground-truth checksums must be verified before timing; report overhead and cache mode must be explicit.

## Execution choice

Implement inline in the current empty checkout on `codex/milestone-a`, with a fresh whole-change reviewer. The user explicitly authorized starting Milestone A and repository creation. Preserve their complete design; no additional architecture approval is needed. Repository is private, as requested. MIT versus Apache licensing remains undecided; do not add a license grant.

### Task 1: Exact timing and persistent media import

**Files:** `pyproject.toml`, `.gitignore`, `packages/sync-core/src/visualsync/{__init__,timing,media,storage}.py`, `tests/test_core.py`.

**Interfaces:** `pts_seconds(pts: int, time_base: str) -> Fraction`; `sample_seconds(sample: int, sample_rate: int) -> Fraction`; `sync_offset(video_time: Fraction, audio_time: Fraction) -> Fraction`. `probe(path: Path, ffprobe: str = 'ffprobe') -> MediaInfo`; `fingerprint(path: Path) -> str`; `AssetStore(database: Path).import_asset(path: Path, kind: str) -> dict`; `list_assets() -> list[dict]`.

- [x] Write tests for exact 1001/30000 timestamps, +/- offsets, invalid sample rates, realistic FFprobe parsing, silent-video classification, multichannel audio, failures, reimport, reopen, and changed sources.
- [x] Run `python3 -m unittest discover -s tests -v`; expect missing implementation failures.
- [x] Implement rational timing, bounded FFprobe subprocess, complete stream metadata, SHA-256 fingerprints and transactional SQLite import with stable path identity and fingerprint revision.
- [x] Run the same tests; expect all passing. Commit the foundation.

### Task 2: Manifest validation, baseline, and evaluation

**Files:** `packages/sync-core/src/visualsync/{manifest,baseline,evaluation}.py`, `tests/test_benchmark.py`.

**Interfaces:** `load_manifest(path: Path) -> Manifest`; `verify_assets(manifest: Manifest) -> None`; `analyze(inputs: AnalysisInput) -> list[Prediction]`; `evaluate(truth: tuple[TruthPair, ...], predictions: list[Prediction], video_ids: set[str], audio_ids: set[str]) -> dict`.

- [x] Write tests for invalid versions, duplicate IDs/pairs, nonfinite offsets, bad checksum, label isolation, +/- baseline offsets, ambiguous/silent WAV abstention, channel selection, incorrect pairs, empty predictions, and independent precision/recall/coverage/timing metrics.
- [x] Run tests; expect missing implementation failures.
- [x] Implement strict JSON manifest records, one-to-one validation, streaming PCM16 peak baseline with explicit input pairing and visual anchors, and evaluator with null denominators. Reject near-equal separated peaks. Mark every output as uncalibrated/proposed.
- [x] Run full suite; expect passing. Commit benchmark primitives.

### Task 3: Runnable benchmark and reproducible fixtures

**Files:** `packages/sync-core/src/visualsync/{runner,fixtures,cli,__main__}.py`, `tests/test_integration.py`, `README.md`, `docs/evaluation/milestone-a.md`, `.github/workflows/tests.yml`.

**Interfaces:** `run_benchmark(manifest_path: Path, database: Path, report: Path) -> dict`; `create_fixture(directory: Path) -> Path`; CLI `import`, `assets`, `fixture`, `benchmark`.

- [x] Write real-FFmpeg tests for deterministic synthetic silent video + stereo WAV, signed offsets, unrelated assets, import and reopen, full CLI report, checksum rejection, existing output refusal, and input hashes unchanged.
- [x] Run tests; expect missing implementation failures.
- [x] Implement FFmpeg fixture generation, monotonic stage timings, run status persistence, immutable reports, environment/tool versions and explicit no-feature-cache status. Analysis timer includes probing, indexing, baseline, and result persistence; fixture generation/checksum preflight/evaluation/report serialization are excluded and labeled.
- [x] Document setup, commands, manifest format, baseline limitations, and later milestones; add CI with FFmpeg and Python 3.11/3.13.
- [x] Run full suite and a real CLI fixture/benchmark smoke test; inspect report and unchanged input hashes. Commit.

### Completion

- [x] Fresh independent review against Milestone A and the five review focus cases; fix important findings with failing regression tests first.
- [x] Build/install the package in an isolated venv and verify CLI outside repository.
- [x] Create private GitHub repository `visualsync`, push verified commits, and confirm remote SHA. If GitHub authentication requires user interaction, complete local work and identify the exact remaining step.

## Scope coverage

Milestone A deliverables are covered by Tasks 1–3. Neural models, automatic slate detection, preview generation, global candidate retrieval, exports, desktop UI, full hardware performance qualification, and model licensing are later milestones. The synthetic baseline validates the measurement plumbing only and cannot qualify B1 or the 600-second production target.

## Verification record

27 tests pass on Python 3.13 and verification is repeated on Python 3.11. A fresh independent review found SQLite sidecar source collisions, truncated media acceptance, and nonzero-start duration errors; all received real-media RED→GREEN regression tests. Packaging and an outside-checkout installed-wheel smoke test passed. Published to the private `wangeric027/visualsync` repository on `main`; remote commit verified during delivery.
