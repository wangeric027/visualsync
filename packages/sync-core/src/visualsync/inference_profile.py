"""Optional offline backend experiment. Results never select a production backend."""
import argparse
from importlib import metadata
import json
from pathlib import Path
import platform
import statistics
from time import perf_counter
import numpy as np


def compare_embeddings(reference,candidate):
    reference=np.asarray(reference); candidate=np.asarray(candidate)
    if (reference.shape!=candidate.shape or not reference.size or
        not np.isfinite(reference).all() or not np.isfinite(candidate).all()):
        raise ValueError('Invalid or incompatible inference outputs')
    error=np.abs(reference.astype(np.float64)-candidate.astype(np.float64))
    return {'max_absolute_error':float(error.max()),'mean_absolute_error':float(error.mean()),
            'within_tolerance':bool(np.allclose(reference,candidate,rtol=1e-4,atol=1e-4)),
            'relative_tolerance':1e-4,'absolute_tolerance':1e-4}


def _measure(call,reference):
    call(); call()  # Explicit warm-up; startup/compilation is measured separately.
    times=[]
    for _ in range(8):
        start=perf_counter(); result=call(); times.append(perf_counter()-start)
    return {**compare_embeddings(reference,result),'median_seconds':statistics.median(times),
            'samples_seconds':times}


def evaluate_inference(models,video,audio,output,coreml=False):
    import torch
    from .speech_models import ModelBundle,SyncNetEncoder
    from .speech_video import visual_features
    from .speech_features import audio_features
    from .media import fingerprint
    from .runner import _environment,_write_report
    output=Path(output).resolve(); output.mkdir(parents=True,exist_ok=False)
    bundle=ModelBundle(models); encoder=SyncNetEncoder(bundle); batches={}
    source_hashes={str(Path(p).resolve()):fingerprint(p) for p in (video,audio)}
    # Capture actual preprocessed demo inputs, never synthetic tensors for speed claims.
    for name in ('visual','audio'):
        original=getattr(encoder,name)
        def capture(batch,name=name,original=original):
            if name not in batches: batches[name]=batch.copy()
            return original(batch)
        setattr(encoder,name,capture)
    visual_features(video,bundle,encoder); audio_features(audio,0,bundle,encoder)
    if set(batches)!={'visual','audio'}: raise ValueError('Inputs need visible-face and voiced-audio feature windows')
    if any(fingerprint(path)!=digest for path,digest in source_hashes.items()):
        raise ValueError('Evaluation source changed')
    reference={name:getattr(encoder,name)(batch) for name,batch in batches.items()}
    result={'environment':_environment(),'model_signature':bundle.signature,'source_sha256':source_hashes,
            'input_shapes':{k:list(v.shape) for k,v in batches.items()},'cpu':[],'coreml':[],
            'production_backend':'cpu','backend_selection':'unchanged',
            'limitations':['Single batch per modality; no production accuracy or full-pipeline accelerator qualification.',
                           'Latency excludes warm-up, model conversion, startup and media preprocessing.']}
    previous=torch.get_num_threads()
    try:
        for threads in (1,2,4,8):
            torch.set_num_threads(threads)
            for name,batch in batches.items():
                measured=_measure(lambda:getattr(encoder,name)(batch),reference[name])
                result['cpu'].append({'threads':threads,'kind':name,**measured})
        torch.set_num_threads(previous)
        if coreml:
            if platform.system()!='Darwin': raise ValueError('Core ML runtime evaluation requires macOS')
            try:
                import coremltools as ct
            except Exception as exc:
                result['coreml'].append({'status':'unavailable','error':f'{type(exc).__name__}: {exc}'})
                _write_report(output/'summary.json',result)
                return result
            result['coremltools_version']=metadata.version('coremltools')
            class Branch(torch.nn.Module):
                def __init__(self,model,kind):
                    super().__init__(); self.model=model; self.kind=kind
                def forward(self,x):
                    return self.model.forward_lip(x) if self.kind=='visual' else self.model.forward_aud(x)
            for name,batch in batches.items():
                row={'kind':name,'compute_units':'ALL','precision':'FLOAT32'}
                try:
                    started=perf_counter()
                    with torch.no_grad():
                        traced=torch.jit.trace(Branch(encoder.model,name).eval(),torch.as_tensor(batch,dtype=torch.float32))
                    converted=ct.convert(traced,inputs=[ct.TensorType(name='input',shape=batch.shape)],
                        outputs=[ct.TensorType(name='embedding')],convert_to='mlprogram',
                        minimum_deployment_target=ct.target.macOS13,compute_precision=ct.precision.FLOAT32,
                        compute_units=ct.ComputeUnit.ALL)
                    converted.save(str(output/f'{name}.mlpackage'))
                    row['conversion_seconds']=perf_counter()-started
                    row.update(_measure(lambda:converted.predict({'input':batch.astype(np.float32)})['embedding'],reference[name]))
                    row['status']='evaluated'
                except Exception as exc:
                    row.update(status='failed',error=f'{type(exc).__name__}: {exc}')
                result['coreml'].append(row)
                _write_report(output/f'{name}-coreml.json',row)
    finally:
        torch.set_num_threads(previous)
    _write_report(output/'summary.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models',type=Path,required=True)
    parser.add_argument('--video',type=Path,required=True)
    parser.add_argument('--audio',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--coreml',action='store_true',help='Requires separately installed coremltools; never downloads models')
    args=parser.parse_args()
    print(json.dumps(evaluate_inference(args.models,args.video,args.audio,args.output,args.coreml),indent=2))


if __name__=='__main__': main()
