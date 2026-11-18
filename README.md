# VisualSync

Offline synchronization of silent film footage with separately recorded production audio, targeting macOS on Apple Silicon.

**Status: Milestone E — desktop review and verified export.** The React/Tauri app supports folder import, offline batch analysis, synchronized previews, manual adjustments, saved approvals, and stream-copy MOV/MKV exports with exact PCM validation. Matching remains experimental; representative production accuracy is unvalidated. See the [desktop guide](docs/evaluation/milestone-e.md) for use, building, and current limits.

## Quick start

Requires Python 3.11+ and `ffmpeg` / `ffprobe` on PATH. On macOS, install FFmpeg with `brew install ffmpeg`.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[slate]"
visualsync fixture benchmarks/generated/smoke
visualsync benchmark benchmarks/generated/smoke/manifest.json \
  --database benchmarks/generated/project.sqlite3 \
  --report benchmarks/reports/smoke.json
```

Use a new fixture directory and report filename for each independent run. Existing reports and fixture directories are never overwritten. The baseline core uses the standard library; the optional `slate` extra adds NumPy, OpenCV and PyAV; installing the build backend may require network access during setup. Analysis itself performs no network requests or model downloads.

The fixture creates silent FFV1 video with a visible flash, stereo PCM16 WAV files with impulses, two known pairs with offsets **+250 ms** and **−250 ms**, and unrelated video/audio assets. The baseline receives the known pair identities and manually supplied visual timestamps; it detects a uniquely dominant WAV peak in a selected channel. It abstains on silence and ambiguous peaks. This tests the measurement plumbing, **not automatic file matching or production slate/speech synchronization**.

```sh
visualsync import /absolute/path/take.mov --kind video --database project.sqlite3
visualsync import /absolute/path/sound.wav --kind audio --database project.sqlite3
visualsync assets --database project.sqlite3
python -m unittest discover -s tests -v
```

The import database's parent folder must exist. Media is probed read-only, SHA-256 fingerprinted, and registered transactionally. Reimporting a path retains its asset ID; changed content increments its revision. Complete FFprobe stream metadata preserves timebases, stream starts, codec, sample format, sample rate, and channel information. Timing helpers use rational arithmetic and source PTS, not nominal frame-rate calculations.

## Slate synchronization

```sh
visualsync slate /absolute/path/take.mov /absolute/path/sound.wav \
  --channel 1 --report slate-review.json

visualsync fixture --slate benchmarks/generated/slates
visualsync benchmark benchmarks/generated/slates/manifest.json --method slate \
  --database benchmarks/generated/slates.sqlite3 \
  --report benchmarks/reports/slates.json
```

Channels are zero-based. The default is channel 0. Optional `--roi X Y WIDTH HEIGHT` restricts detection to normalized image coordinates (all within 0–1); full-frame discovery is the default. The detector scans the full clip, using each decoded frame's source PTS, and finds a tracked striped bar closing above a white slate body. No visual closure timestamp is supplied. Video scratch audio is never used.

A unique observed closure/transient combination produces an **uncalibrated proposal**, with rational lower/upper offset bounds and an estimated midpoint. Competing clap or visual events remain **ambiguous**, with all alternatives retained; missing evidence stays **unmatched**. Every proposal requires human review. This command never exports media or establishes which WAV belongs to an unknown video.

The generated slate corpus contains +250 ms / −250 ms known relationships and an intentionally ambiguous two-clap example. It validates the implementation, not real-world accuracy. The detector assumes an upright, sufficiently large, high-contrast hinged slate. Motion blur, perspective, difficult lighting, fast closure, and occlusion can make it abstain or misidentify geometry. OCR and spoken scene/take recognition are not implemented. See the [SlateSync evaluation contract](docs/evaluation/milestone-b.md) for exact bounds and limitations.

## SpeechSync (Milestone C)

```sh
python -m pip install -e ".[speech]"
visualsync models install models/speech-v1
visualsync speech /absolute/path/take.mov /absolute/path/sound.wav \
  --models models/speech-v1 --channel 0 --max-offset 30 \
  --report speech-review.json
```

Model installation explicitly downloads approximately 53 MB. Analysis then runs offline on CPU, uses only picture frames plus the separate WAV, and never reads camera audio. The prototype needs one clear visible face at a time and several seconds of usable speech. It retains weak/contradictory alternatives for review; no calibration or production accuracy is claimed.

Use `--cache datasets/pilot/features` for optional reusable features. Benchmark with `--method speech --models models/speech-v1` and explicit `speech_pairs` in the manifest; benchmarks always perform cold feature extraction. The search range defaults to ±30 seconds, configurable up to ±300; each input is limited to 30 minutes. See the [SpeechSync evaluation contract](docs/evaluation/milestone-c.md) for formats, exact behavior, provenance and limitations.

## Unordered folder matching (Milestone D)

No pair mapping or matching filenames is required:

```sh
visualsync match --videos datasets/pilot/video --audio datasets/pilot/audio \
  --models models/speech-v1 --database datasets/pilot/project.sqlite3 \
  --report datasets/pilot/matches-001.json
```

Use the speech dependencies/model setup above. Optional `--cache datasets/pilot/features` reuses neural features; `--with-slate` adds timing corroboration. Repeated takes, weak evidence and missing counterparts remain unmatched. Unreadable sources produce a partial report and suppress new proposals. The JSON identifies each asset, alternatives and rejection reasons.

Review a proposal, then record an explicit `visualsync decide --database ... --run-id ... --video ... --audio ... --status approved` or `rejected` decision. Approvals bind source content and persist across runs; no media is exported. See [batch usage, limits and benchmarking](docs/evaluation/milestone-d.md).

## Benchmark output

Reports contain stage wall times, throughput, environment/tool versions, source fingerprints, predicted offsets, proposed review status, explicit unmatched files, pairing precision/recall, coverage, and correct-pair timing errors. Empty denominators are `null`. No confidence calibration is claimed. Every report is marked ineligible for release performance qualification.

The analysis timer includes probing, indexing, baseline processing, source verification, and persistence of review results. Preflight checksum verification, environment collection, label-based evaluation, and report serialization sit outside that interval and are disclosed. The OS disk cache is uncontrolled; feature caching is not implemented. See [evaluation protocol](docs/evaluation/milestone-a.md).

## Layout and next steps

- `packages/sync-core/src/visualsync/`: media, storage, timing, baseline, evaluator, runner, CLI.
- `tests/`: unit tests and real-FFmpeg integration tests.
- `benchmarks/`: fixture/manifest and report locations (generated media and reports are ignored).
- `docs/architecture/visualsync-v0.5.md`: approved product design.
- `docs/superpowers/plans/2026-11-16-milestone-a.md`: implementation plan.

Next: validate SlateSync against real production footage, then **Milestone C — slate-free speech synchronization**. The 60-minute/600-second target remains unverified. No GUI, pretrained model, export operation, or approval bypass is included here.

## Licensing

The intended open-source license is MIT or Apache-2.0, pending selection and dependency/model review. No license grant is made yet. FFmpeg is an external development dependency; no FFmpeg binaries, model weights, production media, or third-party datasets are distributed in this repository. Synthetic fixtures are generated locally from project code.
