# Milestone C — experimental SpeechSync

SpeechSync aligns a **known** video/external-WAV pair from visible dialogue. It never decodes the video's audio. Unknown-file retrieval and assignment remain Milestone D; GUI and export remain Milestone E. Every proposal needs human review. The representative-production-footage exit gate is **not met** by a demo or synthetic feature tests.

## Installation and use

```sh
python -m pip install -e ".[speech]"
visualsync models install models/speech-v1
visualsync models verify models/speech-v1
visualsync speech datasets/pilot/video/take.mov datasets/pilot/audio/take.wav \
  --models models/speech-v1 --channel 0 --max-offset 30 \
  --report benchmarks/reports/speech-take.json
```

Only `models install` downloads files. It retrieves SyncNet v2 and YuNet from upstream HTTPS locations, verifies pinned SHA-256 checksums and refuses to replace mismatched existing files. Models are approximately 53 MB total and excluded from Git. Model loading is local, CPU-only, uses PyTorch `weights_only=True` and requires a complete matching state dictionary. See the [model provenance and licensing record](../licensing/speech-models.md).

`--max-offset` searches symmetrically in seconds (default ±30; maximum ±300). Positive offsets mean the same event is later in the WAV: `audio_source_time = video_source_time + offset`. Zero is the first decoded video PTS / first WAV sample, not container creation time or camera timecode. Different durations and negative offsets are supported.

Input WAVs must be integer PCM16/24/32, up to 192 kHz; channels are zero-based. Float WAV, RF64 and WAVE_FORMAT_EXTENSIBLE are not guaranteed. Each input is explicitly limited to 1800 seconds, video to 300,000 decoded frames and the decoder session to 7200 seconds. Unsupported inputs fail explicitly rather than producing truncated successful results. These development limits do not establish the release performance target.

## Feature extraction

The decoder subprocess emits BGR frames with exact native presentation timestamps, longest dimension 640 pixels. Only video is decoded. Nearest source frames are sampled on the model's 25 Hz grid; gaps over 80 ms are not filled. Metadata records original source PTS for visual feature window starts and the mapping of audio feature starts to original WAV samples.

YuNet detects faces on each sampled frame. The prototype accepts exactly one sufficiently large detected face, breaks tracks on missing/ambiguous detections, displaced boxes, timestamp gaps a large whole-frame appearance change, normalized landmark jumps or face-region appearance discontinuities, and never combines a five-frame model window across a track boundary. This is conservative continuity tracking, not identity recognition or a guarantee against every cut.

The visual input is 224×224 BGR **whole-face/mouth context**, matching the SyncNet architecture's input convention. A tight mouth-only crop would be incompatible with these pretrained weights. YuNet replaces upstream S3FD and the boxes are not identically smoothed; this preprocessing difference must be evaluated on representative footage. A simple lower-face motion gate excludes static windows but is not a trained visible-speech classifier. Pose, occlusion, camera motion and multiple people can cause abstention or incorrect evidence.

The selected external WAV channel is resampled to 16 kHz integer PCM with FFmpeg. WebRTC VAD mode 2 finds 30 ms speech frames with 100 ms context; SyncNet uses the upstream 13-coefficient MFCC recipe and 20-column audio / five-frame visual windows. Encoders come from one verified SyncNet checkpoint and share a configuration signature including preprocessing, model hashes and dependency versions. Inference batches are bounded (8 visual, 32 audio). Videos and audio are scanned fully within explicit resource limits; embeddings and audio arrays remain bounded by the 30-minute cap.

## Search, evidence and rejection

Search selects up to 12 nonoverlapping one-second visual intervals spread across the take. Intervals must be continuous within one face track and pass the motion gate. Five-feature averages support a 200 ms coarse search, then separated global and individual-interval minima are refined on a 40 ms grid. This is heuristic candidate pruning, not exhaustive full-resolution search; narrow or unusual feature peaks may be missed.

Candidates need at least three independent intervals and at least 60% of eligible selected visual intervals with complete overlapping speech. Acceptance provisionally requires mean Euclidean distance ≤12, contrast against the coarse-grid baseline ≥1.5, a separated-candidate margin ≥0.5, and local best-offset agreement within 80 ms for ≥75% of supported intervals. A peak at the search boundary is rejected for review. Unsupported intervals reduce coverage; they are not counted as contradictory votes. Repeated speech, conflicting interval votes and weak evidence remain ambiguous; insufficient usable evidence remains unmatched.

These thresholds are **uncalibrated engineering defaults**, not probabilities or accuracy guarantees. Reports retain alternative offsets, raw distances, contrast, margin, per-interval votes, speech intervals, source timestamps, coverage, track/motion extraction counts, model hashes, selected channel and warnings. The 40 ms grid describes search resolution, not a calibrated error bound. No automatic drift correction is applied.

## Local features and benchmarks

Optional `--cache DIRECTORY` persists compressed features and metadata. Keys include source SHA-256, channel, preprocessing, checkpoint hashes and dependency versions. Loading refuses mismatched metadata, nonfinite features, incompatible signatures or corrupted content. Cache writes are atomic and never replace existing files. Remove an invalid cache entry explicitly to regenerate it. Cache files contain derived speech features and source timing; keep them with the private project data.

Benchmark mode uses **no reusable feature cache**. It includes model validation/loading, decoding, extraction, search and evidence persistence in `speech_sync`; `probe_and_index`, source re-verification and persistence remain timed separately. Parent RSS excludes decoder memory and is not whole-system peak memory.

Schema 1 adds `speech_pairs` alongside existing `assets` and independently verified `ground_truth`:

```json
"speech_pairs": [
  {"video_id": "take-video", "audio_id": "take-audio", "channel": 0}
]
```

Pair IDs reference asset entries, need not match filenames, and remain one-to-one. There are no supplied visual timestamps or slate anchors in SpeechSync. Ground-truth labels are evaluated after analysis and never reach feature extraction or alignment.

```sh
visualsync benchmark datasets/pilot/manifest.json --method speech \
  --models models/speech-v1 --max-offset 30 \
  --database benchmarks/reports/speech.sqlite3 \
  --report benchmarks/reports/speech.json
```

Baseline and SlateSync remain available. The benchmark checkpoints completed pair evidence in SQLite as each pair finishes, including ambiguous/unmatched evidence. If a later pair fails, the run stays failed, a failed-pair record and pending-pair list are retained, and the requested JSON report records the partial review. Incomplete reports expose no accepted predictions, declare source verification incomplete, and are ineligible for release measurements.

## Validation boundaries

Default tests exercise deterministic feature alignment, rejection, native-PTS decoding, PCM handling, cache integrity and CLI/benchmark integration without downloading weights. Orchestration tests substitute the expensive neural feature boundary; they do not establish model accuracy.

The opt-in pretrained test uses the upstream demo locally, strips all camera audio from video, creates a separate WAV, tests original and known ±800 ms shifts, and tests silence/reversed speech. Supply paths explicitly:

```sh
VISUALSYNC_SPEECH_MODELS=/absolute/path/models/speech-v1 \
VISUALSYNC_SPEECH_DEMO=/absolute/path/example.avi \
python -m unittest discover -s tests -p test_speech_pretrained.py -v
```

The upstream demo's approximate 3-frame lag supplies an external reference; it is not new ground truth from our model. Demo and model assets are not redistributed in this repository. Representative scripted-film footage, unseen speakers, repeated takes, shot changes and hard negatives are still needed before qualifying Milestone C's exit gate or calibrating thresholds. No 95%-within-100-ms, 99% precision, M1/8GB memory or 600-second claim is made.
