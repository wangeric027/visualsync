# Milestone D — Batch matching implementation plan

> **For agentic workers:** Use superpowers:executing-plans. Continue native execution with one fresh whole-branch reviewer.

**Goal:** Produce persisted, reviewable one-to-one matches for unordered video/WAV collections, retaining missing, invalid and ambiguous outcomes.
**Spec:** docs/architecture/visualsync-v0.5.md, Milestone D and stages 4–7.
**Architecture:** Extract C's features once per asset into bounded disk-backed working storage. NumPy pooled temporal descriptors shortlist relationships; C's fine alignment verifies candidates. Optional B slate evidence supports or contradicts timing, never identifies files alone. SciPy assignment adds unmatched choices and rejects unstable global choices. SQLite stores results, partial evidence and explicit human decisions.
**Tech stack:** Existing optional speech dependencies, NumPy/SciPy, SQLite, Python 3.11/3.13. No new model.

## Constraints and decisions
- Offline inference; source preservation, no camera audio, no export. Uncalibrated proposals require review.
- No names, supplied pairs or ground-truth labels determine retrieval/assignment.
- Default shortlist 5 per video; include coarse-score ties within 0.5. Fail explicitly beyond 20 candidates/video, 50 videos, 50 audio files or 2500 coarse pairs. Expose pruning counts and every coarse score; no claim of exhaustive retrieval.
- Inherit C's 30-minute/source and ±30 s default search range (up to ±300 s).
- Missing counterpart is unmatched; unavailable/corrupt listed media is an asset error and makes the run partial, suppressing new automatic proposals.
- Preserve repeated-take alternatives; assignment never upgrades weak pair evidence. Approved decisions lock original content hashes and offsets; changed sources make decisions stale, never silently transferable.
- Optional slate corroboration is explicitly requested; absence of slate is neutral. Conflicting positive timing evidence vetoes a proposal.
- Cold benchmark uses no prior reusable features or saved decisions. Production accuracy and performance remain unvalidated.

## Review focus
1. Equal/repeated alternatives, global swaps and a missing partner cannot force a match.
2. Pruned/failed candidates and unavailable sources cannot look like a fully resolved success.
3. Reused features retain channel/model/source identity; collection memory does not grow with all dense arrays.
4. Approvals/rejections persist, remain one-to-one and become stale when bytes change.
5. Labels never reach analysis; source/report/database/model/cache collisions fail safely, and failed runs retain progress.

### Task 1: Retrieval, aggregation and assignment
Files: batch_matching.py; tests/test_batch_matching.py.
Interfaces: coarse_score(visual,audio,max_offset), shortlist(rows,top_k), combine_evidence(speech,slate), resolve_matches(video_ids,audio_ids,evidence,locked=(),rejected=()).
- [x] RED: shuffled positive/negative offsets, gaps/weak features, retained retrieval ties, resource errors; globally optimal one-to-one assignment, dummy unmatched nodes, repeated ties, weak edges, slate conflict, locks/rejections.
- [x] Implement pooled coarse scoring and deterministic shortlists, corroboration, maximum-weight assignment with edge-removal stability margin ≥0.5; no proposal from temporally ambiguous evidence.
- [x] GREEN full suite; commit.

### Task 2: Collection analysis and persistence
Files: batch.py, batch_runner.py; storage.py; tests/test_batch_integration.py.
Interfaces: analyze_batch(inputs,models,channel,max_offset,top_k,cache,with_slate,on_progress) -> review; run_batch(inputs,database,report,models,...); store.decide(run_id,video_id,audio_id,status,offset=None).
- [x] RED: extract each file once, ignore supplied known pairs, invalid/missing assets, source mutation, partial progress, durable JSON/SQLite, stale and contradictory approval handling.
- [x] Implement temporary feature storage with explicit optional persistent cache, per-stage progress, bounded candidate refinement and partial results; transactional content-bound decisions and safe reanalysis.
- [x] GREEN full suite; commit.

### Task 3: CLI, benchmark and verification
Files: cli.py, runner.py, pyproject.toml, README, docs/evaluation/milestone-d*.md; tests/test_batch_pretrained.py.
Interfaces: match --videos DIR --audio DIR --models DIR --database DB --report NEW.json [--channel 0 --top-k 5 --max-offset 30 --cache DIR --with-slate]; decide --database DB --run-id ID --video ID --audio ID --status approved|rejected [--offset rational]; benchmark --method batch, no known pairs required.
- [x] RED CLI folder discovery, no same-name assumption, output guards, benchmark truth isolation and cold behavior.
- [x] Implement CLI/version 0.4.0a1 and usage/limits docs.
- [x] Default suite on Python 3.11/3.13; opt-in genuine-model unordered collection with valid/reversed/silent/duplicate inputs; installed wheel checks.
- [x] Independent read-only review and one TDD fix pass.
- Publication and CI outcome are tracked in the pull request and execution ledger. No main merge.
