# VisualSync
## Technical Design Document — Version 0.5

**Date:** November 13, 2026  
**Status:** Baseline architecture locked; model selection and performance unverified  
**License target:** MIT or Apache-2.0, subject to dependency and model licensing  
**Platform:** macOS, Apple Silicon  
**Deployment:** Fully offline; optional cloud acceleration only if justified by benchmarks

---

## 1. Executive Summary

VisualSync is an open-source desktop application that automatically matches and synchronizes silent film footage with high-quality audio recorded separately during production.

The application does not require scratch audio, synchronized timecode, or a clapperboard.

Its synchronization engine combines:

- Visual slate detection and corresponding acoustic clap detection.
- Neural audiovisual speech synchronization.
- Scene/take recognition from slate text or recorded announcements.
- Experimental synchronization of visible non-speech sound events.

Users import video and WAV files, run analysis, review every proposed match, and approve synchronized video exports.

Original files remain untouched. Approved exports preserve the original encoded video stream and add the corresponding external audio.

## 2. Locked Product Requirements

| Area | Requirement |
|---|---|
| Primary footage | Scripted films and dialogue |
| Video inputs | Silent footage, including no audio stream |
| Audio inputs | Separately recorded WAV/BWF |
| Pairing | One-to-one; unmatched files permitted |
| Physical slate | Optional, often available |
| Speech visibility | Usually, but not always |
| Hardware brands | Brand-independent synchronization logic |
| Processing | Fully offline on Apple Silicon |
| Minimum reference hardware | M1-class Mac with 8 GB unified memory |
| Analysis performance | 60 minutes of video in ≤600 seconds |
| Alignment | Within 100 ms on at least 95% of correctly paired accepted outputs |
| Output | New synchronized video files |
| Export quality | Original video stream copied, not re-encoded |
| Review | Every match approved before export |
| General sound events | Experimental |
| Model strategy | Pretrained baseline, then fine-tuning |
| Distribution | Free and open source |

## 3. Performance Contract

### 3.1 Definition of analysis time

**Start:** User presses Analyze on an already selected project whose source files are accessible.

**End:** The application displays the complete proposed pairing set, candidate offsets, evidence/confidence indicators, warnings and unmatched files in the review dashboard.

Included operations:

- Media probing and initial indexing.
- Model loading and initialization.
- Visual and audio decoding needed for analysis.
- Slate and scene/take analysis.
- Face detection and mouth-region processing.
- Speech feature extraction and inference.
- Candidate retrieval and temporal alignment.
- Global assignment and confidence assessment.
- Database writes and preparation of review results.

Excluded operations:

- Installation and downloading model weights.
- Human review or manual adjustments.
- Final synchronized video export.
- Subsequent optional fine-tuning.
- Optional experimental environmental-event analysis, unless explicitly enabled in a separate benchmark.

### 3.2 Acceptance criterion

For the defined 60-minute reference corpus, a first-time analysis with no reusable project feature cache must complete in 600 seconds or less on the target hardware.

There must be no skipped mandatory analysis, artificial truncation of the benchmark corpus, or reliance on previously extracted features.

Warm-cache performance is measured separately.

### 3.3 Processing budget

The following are provisional engineering allocations, not measured execution times.

| Stage | Budget |
|---|---:|
| Media probing and indexing | 40 sec |
| Slate detection and OCR | 80 sec |
| Audio transient detection and optional short slate-announcement analysis | 55 sec |
| Face tracking and mouth-region extraction | 140 sec |
| Audiovisual model inference | 175 sec |
| Candidate retrieval and offset refinement | 80 sec |
| Persist results and populate review UI | 15 sec |
| Contingency | 15 sec |
| **Total** | **600 sec** |

These represent sequential critical-path budgets. Parallel stages may reduce total runtime, but memory pressure and storage contention must also be measured.

The model-inference and visual-preprocessing stages are the primary optimization targets.

### 3.4 Performance principles

- Cheap evidence before expensive neural inference.
- Coarse analysis before dense temporal refinement.
- Analyze relevant regions rather than entire 4K frames.
- Use frame presentation timestamps, not assumed fixed frame intervals.
- Store reusable embeddings.
- Avoid exhaustive fine-resolution comparison of every file pair.
- Bound model memory and decoding concurrency.
- Never improve benchmark scores by silently failing to propose legitimate matches.

## 4. Technology Architecture

### 4.1 Frontend

**Selected:** React + TypeScript + Vite, packaged using Tauri 2.

