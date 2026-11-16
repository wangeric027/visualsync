# Milestone B — experimental SlateSync

This milestone implements visual closure discovery, PCM transient detection, and candidate offsets for a caller-supplied video/WAV relationship. It does not implement unknown-file matching. No real production pair was available during implementation; all reported accuracy is synthetic validation. The release target and confidence thresholds remain unvalidated.

## Detection and timing

The geometric detector searches each downscaled grayscale frame for a bright rectangular body, alternating high-contrast fixed-bar stripes, and a hinged moving bar with matching stripes. It requires at least three consistent open observations, two significant decreases in opening angle, and two closed observations, checking board overlap, angle continuity, and timestamp gaps. It declines multiple plausible boards in one frame; a normalized ROI can restrict the view. It supports horizontal left/right hinges. It does not handle arbitrary perspective, rotated boards, very small slates, or all clapper designs.

The current prototype decodes the full clip at native temporal spacing, bounding the longest image dimension to 640 pixels. It does not assume a frame rate or silently limit analysis to the beginning. Each frame retains its exact PTS/timebase; time zero is the first decoded presentation timestamp. A 300,000-frame or 300-second scan limit produces an explicit error, not partial successful results. This full scan is not the eventual sparse/coarse-to-fine optimization and has not met the 60-minute/600-second benchmark.

The last observed open frame and first confirmed closed frame bracket closure. A detector tolerance can call a nearly closed bar closed, so this is an **observational interval, not a calibrated confidence interval**. Synthetic regression tests cover variable frame spacing, shifted PTS, mirrored/translated/scaled/softened slates, static slates, unstriped rectangles, disappearance, and an abrupt angle-jump cut. Passing these cases does not establish rejection of every edit or unrelated object in real footage.

The audio detector reads integer PCM16/24/32 WAV in bounded chunks, analyzes a caller-selected channel, and records the first threshold-crossing sample. It uses 1 ms blocks, adaptive noise estimates, a minimum peak threshold of 0.06 full scale, a 5 ms quiet tail, and an 80 ms maximum transient duration. Events have a 50 ms refractory interval. Silence and sustained tones are rejected. A short event reaching EOF without its quiet tail is retained with `complete: false`; this incomplete evidence blocks a unique proposal rather than making an earlier clap falsely unique. The rules are experimental: speech consonants, handling noise, echoes, and clipped signals may produce plausible events. RF64, float WAV and WAVE_FORMAT_EXTENSIBLE support is not promised by this Python-wave-based detector; unsupported formats fail explicitly. Metadata import remains separate.

## Evidence and ambiguity

For each visual/audio combination:

```
lower = audio_onset - first_closed - one_audio_sample
upper = audio_onset - last_open + one_audio_sample
offset = (lower + upper) / 2
```

The source relationship follows `audio_source_time = video_source_time + offset`. Audio threshold latency, geometric detector error, and physical sound propagation are not calibrated into these bounds; they must not be interpreted as an accuracy guarantee.

One candidate with interval width at most 200 ms and complete audio-event evidence is proposed for review. Multiple alternatives or a wider interval remain ambiguous. Missing visual/audio evidence remains unmatched with a detection-limitation warning. No highest-amplitude rule silently chooses among competing claps. Explicit resource limits are 64 visual closures, 512 audio transients and 1,024 candidate combinations; exceeding them fails instead of pruning unseen evidence.

Every result carries `confidence: uncalibrated`. Proposed matches are not approved or exported. This implementation does not correct drift or infer file identity from clap similarity. Optional slate OCR and announcement recognition are deferred.

## Manifest and reporting

Manifest schema 1 gains optional `slate_pairs` entries:

```json
{
  "video_id": "take-video",
  "audio_id": "take-audio",
  "channel": 1,
  "roi": [0.0, 0.0, 1.0, 1.0]
}
```

`channel` defaults to 0; `roi` is optional. Pair relationships must be one-to-one and reference correctly typed assets. `--method slate` requires explicit `slate_pairs` and ignores manual baseline `anchors`. Ground-truth offsets are evaluated only after analysis and are never passed to either detector. The old baseline mode and manifest remain supported.

Benchmark reports and SQLite review results retain `pair_evidence`, including closure brackets, source frame indices, analysis-space boxes, sample indices, channels, candidate offset bounds, scores, warnings and proposed/ambiguous/unmatched statuses. Boxes use pixels in the downscaled, optionally cropped analysis image, not original source pixels. Ambiguous pairs create no single `Prediction`, so coverage and recall disclose abstention.

## Native libraries, resource use and installation

Install with `python -m pip install ".[slate]"`. The base package still works without optional CV dependencies; SlateSync requests give an actionable install error. Initial package installation may access the package registry; analysis does not download models or use the network.

OpenCV and PyAV macOS wheels bundle incompatible copies of FFmpeg's Objective-C device classes. PyAV therefore runs in a private Python decoder process; OpenCV stays in the parent. The worker transmits bounded grayscale frames plus exact timestamp metadata over a pipe. Deadlines, malformed-frame checks and worker termination prevent a failed scan from becoming a successful partial report. Process startup, imports, decoding and IPC are included in the `slate_sync` benchmark stage. Parent RSS excludes decoder-worker memory, as the report's memory scope states.

FFmpeg/FFprobe source validation and source hashes remain in the analysis envelope. Source media and reports are never overwritten. Review/report serialization follows Milestone A's timing contract.

Reference APIs: [OpenCV Hough line transform](https://docs.opencv.org/4.x/d9/db0/tutorial_hough_lines.html), [PyAV timing](https://pyav.org/docs/stable/api/time.html), [FFprobe](https://ffmpeg.org/ffprobe.html).
