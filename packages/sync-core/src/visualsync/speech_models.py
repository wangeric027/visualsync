"""Explicit model installation; inference only loads verified local tensor weights."""
import hashlib
from importlib import metadata, util
from pathlib import Path
import os
import tempfile
import time
import urllib.request

PREPROCESSING='syncnet-v2-yunet-bgr224-mfcc13-vad2-25hz-v2'
MODEL_FILES={
    'syncnet_v2.model':('https://www.robots.ox.ac.uk/~vgg/software/lipsync/data/syncnet_v2.model','961e8696f888fce4f3f3a6c3d5b3267cf5b343100b238e79b2659bff2c605442'),
    'yunet.onnx':('https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet/face_detection_yunet_2023mar.onnx','8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'),
}


def verify_file(path,expected):
    path=Path(path)
    if not path.is_file():
        raise ValueError(f'Missing model file: {path}; run visualsync models install DIRECTORY')
    with path.open('rb') as source:
        digest=hashlib.file_digest(source,'sha256').hexdigest()
    if digest!=expected:
        raise ValueError(f'Model checksum mismatch: {path}')
    return digest


def require_speech():
    modules={'numpy':'numpy','cv2':'opencv-python-headless','av':'av','torch':'torch',
             'scipy':'scipy','python_speech_features':'python_speech_features','webrtcvad':'webrtcvad-wheels'}
    if any(util.find_spec(name) is None for name in modules):
        raise ValueError('SpeechSync dependencies missing; install with: python -m pip install ".[speech]"')
    return {name:metadata.version(distribution) for name,distribution in modules.items()}


class ModelBundle:
    def __init__(self,directory):
        self.directory=Path(directory).resolve()
        self.hashes={name:verify_file(self.directory/name,sha) for name,(_,sha) in MODEL_FILES.items()}
        self.syncnet=self.directory/'syncnet_v2.model'; self.yunet=self.directory/'yunet.onnx'
        self.signature=hashlib.sha256((PREPROCESSING+repr(sorted(self.hashes.items()))+repr(sorted(require_speech().items()))).encode()).hexdigest()


def install_models(directory):
    """Only explicit setup downloads. Refuse overwriting existing mismatched files."""
    directory=Path(directory).resolve(); directory.mkdir(parents=True,exist_ok=True)
    for name,(url,sha) in MODEL_FILES.items():
        target=directory/name
        if target.exists():
            verify_file(target,sha); continue
        temporary=None
        try:
            with tempfile.NamedTemporaryFile(dir=directory,delete=False) as out:
                temporary=Path(out.name); deadline=time.monotonic()+600; size=0
                with urllib.request.urlopen(url,timeout=30) as response:
                    while chunk:=response.read(1024*1024):
                        size+=len(chunk)
                        if size>100*1024*1024 or time.monotonic()>deadline:
                            raise ValueError('Model download exceeded resource limit')
                        out.write(chunk)
            verify_file(temporary,sha)
            os.link(temporary,target)
        finally:
            if temporary is not None: temporary.unlink(missing_ok=True)
    bundle=ModelBundle(directory)
    return {'directory':str(directory),'sha256':bundle.hashes,'signature':bundle.signature}


class SyncNetEncoder:
    def __init__(self,bundle):
        import torch
        from ._syncnet import S
        torch.set_num_threads(min(4,os.cpu_count() or 1))
        self.model=S().eval()
        try:
            state=torch.load(bundle.syncnet,map_location='cpu',weights_only=True)
            self.model.load_state_dict(state,strict=True)
        except Exception as exc:
            raise ValueError('Invalid or incompatible SyncNet tensor checkpoint') from exc
        for p in self.model.parameters(): p.requires_grad_(False)

    def visual(self,batch):
        import torch
        with torch.inference_mode():
            return self.model.forward_lip(torch.as_tensor(batch,dtype=torch.float32)).numpy()

    def audio(self,batch):
        import torch
        with torch.inference_mode():
            return self.model.forward_aud(torch.as_tensor(batch,dtype=torch.float32)).numpy()