Responsibilities:

- Project creation and media import.
- Analysis progress and errors.
- Match candidate dashboard.
- Synchronized preview player.
- Manual offset adjustment.
- Approval/rejection workflow.
- Export configuration.

### 4.2 Local backend

**Selected:** Python + FastAPI.

Packaged as an application-managed sidecar, requiring no separate Python installation.

Responsibilities:

- Media orchestration.
- Model inference.
- Matching and confidence scoring.
- Persistent processing jobs.
- Export coordination.
- Project database operations.

The local service must be available exclusively through an authenticated loopback interface or equivalent private IPC mechanism.

### 4.3 Processing libraries

- FFmpeg/FFprobe: media probing, decoding and remuxing.
- OpenCV: visual preprocessing.
- MediaPipe or equivalent: face/landmark detection.
- PyTorch/MPS: initial neural inference.
- Core ML: deployment optimization if model conversion succeeds.
- NumPy/SciPy: temporal matching and assignment.
- SQLite: persistent project and job state.

### 4.4 Inference modularity

The application will use three interchangeable evidence modules.

**SlateSync:** Visual slate and recorded clap correspondence.

**SpeechSync:** Learned visual-speech and recorded-speech correspondence.

**EventSync:** Experimental general audiovisual event correspondence.

Each module independently returns candidate matches, offsets, evidence scores and uncertainty.

A separate MatchResolver reconciles the evidence.

## 5. Processing Pipeline

### Stage 1 — Import

For every video and audio file:

- Extract format, duration, streams and timing metadata.
- Identify codec and decoding support.
- Identify video frame rate and presentation timebase.
- Identify WAV sample rate and channel layout.
- Collect available scene/take metadata.
- Create a persistent media identifier.
- Create preliminary low-resolution previews.
- Register the file in SQLite.

File paths and recording timestamps may guide candidate retrieval but cannot be trusted as definitive pairing evidence.

### Stage 2 — Slate Analysis

**Visual pathway**

1. Sample candidate frames near likely slate locations.
2. Detect a slate.
3. Extract visible scene/take information through OCR when readable.
4. Track the clapper mechanism.
5. Analyze the slate interval at native temporal resolution.
6. Estimate the closure timestamp and uncertainty.

If coarse sampling finds no slate, do not conclude that a slate is absent without considering the detection limitations.

**Audio pathway**

1. Detect sharp transients.
2. Rank plausible slate clap events.
3. Optionally identify spoken scene/take announcements.
4. Record candidate audio timestamps.

**Joint pathway**

Use matching scene/take information, timing patterns and supporting evidence to identify potential pairings.

A detected clap alone is not sufficient to identify the correct WAV from a collection containing many similar claps.

### Stage 3 — Speech Analysis

For each video:

1. Identify facial tracks.
2. Estimate intervals with visible speech motion.
3. Select informative intervals across the take.
4. Extract mouth crops with exact source timestamps.
5. Generate visual speech embeddings.
6. Store embeddings and quality metrics.

For each WAV:

1. Identify intervals containing speech.
2. Handle selected analysis channels or channel groups.
3. Generate audio speech embeddings.
4. Store embeddings with original audio sample timestamps.

Visual and audio embeddings must originate from compatible, versioned encoder configurations.

### Stage 4 — Candidate Retrieval

The first task is identifying plausible file relationships, not estimating precise offsets for every possible pair.

Candidate retrieval uses:

- Scene/take metadata.
- Slate text.
- Spoken slate announcements.
- Recording-duration relationships.
- Coarse audiovisual feature similarity.
- Other weak metadata hints.

The application retains alternative candidates rather than discarding them prematurely.

For initial projects with modest file counts, use NumPy-based similarity search. Introduce FAISS or another vector index only when measured scale warrants it.

### Stage 5 — Fine Temporal Alignment

For each promising candidate:

1. Search a coarse set of possible offsets.
2. Identify the strongest audiovisual correlation regions.
3. Refine offsets around high-scoring regions.
4. Verify alignment across several independent intervals.
5. Reject contradictory or unstable results.
6. Estimate the best offset and competing alternatives.
7. Record all supporting evidence.

Use:

`audio_source_time = video_source_time + offset`

The system must account for unequal durations and negative offsets.

V1 will not automatically apply drift correction without separately validated evidence and user approval.

### Stage 6 — Global Pairing

Represent candidate relationships as a weighted bipartite graph.

Use maximum-weight assignment with dummy unmatched choices.

