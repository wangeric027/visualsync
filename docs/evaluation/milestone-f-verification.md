# Milestone F verification — November 19, 2026

Implementation branch `codex/milestone-f`, stacked on E (`5f5b1c0`). Review fixes are in `b202e52`. Main is unchanged.

| Check | Result |
|---|---|
| Python 3.13 final suite | 129 passed, including both actual pretrained-model tests; 54.428 seconds |
| Python 3.11 final suite | 127 passed, 2 optional model tests skipped; 35.837 seconds |
| Browser workflows | 5 passed; 19.7 seconds. Import, synchronized playback, review decisions, source refresh, proposals, export/reopen and interrupted-operation feedback |
| Frontend | TypeScript and Vite production build passed |
| Native app | Final offline runtime rebuilt with PyInstaller; Tauri release app built successfully, 1.31 GiB |
| Installed Python wheel | Built and installed outside the checkout; profile command reports missing optional speech dependencies cleanly in the core-only environment |
| Final cold/warm profile | All five workers valid; matching manifest/model identities, zero cold cache hits and 5/5 warm hits. Complete retrieval scores, pair evidence/alternatives, predictions and accuracy metrics equal E |
| Independent review | One fresh whole-branch review; no Critical findings. Both Important findings fixed with regressions/document correction; integer-feature compatibility Minor also fixed |

Final packaged smoke passed using the sidecar inside the assembled app with a system-only PATH: import → verify local models → actual batch analysis → synchronized preview → explicit test approval → verified export → reopen. Source decisions and export history persisted; all five descriptors were prepared. Temporary evidence: `/private/tmp/visualsync-f-final-packaged/smoke.json`. No user project or source media was modified.

The first Python 3.11 attempt could not bind the local desktop service port under the restricted execution environment. The authorized rerun passed; the final post-review suite above also passed. No application code change was needed for that environment restriction.

The review fixes pin the manifest before workers launch and recheck it after analysis, validate workload/model/cache conditions when aggregating measurements, exclude invalid timings, and preserve fractional pooled means for accepted integer features. The CPU inference prose now agrees with the tracked evaluation, superseding an earlier exploratory run with a different small thread-count tradeoff. Each behavioral regression was observed failing before the fix, then passing; final full suites passed afterward.

## Deferred low-impact review follow-ups

- Desktop Analyze still persists the final metadata a second time after `run_batch` has already saved it. This adds a small redundant serialization/commit outside the reported analysis envelope; matching and reopening are unaffected.
- Calling the experimental `evaluate_inference()` directly from an existing Python process does not preserve that caller's prior PyTorch thread count, because encoder construction sets the normal default first. The supported standalone command exits afterward; the desktop never calls this experiment.

## Scope of the evidence

See [measured results and reproduction commands](milestone-f.md) and [machine-readable evidence](milestone-f-results.json). Synthetic preprocessing and retrieval improvements do not establish an end-to-end production speedup. Core ML conversion failed with the recorded toolchain, so no accelerator runtime or parity claim is made.

The full Milestone F exit gate remains unvalidated: representative B1–B5 media, M1/8-GB reference hardware and controlled system telemetry are still needed. Process counters do not establish aggregate memory, thermal state, system swap, GPU utilization or disk throughput. These limits were explicitly considered by the reviewer and retained in the acceptance record.
