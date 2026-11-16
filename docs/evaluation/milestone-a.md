# Milestone A evaluation contract

The benchmark harness measures a deliberately limited known-pair implementation. It is not B1 and cannot establish the product's runtime, retrieval, confidence, or synchronization acceptance targets.

## Manifest version 1

JSON fields:

- `schema_version`: integer `1`.
- `name`: nonempty corpus identifier.
- `assets`: nonempty list of unique `{id, kind, path, sha256}` entries; `kind` is `video` or `audio`, paths resolve relative to the manifest, SHA-256 is 64 lowercase hexadecimal digits. Duplicate resolved paths are rejected.
- `anchors`: optional list of `{video_id, audio_id, video_time, channel}`; channel is a zero-based analysis channel (default 0). Time is nonnegative source-relative elapsed seconds, as an exact rational string such as `"1/2"`, decimal string, or finite JSON number. Pair IDs are supplied baseline inputs, not retrieved predictions.
- `ground_truth`: required list of `{video_id, audio_id, offset}`. Offset obeys `audio_source_time = video_source_time + offset`, in seconds. Assets absent from the truth pairs are truly unmatched. Labels must be independently verified.

Both anchors and labels enforce one-to-one relationships independently. The baseline receives only `AnalysisInput(assets, anchors)`; it cannot read ground truth through its interface. The fixture generator knows the mathematical construction and writes those independent expected offsets. Future model adapters must preserve label separation.

Source-relative elapsed times use zero at the first presentation/sample position. Imported raw PTS/start metadata remains available. Source duration prefers primary-stream duration ticks or duration; FFmpeg Matroska end-time tags are normalized against stream start. Unknown nonzero-start duration conventions are rejected rather than guessed. The basic fixture uses zero-start sources; regression tests generate shifted sources.

`visualsync fixture NEW_DIRECTORY` is the executable schema example. Generated video/container bytes may differ across FFmpeg versions; each generated manifest captures its exact files. Reuse immutable generated files and their manifest for comparable repeat measurements and record the tool versions.

## Baseline limits

The versioned `manual-anchor-pcm16-peak-v1` baseline scans uncompressed PCM16 WAV in bounded chunks, selects the strongest sample in one channel, requires amplitude at least 8192/32768, and abstains if another sample at least 90% as strong occurs more than 50 ms away. These are fixture-oriented rules, not calibrated clap detection. PCM24/float and other analysis formats fail explicitly; media import still records their original metadata. Source channels are never rewritten.

## Timing and persistence

1. Load and validate the manifest; verify every source checksum and record tool/environment information outside the analysis timer.
2. Start a monotonic timer before opening the project database and registering the run.
3. Import/probe/hash all assets (including unmatched assets), validate visual anchor bounds, run baseline analysis, reverify source integrity, and persist proposed results and unmatched files.
4. Stop the timer after closing the database. Stage measurements are sequential; database setup and orchestration overhead account for the difference between their sum and total time.
5. Evaluate predictions against labels and atomically write a new JSON report without replacing existing files.

Failed processing runs are marked failed with an error. A process killed abruptly may leave a `running` record; crash recovery/resume of jobs is a later milestone. Asset metadata and completed review results survive reopening. There is no feature cache. Preflight hashing warms filesystem caches, so reports explicitly mark OS cache state uncontrolled. These runs are **not official cold-cache release measurements**.

## Metrics

- Pair precision: correct proposed relationships / proposed relationships.
- Pair recall: correct proposed relationships / all ground-truth relationships.
- Video/audio coverage: assigned assets / assets of that kind.
- Timing metrics: computed only for correctly paired predictions, including the exact inclusive 100 ms boundary; median and nearest-rank p95 reported in milliseconds.
- Unmatched false-match rates: truly unmatched assets incorrectly assigned / truly unmatched assets.
- Unmatched false-rejection rates: matchable assets left unmatched / matchable assets. Wrong assignments are captured separately by pairing precision and recall.
- Uncalibrated predictions never count as calibrated high-confidence results; that precision is `null`.

All-zero predictions therefore have zero recall/coverage when eligible assets exist, not perfect accuracy. Report pairing and timing metrics together: timing success on one correct prediction cannot hide many failed pairings.

The recorded memory measure is the Python process's lifetime peak RSS. It excludes FFmpeg/FFprobe child memory and does not represent Apple unified-memory pressure or full-run system peak. Hardware/model/OS/tool details are recorded when available; power state and storage device require manual recording before official benchmarks. No claim is made that system-level profiling or B1–B6 qualification is implemented.

## Import integrity and cost

Import validates RIFF/WAVE chunk extents and performs a complete FFprobe packet scan with output discarded. Error diagnostics reject the asset even if FFprobe exits successfully. This catches truncated WAV and MKV containers without retaining decoded media or packet lists in memory. It is a container-integrity check, not exhaustive decode validation of every encoded frame. RF64 and other non-RIFF formats rely on FFprobe. Each probe/validation subprocess has a 60-second timeout and fails explicitly on timeout.

The extra scan and full SHA-256 reads prioritize correctness in Milestone A and count inside probing/indexing time. Large-project performance is not yet optimized. See the [FFprobe packet inspection documentation](https://ffmpeg.org/ffprobe.html) for the underlying validation interface.
