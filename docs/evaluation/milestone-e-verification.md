# Milestone E verification — November 18, 2026

Implementation branch: `codex/milestone-e`, stacked on Milestone D (`8a0769d`). Review-fix source commit: `834871d`. Main is unchanged.

## Verified

| Check | Evidence |
|---|---|
| Python 3.13 full suite | 119 tests: 117 passed, 2 optional model tests skipped; 32.502 seconds |
| Python 3.11 full suite | 119 tests: 117 passed, 2 optional model tests skipped; 32.296 seconds |
| Browser workflows against real local service | 5 passed, 17.8 seconds; import, playback, waveform/seek, fractional edits, fast selection, approvals, rejection/revisit, export, reopening, source reindexing, new proposals, persisted failure messages, batch fields and slate markers |
| Frontend | TypeScript check and Vite production build passed |
| Native shell | Rust compile/check and test build passed; native test harness contains no unit tests; actual lifecycle covered by Python subprocess tests and native startup/shutdown smoke |
| macOS application | Clean runtime packaged by PyInstaller, final Tauri release bundle built successfully (approximately 1.31 GiB) |
| Packaged real-model workflow | Bundled runtime, system-only PATH: import → model checksum verification → actual batch analysis → synchronized preview → explicit test approval → validated export → reopen, all completed |
| Export preservation | Signed offsets including complete padding/trim; immutable sources; PCM24 stereo; six-channel MOV; nonzero timestamps and B-frames; exact decoded audio samples and encoded video packet hashes/timing |
| Export review fixes | Explicit 5.1(side), quad and 3.0(back) layout loss is refused; source replacement during output hashing is refused; no-hardlink publication succeeds; subprocess termination after manifest publication resumes safely without overwrite |
| Service safety | Authentication, host/origin rejection, scoped seekable media, expired handles, one active job, exclusive project ownership, delayed-start readiness, source-bound approvals, interruption recovery and missing-source approval release |
| Independent review | One whole-branch review by a fresh reviewer. Nine Important findings fixed with regressions in one pass. No Critical or Minor findings |

Build host: Apple Silicon, macOS 26.6.2 (25G83), Node 22.14.0, Rust 1.100.0. Source code, lockfiles and build scripts are tracked. Models, runtime binaries and demo media are excluded from Git.

The optional pretrained unit tests were skipped in the broad suites; genuine pretrained inference was separately exercised by `scripts/smoke-desktop.py`. This uses the existing upstream demo derivative and distractors, not a representative production corpus. The full packaged report is retained locally under `/private/tmp/visualsync-e-final-packaged/smoke.json`.

The native application opened a visible window and its managed child had no startup-log errors. Normal app quit terminated both parent and child. Browser rendering was inspected from a screenshot; this host could not capture the native window. Browser automation exercises the actual React/service workflow; native folder-picker interactions were not automated.

CI adds Python 3.11/3.13 backend checks, a Linux browser workflow, and a macOS native compile/test build. Consult the milestone pull request's checks for the published revision's results.

## Limits and decisions

- Existing checkout reused on an E feature branch; concurrent D development needs another checkout.
- Approved v0.5 architecture carried forward without another approval loop; visual layout remains an implementation choice open to revision.
- Disposable compressed previews provide one playback clock; MOV/MKV exports retain original encoded picture and supported PCM. Cost: preview generation/disk usage and refusal of unsupported formats or discarded speaker layouts.
- Local development bundle delivered; signing, notarization, public redistribution/license qualification, and cross-version macOS qualification remain release work.
- Production pairing accuracy, calibrated confidence and the M1/8-GB 600-second target remain unvalidated without the required corpus/hardware.
- Actual exFAT-volume validation remains pending: the host denied temporary disk-image creation. Exclusive rename and simulated lack of hard links pass on the available filesystem. Unsupported filesystem rename semantics fail safely instead of replacing files.
- Current Vite build tooling includes the unpatched `picomatch` glob ReDoS advisory documented in the desktop guide. The affected dependency is not shipped in the frontend runtime, and the development server stays local; update when a patched release becomes available.
- The reviewer relied on earlier packaging evidence; a clean post-fix runtime rebuild and real-model smoke were independently repeated by the implementer. Coverage remains limited to this host and the documented inputs.

No review minors were deferred. This verification establishes the local development workflow, not production accuracy or public-release qualification.
