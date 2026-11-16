"""Known-pair, manually anchored PCM16 peak baseline. Not a slate detector."""
from array import array
from dataclasses import dataclass
from fractions import Fraction
import sys
import wave

from .manifest import AnalysisInput
from .media import validate_wave_container
from .timing import sample_seconds, sync_offset


@dataclass(frozen=True)
class Prediction:
    video_id: str
    audio_id: str
    offset: Fraction
    confidence: str = 'uncalibrated'
    method: str = 'manual-anchor-pcm16-peak-v1'
    status: str = 'proposed'


def _samples(source, channel):
    channels = source.getnchannels()
    position = 0
    while raw := source.readframes(8192):
        if len(raw) % (channels * 2):
            raise ValueError('Invalid or truncated PCM16 frame')
        samples = array('h')
        samples.frombytes(raw)
        if sys.byteorder != 'little':
            samples.byteswap()
        for index in range(channel, len(samples), channels):
            yield position, abs(samples[index])
            position += 1
    if position != source.getnframes():
        raise ValueError('Invalid or truncated PCM16 WAV payload')


def _peak_time(path, channel):
    try:
        validate_wave_container(path)
        with wave.open(str(path), 'rb') as source:
            if source.getsampwidth() != 2 or source.getcomptype() != 'NONE':
                raise ValueError('Baseline supports uncompressed PCM16 WAV only')
            if channel < 0 or channel >= source.getnchannels():
                raise ValueError('Analysis channel is outside WAV channel range')
            rate = source.getframerate()
            peak_index, peak_value = max(_samples(source, channel), key=lambda item: item[1], default=(0, 0))
            if peak_value < 8192:
                return None
            source.rewind()
            # Competing peaks farther than 50ms from the strongest anchor are ambiguous.
            if any(value * 10 >= peak_value * 9 and abs(index - peak_index) * 20 > rate
                   for index, value in _samples(source, channel)):
                return None
            return sample_seconds(peak_index, rate)
    except (wave.Error, EOFError) as exc:
        raise ValueError(f'Invalid PCM16 WAV: {path}') from exc


def analyze(inputs: AnalysisInput) -> list[Prediction]:
    assets = {asset.id: asset for asset in inputs.assets}
    results = []
    for anchor in inputs.anchors:
        audio_time = _peak_time(assets[anchor.audio_id].path, anchor.channel)
        if audio_time is not None:
            results.append(Prediction(anchor.video_id, anchor.audio_id,
                                      sync_offset(anchor.video_time, audio_time)))
    return results
