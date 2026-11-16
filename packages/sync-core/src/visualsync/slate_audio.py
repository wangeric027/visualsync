"""Bounded-memory PCM WAV transient onset detection; scores are not probabilities."""
from pathlib import Path
import wave

import numpy as np

from .media import validate_wave_container
from .slate_types import AudioTransient


def _decode(raw, width, channels, channel):
    if len(raw) % (width*channels):
        raise ValueError('Invalid or truncated PCM frame')
    if width == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        values = b[:,0] | (b[:,1] << 8) | (b[:,2] << 16)
        values = (values ^ 0x800000) - 0x800000
    else:
        values = np.frombuffer(raw, dtype='<i2' if width == 2 else '<i4')
    return values.reshape(-1, channels)[:,channel].astype(np.float64) / (1 << (8*width-1))


def detect_transients(path: Path, channel: int = 0) -> list[AudioTransient]:
    validate_wave_container(path)
    try:
        with wave.open(str(path), 'rb') as source:
            width, channels, rate = source.getsampwidth(), source.getnchannels(), source.getframerate()
            if width not in (2,3,4) or source.getcomptype() != 'NONE':
                raise ValueError('SlateSync requires integer PCM16/24/32 WAV')
            if type(channel) is not int or not 0 <= channel < channels:
                raise ValueError('Analysis channel outside WAV channel range')
            # 1ms blocks, small chunks, exact sample index within the onset block.
            block_size = max(1, rate//1000)
            chunk_size = block_size * 250
            noise = .003
            position = 0
            active = None
            quiet = 0
            last_end = -rate
            events = []

            def finish(end, complete=True):
                nonlocal active, last_end
                start, peak, floor, gate, last_loud = active
                duration = (last_loud-start+1)/rate
                if duration <= .08 and (start-last_end >= rate*.05 or not complete):
                    events.append(AudioTransient(start,last_loud+1,rate,channel,peak,peak/max(floor,.001),complete))
                    if len(events) > 512:
                        raise ValueError('Audio transient limit exceeded; narrow the recording')
                last_end = end
                active = None

            while raw := source.readframes(chunk_size):
                values = _decode(raw,width,channels,channel)
                for local in range(0,len(values),block_size):
                    block = np.abs(values[local:local+block_size])
                    peak = float(block.max())
                    rms = float(np.sqrt(np.mean(block*block)))
                    now = position+local
                    threshold = max(.06,noise*8)
                    if active is None:
                        if peak > threshold:
                            onset = now+int(np.flatnonzero(block>threshold)[0])
                            active = (onset,peak,noise,threshold,now+len(block)-1)
                            quiet = 0
                        else:
                            noise = .98*noise+.02*min(rms,noise*3+.003)
                    else:
                        start, strongest, floor, gate, last_loud = active
                        if peak > gate*.5:
                            last_loud = now+int(np.flatnonzero(block>gate*.5)[-1])
                            quiet = 0
                        else:
                            quiet += len(block)
                        active = (start,max(strongest,peak),floor,gate,last_loud)
                        if quiet >= rate*.005:
                            finish(now+len(block))
                position += len(values)
            if position != source.getnframes():
                raise ValueError('Invalid or truncated PCM WAV payload')
            if active is not None:
                finish(position, complete=False)
            return events
    except (wave.Error, EOFError) as exc:
        raise ValueError('SlateSync requires a valid integer PCM16/24/32 WAV') from exc
