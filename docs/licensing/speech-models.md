# Speech model provenance — November 16, 2026

## SyncNet

- Upstream: https://github.com/joonson/syncnet_python
- Architecture source revision: `907c0b579c2e2d83f0eae1b2ac9e720cde4e5623`.
- Vendored architecture: `packages/sync-core/src/visualsync/_syncnet.py`; upstream MIT notice is embedded in that file and copied to `syncnet-MIT.txt`.
- Paper: J. S. Chung and A. Zisserman, *Out of time: automated lip sync in the wild*, ACCV Workshop on Multi-view Lip-reading, 2016.
- Checkpoint: https://www.robots.ox.ac.uk/~vgg/software/lipsync/data/syncnet_v2.model
- SHA-256: `961e8696f888fce4f3f3a6c3d5b3267cf5b343100b238e79b2659bff2c605442`.

The repository's MIT license covers the copied code. The upstream download script links checkpoint and example media separately; this project does not assert that code licensing establishes all weight, training-data or example-media redistribution rights. Weights and demo are used locally, not included in source or wheels. Distribution review remains a release gate.

## YuNet

- Upstream: https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet
- Pinned source revision: `48b10fa505aeb51fbd127fc60a5c660040e823b7`.
- Model: `face_detection_yunet_2023mar.onnx`, loaded locally as `yunet.onnx`.
- SHA-256: `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`.
- The model directory's license is retained in `yunet-LICENSE.txt`; no model binary is bundled.

## Runtime dependencies

PyTorch, NumPy, SciPy, OpenCV, PyAV, python_speech_features and webrtcvad-wheels are optional installation dependencies. WebRTC VAD upstream: https://github.com/daanzu/py-webrtcvad-wheels. Runtime reports record installed versions. Distribution of a packaged application, including FFmpeg builds and model binaries, requires a separate dependency/license inventory before Milestone H.
