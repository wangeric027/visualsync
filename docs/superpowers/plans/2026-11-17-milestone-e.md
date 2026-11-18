# Milestone E: desktop review and verified export

Implement the approved v0.5 sections 6, 7 and milestone E. Continue native execution with test-first changes and one independent final review. Base: 8a0769d.

## Design decisions
React/TypeScript/Vite in a Tauri 2 macOS shell. A managed Python/FastAPI child binds an ephemeral loopback port; a fresh secret is delivered through inherited stdin and private Tauri IPC. API requests require the secret; preview media uses scoped, random session handles. Native dialogs select existing folders. Projects are dedicated directories containing SQLite, reports, disposable previews, and settings. Reopen projects and retain decisions. No network required after installing models. Models are selected explicitly, never silently downloaded.

Preview uses a disposable H.264/AAC proxy containing aligned external audio, so a single media clock drives picture and sound. Export independently copies original video packets and preserves supported PCM channels/sample format; MOV and MKV only, incompatible codecs refused. Signed offsets are rounded once to nearest audio sample and recorded. Persist a validation manifest and never overwrite outputs. Unmatched/ambiguous candidates can be manually paired with explicit offset and approval; no model confidence is invented.

## Task 1: reviewed decisions and lossless export
Files: storage.py, export.py, tests/test_export.py.
Interface: save_manual_review(run_id,video_id,audio_id,offset,status) persists draft/approved/rejected, permits human selection among imported assets, content-bound one-to-one approvals. export_approved(database,video_path,audio_path,output) reads approval, verifies hashes, copies picture and builds exact trimmed/padded PCM. Output manifest records packet/timing validation and decoded audio digest.
1. Write failing tests for signed offsets, unequal lengths, 24-bit multichannel, approval gating/change invalidation, repeat output refusal, incompatible containers, reopen/edit/reject.
2. Run tests: expected missing feature failures. Implement. Re-run: expected pass.
3. Full Python suite; commit.

## Task 2: project service and authenticated sidecar
Files: desktop.py, sidecar.py, preview.py, tests/test_desktop.py.
Interface: create_app(token,workspace) exposes project/open, state, analysis jobs, review, preview jobs/media, export jobs. All mutations serialized with one active job. Store jobs/errors, run progress, settings; interrupted work becomes explicit on reopen. Only project-owned opaque media handles are served. Native launcher obtains URL via stdout. Preview proxy and waveform are source-derived disposable data; never replace originals.
1. Failing HTTP tests: unauthorized/host/origin refusal, project reopen, approval edit invalidates export, media ranges/token scoping, job failure recovery.
2. Implement and run targeted and full Python suite. Commit.

## Task 3: React review workflow
Files: apps/desktop/src/*, package configuration, browser tests.
Interface: native folder selection and connection information through Tauri invoke; fetch API above. Dashboard shows inventory/unmatched, pair alternatives, evidence, decisions, errors, busy status. Review includes synchronized proxy, waveform, common ruler, millisecond offset controls, approve/reject/revisit. Export requires saved exact approval. Models and project location selectable in GUI.
1. Write failing browser tests for open/import, select candidate, adjust/save/reopen, approval/export gating and errors using actual sidecar fixture project.
2. Implement responsive accessible desktop UI. Build/type-check; run browser tests. Commit.

## Task 4: Tauri lifecycle and desktop packaging
Files: apps/desktop/src-tauri/*, scripts/build-desktop.py, frozen entrypoint.
Interface: managed Python binary with ffmpeg/ffprobe resources, token via stdin, startup timeout, child termination on app exit. Debug uses explicit development Python; production requires bundled runtime. Frozen decoder dispatch avoids invoking frozen binary as Python. No remote shell or filesystem API exposed to frontend.
1. Failing lifecycle/frozen decoder tests; implement.
2. Build frontend, frozen sidecar and macOS bundle where available. Smoke actual app startup/offline project workflow. Record any unavailable gate honestly. Commit.

## Task 5: verification and review
Run full Python tests, frontend/browser suite, type-check, Rust tests/build, actual model batch smoke through sidecar, and export signed-offset/channel validation. Update README, milestone E usage/verification and CI. Independent whole-branch review; one test-first fix pass for important issues. Publish feature branch/PR stacked on D, leave main unchanged.

## Review focus
- Offset sign, source PTS shifts, B-frames/VFR, sample rounding and channels: export tests plus packet timestamps/digests.
- Modified sources, concurrent reviews/jobs, source/output aliases: API/export tests, recheck immediately before publication.
- Untrusted websites, arbitrary paths, stale media handles, child lifecycle: authenticated API/lifecycle tests.
- App interrupted during analysis/export, reopened drafts and revoked approvals: persistence/job tests.
- Packaged offline runtime dependencies and model paths containing spaces: packaged smoke and frozen decoder test.

## Execution record — November 18, 2026

Tasks 1–4 implemented and verified. Whole-branch independent review completed; all nine Important findings have regression tests and fixes in one pass. No review minors deferred. Python 3.11/3.13: 119 tests each, 117 pass and two optional model tests skipped. Five browser workflows and production frontend build pass. Packaged model smoke, final native bundle, publication/CI evidence are recorded in `docs/evaluation/milestone-e-verification.md`. Actual exFAT mounting was denied by this host; no-hardlink publication and forced-exit recovery are tested on the available filesystem.
