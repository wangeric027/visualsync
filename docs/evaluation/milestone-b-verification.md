# Milestone B verification — November 16, 2026

Review: https://github.com/wangeric027/visualsync/pull/1. Implementation commit `1d97e6c79d99bcc2e7b5965138ede6e5e173a34d` passed both push and pull-request CI on Ubuntu with Python 3.11 and 3.13: https://github.com/wangeric027/visualsync/actions/runs/43821692741.

- 51 tests passed on Python 3.11 and 3.13 on Apple Silicon macOS.
- Generated slate video is analyzed without supplying a closure timestamp. Known positive/negative offsets are recovered within one frame, and two-clap ambiguity is retained without a forced prediction.
- Native-PTS tests include nonzero stream starts and variable frame spacing. Geometry tests include mirrored, shifted, scaled and softened boards, and static/unstriped/missing/cut negatives.
- Audio tests cover PCM16/24/32, channel choice, silence, sustained tone, truncation, and incomplete sounds at recording end.
- Source hashes remain unchanged, SQLite retains alternatives, and changed ground-truth labels do not change analysis output.
- Independent review identified two important false-proposal cases. Both were reproduced by failing tests and fixed: static-open frames cannot establish a closing trajectory; incomplete EOF audio remains explicit ambiguity even alongside an earlier candidate. No other actionable review findings remain.
- Clean Python 3.11 installed-wheel checks verified the baseline without optional CV dependencies and SlateSync with its declared extras. Version 0.2.0a1 distinguishes this feature from Milestone A.

No real production footage was provided. These results do not establish production detection accuracy, calibrated confidence, or the 60-minute/600-second target. Next validation should use independently labeled real slate footage, including difficult negative cases.

Implementation decisions: continue in the user's moved checkout on `codex/milestone-b`; use a classical high-contrast slate prototype and defer optional OCR; scan all native-timestamp frames with explicit limits; isolate PyAV decoding from OpenCV to avoid conflicting macOS native libraries. The tradeoffs are restricted detector coverage, extra full-scan I/O, subprocess overhead and unmeasured whole-process-tree memory, all disclosed in the evaluation contract. Review items deferred by design are real-world/calibration coverage, broader WAV formats, OCR/unknown-file retrieval, UI/export/drift and performance optimization.