Constraints:

- At most one WAV per video.
- At most one video per WAV.
- Explicit unmatched outcomes.
- No compulsory assignment.
- Manually approved pairings cannot be overwritten silently.

Global assignment must not transform uniformly weak candidate scores into high confidence.

### Stage 7 — Confidence and Review

Store method-specific scores, candidate margins, agreement between timing anchors, visual speech coverage and estimated timing uncertainty.

Calibrate the final confidence thresholds using held-out labeled data.

All proposed results are sent to the review dashboard.

No synchronized media is exported until the user approves the pairing.

## 6. Review Dashboard

### Batch view

Display:

- Video thumbnail and filename.
- Proposed WAV filename.
- Video and audio durations.
- Estimated offset.
- Evidence methods.
- Confidence category.
- Alternative candidates.
- Review status.

### Individual review view

Display:

- Video preview.
- Aligned external audio.
- Shared time ruler.
- Audio waveform.
- Slate and speech evidence markers.
- Offset adjustment controls.
- Approve/reject actions.

Allow adjustment at millisecond resolution, while internally preserving audio-sample and video-frame timing precision.

### Project behavior

- Save all decisions automatically.
- Allow rejected matches to return to candidate review.
- Support resuming after closing the application.
- Keep all media unmodified.
- Show unmatched files explicitly.

## 7. Export

The primary output is a new synchronized video file.

Export does not count toward the 600-second analysis requirement.

### Requirements

- Copy original encoded video packets wherever the source codec and destination container permit.
- Do not decode and re-encode picture frames during normal export.
- Retain original video frame order and timing.
- Insert the external audio at its verified offset.
- Preserve supported PCM sample formats and channel structure.
- Trim or pad audio to the video timeline.
- Preserve original source media unchanged.

If a destination cannot carry the original encoded video stream, refuse the export or offer an explicitly supported alternative.

The application must not silently perform a lossy video transcode.

### Validation

- Confirm output container readability.
- Verify video stream preservation.
- Verify audio-channel mapping.
- Verify expected duration.
- Verify intended alignment and padding.
- Detect incomplete exports.
- Persist an export manifest.

Adding audio changes the container file, so identical video quality and preserved encoded picture data do not imply byte-for-byte identity of the entire output file.

## 8. Performance Benchmark Suite

### 8.1 Reference hardware

Primary performance target:

- Apple M1-class processor.
- 8 GB unified memory.
- Supported macOS release.
- Local SSD with sufficient available capacity.
- Offline inference.

Record the exact hardware model, macOS version, model versions, storage device, power state and relevant application configuration.

All official benchmark runs must be reproducible.

### 8.2 Benchmark datasets

**B1 — Standard scripted production**

- 60 minutes aggregate video.
- Approximately 40 independent takes.
- Mixed slated and unslated clips.
- Visible scripted dialogue.
- Corresponding external WAV files.
- Mixed recording offsets.

Target: Complete analysis within 600 seconds.

**B2 — Difficult dialogue matching**

- 60 minutes aggregate video.
- Multiple performances of the same dialogue.
- Several similar actors, locations and takes.
- Slate-free material.
- Extra unrelated WAV recordings.

Target: Test false-positive rejection and retrieval accuracy without easy slate evidence.

**B3 — High-resolution source formats**

- 60 minutes aggregate video.
- Representative 4K H.264, HEVC and ProRes recordings.
- Mixed source frame rates.
- WAV/BWF sound.

Target: Test codec-dependent decoding and source-resolution independence of inference.

**B4 — Long takes**

- 60 minutes aggregate video.
- Small number of long recordings.
- Intermittent dialogue.
- Extended sections without visible speaking faces.

Target: Test bounded memory, temporal search and appropriate unmatched behavior.

**B5 — Large project**

- Approximately 400 GB of source files.
- Realistic counts of video and audio recordings.
- External-drive support.
- Interrupted and resumed processing.

Target: Verify scalability, persistence and reliability. Runtime is reported, but the 600-second limit applies only when the corpus also meets the 60-minute reference-duration specification.

**B6 — Unmatchable and ambiguous cases**

- No true corresponding WAV.
- Indistinguishable repeated takes.
- Poor visual speech evidence.
- False slate-like sounds.
- Missing or damaged media.

Target: Ensure the application identifies uncertainty rather than forcing a match.

### 8.3 Ground truth

Every evaluated pair must have a verified source relationship and synchronization offset.

