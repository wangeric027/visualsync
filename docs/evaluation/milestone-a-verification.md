# Milestone A verification — November 16, 2026

- Full suite: 27 tests passed on Python 3.11 and 3.13, macOS Apple Silicon.
- Integration tests invoke real FFmpeg/FFprobe, generate synthetic silent video/stereo WAV, verify +250 ms and −250 ms offsets, report unmatched files, reopen SQLite, and compare source checksums.
- Corruption regressions reject truncated WAV/MKV; source protection covers SQLite database/sidecar collisions; shifted-PTS video tests verify correct elapsed duration, aggregate duration, and visual-anchor bounds.
- Editable install and standard wheel build succeeded. Installed-wheel fixture and benchmark ran outside the source checkout.
- Independent code review identified three issues above; all were reproduced with failing tests, fixed, and covered by the final passing suite. No deferred minor findings.
- No production footage/model, B1–B6 benchmark, or M1/8 GB performance qualification has been run. Synthetic success is not product-accuracy evidence.

Implementation choices: use the existing empty checkout on `codex/milestone-a` (no extra worktree), standard-library-only Python runtime, and a known-pair manual-anchor baseline. Normalize macOS temporary-directory aliases in test expectations. Validate containers with complete packet scans and explicit 60-second subprocess timeouts; this adds import I/O and may reject very slow files. Model, GUI, export, crash-recovery, system profiling, and license-selection work remain in later milestones.
