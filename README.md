# VisualSync

Offline synchronization of silent film footage with separately recorded production audio, targeting macOS on Apple Silicon.

**Status: Milestone A — Python core and headless benchmark harness.** This is an early developer foundation, not a finished desktop application. Automatic slate detection, speech models, batch retrieval, the React/Tauri UI, and approved stream-copy export are planned later.

## Quick start

Requires Python 3.11+ and `ffmpeg` / `ffprobe` on PATH. On macOS, install FFmpeg with `brew install ffmpeg`.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
visualsync fixture benchmarks/generated/smoke
visualsync benchmark benchmarks/generated/smoke/manifest.json \
  --database benchmarks/generated/project.sqlite3 \
  --report benchmarks/reports/smoke.json
```

Use a new fixture directory and report filename for each independent run. Existing reports and fixture directories are never overwritten. Python runtime dependencies are standard-library only; installing the build backend may require network access during setup. Analysis itself performs no network requests or model downloads.

The fixture creates silent FFV1 video with a visible flash, stereo PCM16 WAV files with impulses, two known pairs with offsets **+250 ms** and **−250 ms**, and unrelated video/audio assets. The baseline receives the known pair identities and manually supplied visual timestamps; it detects a uniquely dominant WAV peak in a selected channel. It abstains on silence and ambiguous peaks. This tests the measurement plumbing, **not automatic file matching or production slate/speech synchronization**.

```sh
visualsync import /absolute/path/take.mov --kind video --database project.sqlite3
visualsync import /absolute/path/sound.wav --kind audio --database project.sqlite3
visualsync assets --database project.sqlite3
python -m unittest discover -s tests -v
```

The import database's parent folder must exist. Media is probed read-only, SHA-256 fingerprinted, and registered transactionally. Reimporting a path retains its asset ID; changed content increments its revision. Complete FFprobe stream metadata preserves timebases, stream starts, codec, sample format, sample rate, and channel information. Timing helpers use rational arithmetic and source PTS, not nominal frame-rate calculations.

## Benchmark output

Reports contain stage wall times, throughput, environment/tool versions, source fingerprints, predicted offsets, proposed review status, explicit unmatched files, pairing precision/recall, coverage, and correct-pair timing errors. Empty denominators are `null`. No confidence calibration is claimed. Every report is marked ineligible for release performance qualification.

The analysis timer includes probing, indexing, baseline processing, source verification, and persistence of review results. Preflight checksum verification, environment collection, label-based evaluation, and report serialization sit outside that interval and are disclosed. The OS disk cache is uncontrolled; feature caching is not implemented. See [evaluation protocol](docs/evaluation/milestone-a.md).

## Layout and next steps

- `packages/sync-core/src/visualsync/`: media, storage, timing, baseline, evaluator, runner, CLI.
- `tests/`: unit tests and real-FFmpeg integration tests.
- `benchmarks/`: fixture/manifest and report locations (generated media and reports are ignored).
- `docs/architecture/visualsync-v0.5.md`: approved product design.
- `docs/superpowers/plans/2026-11-16-milestone-a.md`: implementation plan.

Next: **Milestone B — visual slate detection and measured closure-time estimation**, replacing supplied visual anchors while preserving the benchmark interface. The 60-minute/600-second target remains unverified. No GUI, pretrained model, export operation, or approval bypass is included here.

## Licensing

The intended open-source license is MIT or Apache-2.0, pending selection and dependency/model review. No license grant is made yet. FFmpeg is an external development dependency; no FFmpeg binaries, model weights, production media, or third-party datasets are distributed in this repository. Synthetic fixtures are generated locally from project code.
