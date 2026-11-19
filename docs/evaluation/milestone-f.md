# Milestone F — performance engineering

Started November 18; final verification November 19, 2026. Implementation on `codex/milestone-f`, stacked on E.

The profiling, bounded preprocessing, cache reuse and retrieval improvements are implemented. **The full Milestone F exit gate is not met:** the required representative B1–B5 datasets and target M1/8-GB reference machine are not available. No 600-second qualification or production accuracy claim is made.

## What changed

- `visualsync profile` produces three fresh-process cold runs, one cache-seeding run and one separate warm run. Each has its own SQLite database, JSON accuracy report, cProfile file, call timing summary and process resource counters. The manifest identity is pinned across workers; summaries require matching model identity, complete extraction, zero cold cache hits and full warm cache reuse. Failed or inconsistent measurements retain diagnostics, return failure and stay out of valid timing lists. Existing output directories are refused.
- Batch reports include per-asset feature time, stage time, descriptor/load counts and cache hits. Final timing and accuracy fields now survive reopening the SQLite project.
- Audio MFCC preprocessing uses bounded blocks with original global pre-emphasis, frame alignment and final padding. Numerical parity is tested against the upstream whole-signal recipe. VAD, source offsets and thresholds are unchanged.
- Retrieval prepares each asset's descriptors once, keeps only compact visual descriptors and one audio descriptor in memory, and eliminates only offsets with no possible overlap. Candidate ties, coverage and final assignment remain unchanged. Valid feature-cache files are reused directly without a redundant compressed temporary copy; corrupt caches still fail safely.
- An optional inference evaluation tool compares CPU thread counts and attempts Core ML conversion on actual preprocessed media batches. It cannot switch the production backend.

## Measured results

Host: Apple M2 Pro, 16 GiB RAM, macOS 26.6.2; Python 3.13, PyTorch 2.15.0, NumPy 2.5.5. This is **not** the M1/8-GB target. Measurements ran sequentially, but thermal state and background activity were not controlled. All numbers are engineering observations, not release benchmarks.

| Workload | E baseline | F | Meaning |
|---|---:|---:|---|
| 180-second synthetic audio preprocessing | 0.425 s / 397 MB peak RSS | 0.222 s / 97 MB | Same 4,495 windows; roughly 75% less peak process memory |
| 1,800-second synthetic audio preprocessing | Not run | 1.585 s / 148 MB | 44,995 windows; bounded MFCC scratch, no inference in this check |
| 20×20 candidate retrieval, 120-second synthetic features | 3.962 s | 1.965 s | All 400 score/offset/coverage results exactly equal |
| Demo cold analysis, three runs, slate enabled | 7.868 / 7.362 / 7.498 s | 8.953 / 8.377 / 8.028 s | No demonstrated end-to-end speedup on this short demo |
| Demo warm-cache analysis | 2.050 s | 2.050 s | Five validated feature-cache hits |

RSS means process lifetime high-water memory; synthetic audio generation is also included. It does not measure aggregate concurrent process-tree memory. Profiling reports largest reaped child RSS and child CPU time separately. GPU utilization, system swap, thermal state and disk throughput are explicitly unmeasured. cProfile overhead is included. Cold feature analysis does not clear the OS filesystem cache. Export time is excluded.

The demo has two videos and three WAVs, including black-picture, silent and reversed-audio distractors. Both versions propose the same true pair at `-4/25` seconds, leave distractors unmatched and have the same 40 ms labeled timing error. All five before/after runs preserve predictions, accuracy metrics and best-candidate distances. This is a tiny existing upstream demo derivative, not independent production validation. After the review fixes, a fresh validated profile recorded cold runs of 8.269 / 7.512 / 7.450 seconds and a 2.113-second warm run. All five preserved the complete E retrieval scores, pair evidence including alternatives, predictions and accuracy metrics. Raw machine-readable measurements are in [milestone-f-results.json](milestone-f-results.json).

## Apple Silicon inference decision

Four CPU threads remain the default. A real batch of eight visual windows took 57.69 ms at four threads versus 62.17 ms at eight; the 32-window audio batch took 60.47 ms versus 57.62 ms. Outputs were exactly equal across 1/2/4/8 threads on these inputs. The tradeoff does not justify a default change or new user setting.

Core ML Tools 9.0 conversion failed for both branches at the Torch `int` operation with `TypeError: only 0-dimensional arrays can be converted to Python scalars`. Its log warns that PyTorch 2.15.0 is untested (latest tested version reported as 2.7.0). Therefore no Core ML runtime speed or numerical parity result is available, and CPU remains the production backend. This is a toolchain compatibility result, not proof that the network cannot run on Apple accelerators. Core ML dependencies were installed only in a temporary evaluation directory, not the app environment.

Conversion follows Apple's [ML Program conversion API](https://apple.github.io/coremltools/docs-guides/source/convert-to-ml-program.html), with explicit FLOAT32 precision, macOS 13 target and `ComputeUnit.ALL`. Future work can evaluate a compatible isolated toolchain and full-pipeline accuracy before adopting an accelerator.

## Reproduce

Install the existing speech dependencies and verified local models first. Use your normal labeled manifest; analysis never receives its truth labels.

```sh
visualsync profile datasets/pilot/manifest.json --models models/speech-v1 \
  --output benchmarks/reports/pilot-profile --with-slate
```

The output directory must be new. `1-cold` through `3-cold` each disable reusable features; `4-seed` fills a new cache and `5-warm` reuses it. Whole-worker elapsed time includes process startup; `analysis_seconds` uses the disclosed batch timing envelope. Read `summary.json`, each `report.json` and `measurement.json`; inspect `.prof` files with Python's `pstats`. Failed runs stop the sequence and preserve logs. Local file paths may appear in profiles, so review artifacts before sharing.

Synthetic developer checks (these do not need production footage):

```sh
python scripts/benchmark-feature-scaling.py audio-old 180
python scripts/benchmark-feature-scaling.py audio-new 180
python scripts/benchmark-feature-scaling.py audio-new 1800
python scripts/benchmark-feature-scaling.py retrieval 120
```

CPU inference experiment, using a new output directory and visible-face/voiced-audio media:

```sh
python -m visualsync.inference_profile --models models/speech-v1 \
  --video /path/to/video.mov --audio /path/to/audio.wav \
  --output benchmarks/reports/inference
```

Add `--coreml` only in a separately prepared environment with Core ML Tools installed. This explicitly requested developer experiment never downloads models, changes the production backend or treats one-batch parity as production qualification.

## Acceptance still required

Run the full reference corpus suite with verified source labels and checksums, three qualifying cold B1 runs, target hardware, recorded power/storage/thermal conditions, system memory/swap/GPU/disk telemetry and all accuracy/coverage gates. Do not extrapolate these small or synthetic measurements to an hour of production footage. Fine-tuning and public-release packaging remain separate milestones.
