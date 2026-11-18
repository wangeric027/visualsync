"""Disposable synchronized review proxies. Original media is never changed."""
from array import array
from fractions import Fraction
from pathlib import Path
import sys
import tempfile
import uuid

from .export import aligned_pcm, command, timeline
from .media import fingerprint


def make_preview(video, audio, offset, directory):
    offset = Fraction(str(offset))
    if abs(offset) > 1800:
        raise ValueError('Offset exceeds supported source duration')
    before = (fingerprint(video), fingerprint(audio))
    _, origin, duration = timeline(video)
    directory = Path(directory); directory.mkdir(exist_ok=True)
    output = directory/(uuid.uuid4().hex + '.mp4')
    try:
        with tempfile.TemporaryDirectory(dir=directory) as temp:
            aligned, info = aligned_pcm(audio, offset, duration, temp)
            command(['ffmpeg', '-v', 'error', '-nostdin', '-n', '-i', str(video),
                '-f', info['raw_format'], '-ar', str(info['sample_rate']), '-ac', str(info['channels']), '-i', str(aligned),
                '-map', '0:v:0', '-map', '1:a:0', '-vf', "setpts=PTS-STARTPTS,scale=960:540:force_original_aspect_ratio=decrease,pad=ceil(iw/2)*2:ceil(ih/2)*2",
                '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '25', '-pix_fmt', 'yuv420p', '-fps_mode', 'vfr',
                '-c:a', 'aac', '-ac', '2', '-b:a', '192k', '-movflags', '+faststart', str(output)])
            # Preview waveform is a mono display summary; export retains every channel.
            raw = command(['ffmpeg', '-v', 'error', '-f', info['raw_format'], '-ar', str(info['sample_rate']),
                '-ac', str(info['channels']), '-i', str(aligned), '-ac', '1', '-ar', '8000', '-f', 's16le', '-'])
            samples = array('h', raw)
            if sys.byteorder != 'little': samples.byteswap()
            step = max(1, (len(samples)+799)//800)
            peaks = [max(abs(s) for s in samples[i:i+step])/32768 for i in range(0,len(samples),step)]
        if before != (fingerprint(video), fingerprint(audio)):
            raise ValueError('Source changed while preparing preview')
        return {'path':str(output), 'duration':float(duration), 'offset':str(offset),
                'effective_offset':info['effective_offset'], 'waveform':peaks,
                'notice':'Review proxy: compressed picture and stereo sound. Export uses original picture and PCM channels.'}
    except Exception:
        output.unlink(missing_ok=True)
        raise
