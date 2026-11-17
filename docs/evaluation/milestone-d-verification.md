# Milestone D verification — November 17, 2026

- Final default suite: 94 tests, 92 passed and two opt-in model tests skipped, on Python 3.13 (22.067 s) and Python 3.11 (22.181 s).
- Genuine-model batch test passed separately: unordered silent video plus external original/reversed/silent WAVs; black footage containing correct scratch audio remained unmatched. The valid relationship was found without pair labels or matching names, at −160 ms versus the upstream approximate −120 ms reference.
- Adding an identical WAV caused abstention instead of forced assignment; optional cache reused all features on that rerun.
- Cold five-file benchmark, with optional slate corroboration and no reusable features: one correct proposed pair; extra video and two unrelated WAVs unmatched; 40 ms reference timing error. Analysis took 9.658 s. This is one upstream-derived sanity collection, not independent production footage or a release-performance measurement.
- Version 0.4.0a1 wheel installed outside the checkout on Python 3.11. Real-model `match` reproduced the valid relationship and `assets` successfully listed five imported records. A separate core-only installation listed an empty inventory and returned an actionable missing-speech-extra error for matching.
- Independent read-only review found one Important regression: the shared CLI status check assumed dictionary results and broke the existing list-returning `assets` command. An empty/populated inventory test reproduced it before the list-safe fix. Both full suites passed after the fix.

## Decisions and limits

The implementation follows the approved v0.5 design on `codex/milestone-d`, based on unmerged Milestone C. Speech features establish candidate relationships; optional slate timing only corroborates or vetoes them. Filenames, supplied known-pair hints and benchmark truth never determine matches. This limits slate-only coverage.

Dense features are kept in temporary per-asset files and optional versioned cache. Coarse retrieval retains ties; global assignment has unmatched choices and stability checks. Heuristic retrieval can miss candidates, and invalid sources/stale approvals conservatively withhold new automatic proposals. Existing model/format/CPU/single-face limits remain in force. Explicit collection and candidate caps are development limits rather than scale qualification.

Representative production precision/recall, unseen repeated performances, confidence calibration, maximum-scale memory/performance and inherited neural-model accuracy remain unvalidated. The independent reviewer did not repeat real-model, wheel or Python 3.11 checks; these were verified separately by the implementer. No production-readiness or 60-minute/600-second claim is made.

## Deferred minor

Final total timing, timing-contract and accuracy-summary fields are currently added to the JSON report after SQLite review persistence. SQLite retains review evidence, decisions and stage timers, but not those final summary fields. Copying the summaries into SQLite remains a minor follow-up; this is disclosed in the usage contract. No other actionable review finding was deferred.
