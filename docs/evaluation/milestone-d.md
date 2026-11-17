# Milestone D — experimental batch matching

Batch mode searches an unordered collection for video/WAV relationships. You do **not** supply pairs or matching filenames. It proposes at most one WAV per video and one video per WAV; unrelated recordings and ambiguous repeated takes remain unmatched. It runs offline after explicit model setup and never uses camera audio for matching.

## Folder workflow

```sh
python -m pip install -e ".[speech]"
visualsync models install models/speech-v1
visualsync match --videos datasets/pilot/video --audio datasets/pilot/audio \
  --models models/speech-v1 --database datasets/pilot/project.sqlite3 \
  --report datasets/pilot/matches-001.json
```

Video extensions: MOV, MP4, MKV, AVI, MXF, M4V. Audio: WAV, WAVE, BWF (actual integer PCM compatibility still applies). Discovery examines the top level only; unsupported files and subdirectories appear under `ignored_files`. File names only determine inventory order and IDs, never match scores. Keep report names new for each run; sources and existing reports are not overwritten.

Options:
- `--channel 0`: zero-based analysis channel, currently shared across all WAVs.
- `--max-offset 30`: search ±30 seconds by default, up to ±300.
- `--top-k 5`: initial candidates per video (1–20); near ties expand the shortlist.
- `--cache datasets/pilot/features`: optional reusable features, keyed by source hash, channel, model and dependency/preprocessing versions.
- `--with-slate`: optional visual closure/clap corroboration of speech candidates.

An empty counterpart folder is supported; an entirely empty collection is an error. A missing corresponding recording is an ordinary unmatched result. A listed source that is missing, corrupt, changed or unsupported is an **asset error**: the run is partial, new automatic proposals are suppressed, and useful candidate evidence is retained. Partial runs exit with code 2. Existing valid human approvals can still be reported separately.

## Analysis and constraints

1. Probe and fingerprint every input; record individual source errors.
2. Load one compatible pretrained model and extract each source's speech features once. Dense feature arrays are stored in temporary files, then loaded one video/audio pair at a time. Optional persistent cache avoids repeat inference. No collection-sized stack of dense embeddings is kept in RAM.
3. Compare pooled one-second speech descriptors on a coarse 200 ms offset grid. At least three continuous visual intervals and 60% overlap are required. All coarse scores and coverage are reported.
4. Select the best K relationships per video and retain all candidates within 0.5 distance units of the Kth result. This heuristic can omit a true relationship; pruning counts are visible and retrieval recall is unvalidated.
5. Run Milestone C's fine alignment on selected candidates, retaining per-interval votes, alternative offsets and rejection reasons. No supplied pair hints or benchmark labels enter this stage.
6. Optionally combine slate timing with speech evidence. A unique conflicting slate estimate vetoes a speech proposal; absence of a detected slate is neutral. A clap or slate alone never establishes file identity. Slate detector errors are disclosed as extraction warnings.
7. Solve maximum-weight bipartite assignment with explicit zero-weight unmatched choices. Only pairs accepted by C's temporal evidence gates can become automatic assignments. Edge weight is `12 − mean_distance`, not a probability. Removing a chosen edge must reduce the global objective by at least 0.5; otherwise it stays ambiguous. A similarly strong temporally ambiguous competitor also blocks identity certainty. Equal repeated takes therefore cannot acquire confidence through assignment alone.

These thresholds are provisional. There is no calibrated confidence or production precision claim. Underlying single-face/CPU/format limits from [Milestone C](milestone-c.md) apply. Inputs are limited to 30 minutes each, 50 videos and 50 WAVs, 2500 coarse comparisons, and 20 refined candidates per video. If retained ties exceed the candidate cap, the run fails explicitly with saved progress. This implementation does not meet or claim the 60-minute/600-second performance gate.

## Review and persistent decisions

JSON and SQLite retain asset identities, extraction counts/errors, all retrieval scores and pruning, detailed candidate evidence, assignment margins, proposed matches, prior approvals and unmatched IDs. The database saves progress during processing. A later fatal failure keeps the run failed, retains evidence, and publishes no new accepted predictions. Source hashes are checked again before final results.

All matches require human review. After reviewing a proposed result, explicitly save a decision using the IDs and run ID in its report:

```sh
visualsync decide --database datasets/pilot/project.sqlite3 \
  --run-id RUN_ID --video VIDEO_ID --audio AUDIO_ID --status approved
```

Use `--status rejected` to reject a reviewed candidate. `--offset -1/2` optionally records a manually verified offset in source-time seconds. This command only records a decision; it never exports media. Approval requires a completed run, a proposed pair, and unchanged source hashes. Conflicting approvals are refused; explicitly reject the old pair first.

Saved decisions bind resolved source paths and content hashes. Approved pairs reserve their video and audio on later runs, preserving the reviewed offset. Rejections remove that specific content-bound relationship from assignment. An approved source that changes, disappears or is omitted from a later collection is reported as stale/inapplicable and suppresses new automatic proposals until explicitly reviewed. Decisions from wholly unrelated collections do not affect a run. Source relocation currently needs explicit review; decisions are not silently transferred by filename.

## Benchmarks

Use the existing manifest's `assets` and independent `ground_truth`. `anchors`, `slate_pairs` and `speech_pairs` are ignored by batch analysis; known-pair lists are not required.

```sh
visualsync benchmark datasets/pilot/manifest.json --method batch \
  --models models/speech-v1 --max-offset 30 --top-k 5 \
  --database benchmarks/reports/batch.sqlite3 \
  --report benchmarks/reports/batch-001.json
```

Batch benchmarks always extract cold, use no reusable cache or human decisions, and refuse a project database containing saved decisions. Accuracy evaluation happens after analysis; changing labels cannot change retrieval or predictions. The analysis timer includes media probing/hashing, model load, feature extraction, retrieval, refinement, assignment, final source verification and database persistence. Inventory/manifest loading, environment inventory, accuracy evaluation and JSON serialization are excluded and disclosed. Fine-grained stage times are reported; this is not a whole-system memory/performance qualification. Final total timing, timing-contract and accuracy-summary fields are currently added to JSON after SQLite review persistence; SQLite retains the review evidence and stage timers. Copying those final summary fields into SQLite is a deferred minor follow-up.

Deterministic tests cover algorithm and persistence contracts. Opt-in genuine-model tests use the upstream example as silent video plus separate WAVs, reversed/silent distractors, black footage carrying matching scratch audio, and duplicate audio recordings. That tests the actual pipeline and abstention behavior on a controlled collection, not representative scripted productions or independent repeated takes. The production validation gate remains open.
