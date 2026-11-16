# Milestone B — SlateSync Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans, test first, then one fresh independent whole-change review.

**Goal:** Detect a visible slate closure and WAV clap candidates in a supplied known pair, estimate signed offsets with explicit uncertainty, and expose ambiguous alternatives through the CLI and benchmark harness.

**Architecture:** Optional OpenCV/NumPy/PyAV dependencies implement a conservative, high-contrast hinged-slate prototype. Source PTS travel with each decoded frame; source samples travel with each audio transient. A separate aligner retains all plausible event combinations and proposes only a unique correspondence. Existing Milestone A behavior remains available.

**Tech Stack:** Python 3.11+, OpenCV, NumPy, PyAV, FFmpeg/FFprobe, SQLite, unittest.

**Spec:** `docs/architecture/visualsync-v0.5.md`, Milestone B; user explicitly requested implementation. No real footage is available yet, so accuracy claims are restricted to generated fixtures.

## Global constraints

- Fully offline, no model or runtime network downloads.
- Original files remain untouched; no media export or automatic approval.
- `audio_source_time = video_source_time + offset`.
- Native presentation timestamps, not assumed fixed frame intervals.
- A clap alone never identifies the corresponding WAV among unknown recordings.
- Optional OCR is deferred; no scene/take recognition claims.

## Implementation choices

Use a classical CV prototype instead of selecting an unvalidated pretrained detector. Require a white board body, repeated contrasting clapper stripes, a tracked hinged bar and an open-to-closed trajectory. Full-frame discovery is default, optional normalized ROI can restrict it. A full native-frame scan favors correctness and tail-slate coverage over an unvalidated sparse sampling optimization. Hard resource limits must fail explicitly, never silently truncate.

Use a user-supplied known pair, not automatic cross-file retrieval. PCM WAV transients retain selected-channel timestamps and competing plausible impulses; no loudest-clap forced choice. Outputs are uncalibrated proposed/ambiguous/unmatched evidence. This is an experimental foundation pending production-footage validation.

## Review focus

- Nonzero starts, variable frame spacing, and rational frame timebases must yield source-relative timing and honest closure brackets.
- Cuts, static/open-only/closed-only slates, unrelated rectangles, and disappearance cannot become confident closures.
- Quiet audio, clipped spikes, stereo channel choice, PCM24/32, and multiple similar claps cannot cause a forced match.
- Decode failures/resource limits must surface, release file handles, and preserve source hashes.
- Baseline compatibility, label isolation, persisted ambiguity, and source/output collision guards must survive integration.

### Task 1: Audio transients and evidence alignment

**Files:** `packages/sync-core/src/visualsync/slate_types.py`, `slate_audio.py`, `slate_alignment.py`; `tests/test_slate_audio.py`, `tests/test_slate_alignment.py`.

**Interfaces:** `detect_transients(path: Path, channel: int = 0) -> list[AudioTransient]`; `align_events(visual: list[VisualClosure], audio: list[AudioTransient]) -> PairEvidence`. Rational offsets/brackets, uncalibrated scores, exact sample indices.

- [ ] Write failing tests for signed offsets, uncertainty bounds, silence, channel selection, PCM16/24/32, sustained tones, multiple impulses, truncation, invalid channel, and no forced match.
- [ ] Run targeted unittest files; observe missing implementation failures.
- [ ] Implement bounded-block transient onset analysis, short-event qualification, refractory grouping, strict WAV validation and exhaustive bounded event alternatives.
- [ ] Run full suite and commit.

### Task 2: Native-PTS visual slate closure detection

**Files:** `slate_video.py`, `slate_vision.py`, `slate_fixtures.py`; `tests/test_slate_vision.py`, `tests/test_slate_video.py`.

**Interfaces:** `iter_video_frames(path: Path, roi=None)` yields timestamped grayscale arrays; `observe_slate(gray) -> SlatePose | None`; `detect_closures(path: Path, roi=None) -> list[VisualClosure]`. Each closure records last observed open time, first confirmed closed time, geometry score and source-frame index.

- [ ] Write failing tests using procedurally rendered hinged, striped slates and negative scenes. Test rational/nonzero/VFR timing through actual encoded media.
- [ ] Implement source-PTS decoding with bounded frame dimensions/memory and explicit resource errors; never derive time from frame count.
- [ ] Implement board/stripe/bar geometry and conservative temporal tracking with continuity checks and two closed-frame confirmation.
- [ ] Run all tests; commit when positive and negative cases pass.

### Task 3: CLI, benchmark and reproducible fixtures

**Files:** `slate.py`; update `manifest.py`, `runner.py`, `cli.py`, `pyproject.toml`, README, evaluation docs, CI; `tests/test_slate_integration.py`.

**Interfaces:** Extend `AnalysisInput` with optional `slate_pairs`, preserving existing constructors. Add `analyze_slate(inputs)` returning predictions plus pair evidence. `run_benchmark(..., method='baseline')` supports `method='slate'`; `visualsync slate VIDEO WAV`, `fixture --slate`, and `benchmark --method slate`.

- [ ] Write failing integration tests for end-to-end positive/negative offsets, ambiguous impulses persisted without predictions, no manually supplied closure timestamp, unchanged hashes, and old CLI compatibility.
- [ ] Implement mode-specific benchmark/report metadata, serialized evidence, optional extras with actionable missing-dependency errors, and synthetic slate fixture corpus.
- [ ] Document detector assumptions, full-scan cost, no real-footage validation, optional OCR deferral, and no calibrated confidence.
- [ ] Run full suite, package install and CLI smoke checks, fresh independent review, and fix important findings with RED→GREEN tests.
- [ ] Publish the feature branch and reviewable PR; verify CI. Do not merge into existing main without a merge request from the user.
