# Milestone C verification — November 16, 2026

## Verified behavior

- Python 3.13: 74 tests, 73 passed and one opt-in model test skipped by default (15.108 s).
- Python 3.11: the same 74-test suite passed, with the same one skip (13.848 s).
- The opt-in genuine pretrained test passed separately after the final fixes (10.992 s): silent video plus separate original, delayed and advanced WAVs, silence, and reversed speech.
- The three positive model cases were 40 ms from the upstream demo reference after applying independent ±800 ms audio changes. Silence was unmatched; reversed speech ambiguous. This is one upstream example and its derivatives, not independent production samples or calibrated accuracy.
- Final cold benchmark: 6.982 s analysis, no reusable feature cache; predicted offset −160 ms versus the upstream approximate −120 ms reference. Includes probing, hashes, model loading/extraction, search and persistence. Hardware inventory was incomplete under the execution environment; this is not an M1/8GB or release-performance measurement.
- Version 0.3.0a1 wheel installed outside the checkout on Python 3.11. Genuine-model analysis reproduced −160 ms. A separate clean installation without optional speech packages ran the baseline fixture/benchmark and returned an actionable missing-extra error for SpeechSync.
- Independent read-only whole-branch review identified two Important findings, no Critical or Minor findings. Both were reproduced before fixes: localized face changes entering one visual model window, and later pair failure losing earlier evidence. Three new regressions now pass. The final complete suite and real model checks passed after the fix pass.

## Decisions and remaining gates

The implementation continues the approved v0.5 architecture in the existing moved checkout on `codex/milestone-c`, with Milestone B as its base. It uses SyncNet v2, YuNet and WebRTC VAD, CPU inference, conservative single-face continuity and a 30-minute per-file limit. Tradeoffs are crop-domain shift, limited multi-person coverage, slower inference and explicit long-input limits. No main-branch merge is included.

Face appearance/landmark checks reject straightforward localized cuts but are not identity recognition or a guarantee against every cut. Coarse-to-fine pruning remains heuristic and can miss narrow peaks. CLI feature reuse is optional; official benchmark extraction stays cold. Checkpoint hashes, dependency versions and preprocessing version invalidate incompatible feature caches.

Representative production accuracy, calibrated false-accept rates, M1/8GB resource behavior and the 60-minute/600-second requirement remain unvalidated. Pretrained demo validation is a sanity check only. The representative-footage Milestone C exit gate remains open.

Weight/media redistribution clearance remains a release gate; binaries and demo footage are excluded from Git and wheels. Concurrent hostile filesystem replacement or deliberately forged cache content is outside the claimed protections. Unknown-pair assignment, drift correction, GUI and export remain later milestones. No actionable minor review findings were deferred.
