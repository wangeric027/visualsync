# Milestone E: desktop review and export

VisualSync now provides a React/Tauri macOS interface backed by a managed local Python process. The app starts the service itself. Once built and models are installed, the complete import → analyze → review → export workflow requires no terminal and no internet connection.

## Using the app

1. Open VisualSync.app. Choose **New project**, an empty project folder, a video folder, and an audio folder. Inputs are discovered at the top level; subfolders are not scanned. Filenames need not match. WAV/BWF audio is supported.
2. Select the local speech-model folder containing `syncnet_v2.model` and `yunet.onnx`. Existing Milestone C/D model folders work unchanged. **Folders & analysis settings → Verify models** checks their pinned hashes. Models are never downloaded during analysis; manual review works without them.
3. Import creates thumbnails, metadata, and a durable project inventory. **Analyze batch** runs Milestone D matching, showing progress and leaving ambiguous takes unmatched. Analysis errors remain visible; the last completed inventory is still available for manual review.
4. Select a video and candidate recording. Automatic proposals prefill the offset; other recordings remain selectable. The take list shows candidate WAVs, both durations, offsets, evidence method, alternative counts, and current review status. Speech/slate timeline markers, thumbnails, and unmatched recordings are visible. Reimport and reanalysis reconcile source paths/hashes and clear old previews. Confidence remains explicitly uncalibrated.
5. Change **Offset in milliseconds** or use the nudge buttons. Positive offsets trim the recording's beginning; negative offsets add silence. Draft changes save in order, including when switching takes quickly. **Prepare preview** preserves the current approval/rejection and generates a temporary synchronized H.264/AAC proxy, displays an aligned waveform, and uses a single playback/seek clock. Preview sound is stereo; exports retain the supported source channels.
6. **Approve pair** saves a content-bound, one-to-one approval. **Reject pair** releases it; **Return to review** restores a draft. Editing the offset revokes approval. Changed source bytes require reimport and review. **Saved approvals → Release approval** also clears an old approval when its recording has moved or disappeared.
7. Choose a new `.mov` or `.mkv` destination outside the project folder and select **Export approved pair**. Existing files are never overwritten. Atomic exclusive rename removes the hard-link requirement for export destinations. A durable recovery record publishes the validation manifest first and movie last; retrying the same interrupted export resumes its owned transaction. The app verifies the result before publishing it, writes a neighboring `.visualsync.json` validation manifest, and records the export in project history.
8. Close and reopen the app, or use **Open project** to resume. Decisions persist. Interrupted operations are marked failed; re-run them explicitly. Export files already delivered before an interruption retain their independent manifests.

## Export contract

Picture uses FFmpeg stream copy. Original packet payload hashes, order, presentation/decode timing, and packet durations are checked against the result. The first source presentation timestamp becomes project time zero. Container timestamp quantization is allowed up to one output timebase tick. Unsupported codecs/container combinations or unavailable packet timing are refused, never silently transcoded.

Supported external audio is little-endian integer PCM16, PCM24, or PCM32, 1–32 channels, 8–192 kHz, up to 30 minutes per asset. The source sample rate, integer width, channel order, and specified channel layout are verified. Containers that discard an explicit speaker layout are refused with guidance to choose MOV. Offset and video duration round to the nearest source sample (half-to-even), with the effective offset and sample count recorded. Audio is trimmed/padded with exact digital silence to the picture timeline; a decoded PCM digest and length check validate the output. Float/compressed WAV export is refused. Approval and source hashes are rechecked before publication.

Previews are disposable compressed copies, not export masters. They may take time to prepare and occupy disk space under `previews/`; close the app before deleting that disposable folder. Exporting is currently one approved pair at a time.

## Local service and lifecycle

