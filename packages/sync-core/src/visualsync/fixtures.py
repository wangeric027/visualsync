"""Generate redistributable synthetic smoke-test media; never overwrite files."""
import json
from pathlib import Path
import subprocess
import wave

from .media import fingerprint


def create_fixture(directory: Path) -> Path:
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    assets = []
    for name, duration, audio_sample in (('positive', 2, 12000), ('negative', 3, 4000), ('unmatched', 2, None)):
        video = directory / f'{name}.mkv'
        # The visible flash begins at exactly 0.5s (frame 12 at 24fps).
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-n',
                        '-f', 'lavfi', '-i', f'color=c=black:s=160x90:r=24:d={duration}',
                        '-vf', "drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='between(t,0.5,0.55)'",
                        '-an', '-c:v', 'ffv1', '-fflags', '+bitexact', '-flags:v', '+bitexact',
                        str(video)], check=True, capture_output=True, timeout=60)
        audio = directory / f'{name}.wav'
        samples = bytearray(16000 * duration * 2 * 2)
        if audio_sample is not None:
            location = (audio_sample * 2 + 1) * 2
            samples[location:location+2] = (24000).to_bytes(2, 'little', signed=True)
        with wave.open(str(audio), 'wb') as out:
            out.setparams((2, 2, 16000, 0, 'NONE', 'not compressed'))
            out.writeframes(samples)
        for kind, path in (('video',video), ('audio',audio)):
            assets.append({'id': f'{name}-{kind}', 'kind': kind, 'path': path.name, 'sha256': fingerprint(path)})
    data = {
        'schema_version': 1, 'name': 'synthetic-anchors-v1', 'assets': assets,
        'anchors': [{'video_id': f'{name}-video', 'audio_id': f'{name}-audio',
                     'video_time': '1/2', 'channel': 1} for name in ('positive','negative')],
        'ground_truth': [{'video_id': f'{name}-video', 'audio_id': f'{name}-audio', 'offset': offset}
                         for name, offset in (('positive','1/4'),('negative','-1/4'))],
    }
    manifest = directory / 'manifest.json'
    manifest.write_text(json.dumps(data, indent=2) + '\n')
    return manifest