Ground truth may be obtained from independently synchronized production recordings, controlled slate events, or manually verified reference timelines.

For slate-free tests, retain ground truth independently while removing all camera reference audio from the actual model inputs.

Do not infer ground truth from the same model being tested.

### 8.4 Core measurements

| Metric | Proposed goal |
|---|---|
| Cold analysis time, B1 | ≤600 seconds |
| Analysis throughput | ≥6× real time |
| High-confidence match precision | ≥99% |
| Correct candidate retrieval | ≥95% top-1 on eligible matches |
| Correct-pair temporal accuracy | ≥95% within 100 ms |
| Target timing error | Report median and 95th percentile |
| Unmatched detection | Report false-match and false-rejection rates |
| Peak memory | No out-of-memory failure or sustained memory-pressure degradation |
| Source modifications | Zero |
| Unauthorized network requests | Zero |

Confidence, coverage and recall must be reported independently.

A system that marks every recording as unmatched cannot pass, even if it finishes quickly.

All quality thresholds are proposed release targets, not existing experimental results.

### 8.5 Benchmark protocol

1. Prepare an immutable benchmark manifest.
2. Verify the ground-truth labels and file checksums.
3. Remove project-specific feature caches.
4. Ensure inference is fully offline.
5. Launch the selected application build.
6. Start the monotonic analysis timer.
7. Run the complete analysis pipeline.
8. Stop the timer when complete review results are available.
9. Export machine-readable performance and accuracy reports.
10. Repeat the cold-run test under the same conditions.
11. Run a separate warm-cache measurement.
12. Record peak memory, swap, CPU/GPU utilization and disk throughput.

The primary B1 performance gate requires all three qualifying cold runs to finish within 600 seconds under the standardized reference conditions.

Cache behavior, thermal effects and background system activity must be documented.

### 8.6 Profiling

Measure wall-clock time for:

- Media probing.
- Video decoding.
- Slate detection.
- OCR.
- Audio analysis.
- Face tracking.
- Mouth crop extraction.
- Visual encoder inference.
- Audio encoder inference.
- Candidate search.
- Offset refinement.
- Global assignment.
- Database persistence.
- UI presentation.

Report each stage's total time and percentage of overall elapsed time.

Use the profiling data to guide optimization rather than attempting to optimize every component equally.

## 9. Local Optimization Strategy

### Optimization 1 — Progressive decoding

Analyze likely slate locations first.

Use sparse frame sampling for discovery, then dense decoding around candidate slate closures or visible speech intervals.

### Optimization 2 — Region-of-interest inference

Run visual speech models on small, normalized mouth crops rather than full-resolution images.

Maintain exact source timestamps.

### Optimization 3 — Adaptive inference

Apply additional neural analysis to ambiguous candidates.

Do not run expensive models on every file if strong evidence already identifies the relationship.

### Optimization 4 — Feature caching

Persist extracted mouth tracks, audio features, slate detections and model embeddings.

Cache keys must include asset fingerprints, preprocessing configuration and model version.

### Optimization 5 — Hardware acceleration

Prototype with PyTorch MPS.

Benchmark Core ML conversion and quantized model variants where supported.

Evaluate accuracy regressions introduced by optimization.

### Optimization 6 — Memory control

Limit concurrent decoding and inference workers on 8 GB machines.

Use disk-backed arrays or chunked feature storage where appropriate.

Track actual memory pressure, not just Python process RSS.

## 10. Cloud Escalation Decision

Cloud compute is a contingency rather than a core dependency.

Evaluate cloud inference only after the local pipeline has undergone measured optimization.

For any proposed cloud approach, measure:

`total_cloud_time = local_preprocessing + upload + queue_delay + remote_inference + result_download + local_postprocessing`

Require the comparison to include realistic consumer upload bandwidth and privacy implications.

A remote GPU is beneficial only if it improves the complete user-visible experience enough to justify the additional complexity.

The local offline implementation must remain available even if an optional cloud mode is later introduced.

## 11. Implementation Plan

### Milestone A — Repository and benchmark harness

Build:

- Python package structure.
- Media import/probing.
- SQLite asset records.
- Timing utilities.
- Ground-truth manifest format.
- Performance and accuracy reporters.
- Reproducible test fixtures.

**Exit gate:** The benchmark harness can measure a simple synchronization implementation without a GUI.

### Milestone B — Slate synchronization

Build:

- Visual slate detection.
- Closure-time estimation.
- WAV transient detection.
- Optional slate text OCR.
- Candidate alignment.
- Offset estimation and uncertainty reporting.