The service binds only an ephemeral `127.0.0.1` port. A fresh 64-character session secret travels through inherited stdin and local Tauri IPC, not command-line arguments or URLs. API routes require bearer authentication plus host/origin checks. Media uses random session-scoped handles that expire on project reopen; no arbitrary path-serving route exists. Native capabilities are local-window only. The frontend has no remote scripts, fonts, analytics, or shell API.

An exclusive operating-system file lock permits only one desktop service to open a project and runs before interruption recovery. A single job runs per project, blocking conflicting review/settings/project changes. SQLite stores asset revisions, runs, evidence, and decisions. Project settings, job state, and export history are atomic JSON files. The startup handshake is emitted only after HTTP startup completes. Closing the native app terminates the sidecar process group; losing the parent pipe also stops the service. Analysis checkpoints and interrupted-job errors, including the operation name, are visible when reopening.

## Development and packaging

Use Python 3.11+, FFmpeg/FFprobe, Node 22.12+, Rust stable, and Xcode command-line tools. From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[speech,desktop,desktop-test]" pyinstaller
npm ci --prefix apps/desktop
npm --prefix apps/desktop run tauri -- dev
```

For an offline app bundle:

```sh
.venv/bin/python scripts/build-desktop.py
npm --prefix apps/desktop run tauri -- build --bundles app
```

The output is `apps/desktop/src-tauri/target/release/bundle/macos/VisualSync.app`. PyInstaller bundles Python, speech dependencies, FFmpeg/FFprobe and their dependent libraries. No system Python or Homebrew executable is needed at runtime. Models stay external and are not redistributed. The runtime is approximately 790 MB on this development Mac; the assembled application bundle is approximately 1.31 GiB. Developer ID signing, notarization, installer distribution, and cross-version macOS compatibility qualification remain release work; this is a local development build, not a signed public release.

Automated checks:

```sh
.venv/bin/python -m unittest discover -s tests -v
npm --prefix apps/desktop run build
npm --prefix apps/desktop test
cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml --locked
```

`tests/test_export.py` covers signed offsets, padding/trim, immutable sources, approvals/revocation, no-overwrite, PCM24 stereo, and six-channel MOV with nonzero timestamps and B-frames. `tests/test_desktop.py` covers authentication, media ranges/expiration, thumbnails, project/review/export persistence, failure recovery and job exclusion. `tests/test_sidecar.py` covers handshake, parent-pipe shutdown, and frozen decoder dispatch. Playwright runs the real service with generated media, including playback, fractional adjustments, quick selection, rejection/revisit, export, and reopening. `scripts/smoke-desktop.py` exercises a packaged runtime with a system-only PATH and optionally real local models.

## Current limitations

- Production detection accuracy, drift correction, the 60-minute/600-second performance target, and M1/8-GB performance remain unvalidated.
- Existing conservative Milestone D bounds and single-face speech limitations remain. No model confidence is portrayed as calibrated probability.
- Actual exFAT-volume qualification remains unverified: this host refused creation of a temporary disk image. No-hard-link publication and interruption recovery pass automated tests on the available filesystem.
- Preview proxies consume disk space; automatic cache eviction and cancellation are not yet provided. App exit interrupts active work; the app reports that on reopen.
- The Vite development dependency graph currently includes a high-severity `picomatch` glob ReDoS advisory, GHSA-fc5q-39xc-vjpf. The registry's latest 4.0.7 remains affected. It is build-time tooling, absent from the bundled frontend runtime; project paths are not passed as user-supplied glob patterns. Track a patched release; do not expose the development server publicly.
- Bundled FFmpeg/library licensing and redistribution obligations must be reviewed before public distribution. No model weights, demo footage, or generated runtime binaries are tracked in Git.

Implementation references: [Tauri sidecars](https://v2.tauri.app/develop/sidecar/), [Tauri resources](https://v2.tauri.app/develop/resources/), [PyInstaller runtime behavior](https://pyinstaller.org/en/stable/runtime-information.html), [Starlette file responses](https://starlette.dev/responses/).
