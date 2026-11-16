# Milestone C — SpeechSync Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax for tracking.

**Goal:** Align a supplied silent video/external WAV pair using pretrained audiovisual speech features and retain rejection evidence.

**Architecture:** Local YuNet face detection and conservative track continuity feed SyncNet v2 face/mouth-context crops at 25 Hz. WebRTC VAD selects external-audio speech; compatible MFCC and visual encoders generate timestamped features. Coarse-to-fine Euclidean-distance search verifies agreement across independent intervals. CLI and benchmark persist alternatives, fingerprints and configuration.

**Tech Stack:** Python 3.11+, NumPy, OpenCV/PyAV, PyTorch CPU, SciPy, python_speech_features, webrtcvad-wheels.

**Spec:** docs/architecture/visualsync-v0.5.md, Milestone C. Existing architecture and explicit request authorize implementation; continue inline as in B.

## Global constraints
- No video audio decoding, network calls during analysis, source mutation or export.
- audio_source_time = video_source_time + offset; native PTS retained when resampling for 25 Hz model.
- Known pair only. No unknown-file assignment, drift correction or GUI.
- Pretrained models external to Git; strict state-dict and SHA-256 validation, no arbitrary checkpoint code execution.
- Thresholds are provisional, confidence uncalibrated; representative production exit gate requires real footage.

## Implementation choices and alternatives
SyncNet is a directly trained paired-encoder synchronization baseline. AV-HuBERT would require a new alignment head and larger runtime; Synchformer adds full-scene event scope. Choose SyncNet v2 for this experimental baseline, YuNet for a small local face detector, WebRTC VAD for speech gating. CPU is the reproducible default; MPS optimization is deferred. YuNet crops differ from upstream S3FD and must be disclosed. Preserve whole face/mouth context expected by SyncNet rather than substituting incompatible tight mouth-only crops. Conservative single unambiguous visible face per frame; break tracks on gaps/cuts. Limit inputs explicitly to 30 minutes and search to caller-selected bounds (default ±30 s, max ±300 s). Store features in a local optional cache keyed by media hash, checkpoint hashes and preprocessing version, with validation on load; cold benchmark ignores reusable cache.

## Review focus
- Signed offsets, unequal durations, shifted/VFR PTS and holes cannot create fabricated overlap.
- Repeated speech, contradictory windows, static faces and no speech must abstain.
- Missing/corrupt/wrong checkpoint and stale/corrupt cache must fail safely.
- Multiple faces/cuts cannot silently combine identities into a track.
- Benchmark truth isolated; reports preserve alternatives and source files, including failures.

### Task 1: Timestamped evidence and alignment
**Files:** speech_alignment.py, tests/test_speech_alignment.py.
**Interface:** FeatureSequence(times, values, groups, quality, signature); align_speech(visual,audio,max_offset=30) -> JSON-safe evidence.
- [x] RED tests: positive/negative shifts, long offsets, unequal extents, periodic ties, inconsistent windows, weak/empty evidence, invalid timestamps/configuration.
- [x] Implement 200 ms coarse search, retain/refine separated minima at 40 ms, minimum three independent 1 s intervals, distance/margin/agreement gates; preserve alternatives and boundary warnings.
- [x] GREEN full suite; commit.

### Task 2: Local pretrained feature extraction
**Files:** speech_models.py, _syncnet.py, speech_features.py, speech_video.py; extend decoder color support; tests/test_speech_features.py.
**Interfaces:** ModelBundle(directory) verifies local files; SyncNetEncoder audio/visual batch methods; extract_features(video,audio,channel,bundle,cache=None) returns FeatureSequences + provenance.
- [x] RED tests: model integrity/missing files, native timestamp sampling/gap break, tracking ambiguity, silence/channel/resampling, strict incompatible embeddings/cache rejection.
- [x] Implement verified explicit model setup, attributed MIT model definition, YuNet tracking/crops, separate video decoder, 16 kHz audio/VAD/MFCC, bounded inference and feature persistence.
- [x] Run genuine pretrained inference using upstream example locally without redistributing media/weights; separate upstream sanity from user-footage validation.
- [x] GREEN full suite; commit.

### Task 3: CLI, benchmark and documentation
**Files:** speech.py; manifest.py, runner.py, cli.py, pyproject.toml, CI, README, evaluation/licensing docs; tests/test_speech_integration.py.
**Interfaces:** speech_pairs entries video_id/audio_id/channel; visualsync speech VIDEO WAV --models DIR; benchmark --method speech --models DIR; explicit setup command for model files.
- [x] RED integration: missing config, one-to-one manifest validation, source/report guards, persisted evidence, label isolation; actual pretrained opt-in end-to-end validation.
- [x] Implement CLI, optional dependencies and version 0.3.0a1; retain baseline/slate compatibility.
- [x] Validate installed wheel, Python 3.11/3.13 suite and known-shift real-model smoke; document exact results and unfulfilled representative-footage exit gate.
- [x] Fresh independent whole-branch review and one TDD fix pass.
- Publication and CI outcome are tracked in the pull request and execution ledger; do not merge main.