**Exit gate:** Accurately align a known slated video/WAV pair and report ambiguous candidates.

### Milestone C — Slate-free speech synchronization

Build:

- Face tracking.
- Mouth extraction.
- Pretrained visual and audio encoders.
- Audio speech interval extraction.
- Coarse-to-fine temporal search.
- Confidence evidence and rejection.

**Exit gate:** Correctly align representative slated-free recordings without using camera audio.

### Milestone D — Batch matching

Build:

- Unknown-pair candidate retrieval.
- One-to-one assignment.
- Missing-file support.
- Repeated-take handling.
- Evidence aggregation.
- Persistent sync results.

**Exit gate:** Produce reviewable results for an unordered collection containing valid and invalid pairings.

### Milestone E — Desktop application and export

Build:

- React/Tauri interface.
- Local Python sidecar.
- Synchronized preview.
- Manual adjustment.
- Approval workflow.
- Stream-copy exports.
- Channel preservation.
- Export validation.

**Exit gate:** A user can complete the full offline workflow without a terminal.

### Milestone F — Performance optimization

Build:

- Detailed profiler.
- Apple Silicon inference optimizations.
- Caching.
- Memory-safe processing.
- Candidate-pruning improvements.
- Core ML evaluation.

**Exit gate:** Run the full benchmark suite and document whether the 600-second target is met.

### Milestone G — Fine-tuning

Only after the baseline demonstrates useful performance:

- Assemble licensed or consented production data.
- Generate difficult negative examples.
- Fine-tune the strongest candidate model.
- Evaluate on unseen productions.
- Recalibrate confidence.
- Rebenchmark inference performance.

**Exit gate:** Demonstrable improvement over the pretrained baseline without unacceptable runtime regression.

### Milestone H — Public release

Deliver:

- Open-source repository.
- Installable macOS application.
- Reproducible build instructions.
- Supported format matrix.
- Privacy policy and offline operation documentation.
- Model and third-party licensing notices.
- Public benchmark methodology.
- Sample project with redistribution rights.

## 12. Suggested Repository Structure

    visualsync/
      apps/
        desktop/                 # Tauri + React
      packages/
        sync-core/
          media/                 # FFmpeg and metadata
          vision/                # Slate/face processing
          audio/                 # Transients and speech
          models/                # Replaceable model adapters
          matching/              # Retrieval and alignment
          export/                # Stream-copy output
          storage/               # SQLite/cache
          jobs/                  # Processing orchestration
        local-api/               # FastAPI sidecar
      benchmarks/
        manifests/
        runners/
        reports/
      tests/
        unit/
        integration/
        end_to_end/
      docs/
        architecture/
        evaluation/
        licensing/

Keep model files and training datasets outside the source repository unless their distribution licenses explicitly permit inclusion.

## 13. Required Automated Tests

### Unit tests

- Frame timestamp conversions.
- Audio sample timestamp conversions.
- Positive and negative offset calculations.
- One-to-one assignment.
- Candidate rejection.
- Cache invalidation.
- Duration and channel mapping.

### Integration tests

- Slate closure against WAV clap.
- Visual speech against external dialogue.
- Repeated takes.
- Missing or corrupt audio.
- Multichannel WAV.
- Variable source durations.
- Export stream preservation.

### End-to-end tests

- Import.
- Analyze.
- Display candidates.
- Adjust.
- Approve.
- Export.
- Verify.
- Close and reopen project.

### Regression tests

Every model or preprocessing update must be compared against the established accuracy and runtime benchmark suite.

## 14. Release Gates

VisualSync cannot be declared production-ready unless:

1. The offline workflow is functional.
2. Both slated and slate-free dialogue synchronization are available.
3. Uncertain matches remain reviewable.
4. No output is generated without approval.
5. Original video is preserved during supported exports.
6. The evaluation results disclose accuracy and coverage separately.
7. The 10-minute benchmark is measured on the target hardware.
8. Model weights and media dependencies are legally distributable.
9. Crash recovery and large-project reliability tests pass.
10. Known failure scenarios are clearly documented.

If the performance target is not met, release status must disclose the actual measured runtime rather than claiming compliance.

---

**Version 0.5 design decision:** VisualSync will prioritize a high-accuracy, selective-inference, fully offline system. Cloud processing will not be introduced until profiling demonstrates a real need. The 10-minute, 60-minute-footage benchmark is the primary performance acceptance criterion, separate from final export time.