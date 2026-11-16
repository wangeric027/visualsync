"""Timestamped observations and uncalibrated SlateSync evidence."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class AudioTransient:
    sample: int
    end_sample: int
    sample_rate: int
    channel: int
    peak: float
    noise_ratio: float
    complete: bool = True

    @property
    def time(self) -> Fraction:
        return Fraction(self.sample, self.sample_rate)


@dataclass(frozen=True)
class VisualClosure:
    last_open: Fraction
    first_closed: Fraction
    frame_index: int
    box: tuple[int, int, int, int]
    geometry_score: float


@dataclass(frozen=True)
class OffsetCandidate:
    offset: Fraction
    lower: Fraction
    upper: Fraction
    visual_index: int
    audio_index: int


@dataclass(frozen=True)
class PairEvidence:
    status: str
    candidates: tuple[OffsetCandidate, ...] = ()
    warnings: tuple[str, ...] = ()
    confidence: str = 'uncalibrated'


def validate_roi(roi):
    import math
    if roi is None:
        return
    if not isinstance(roi,(tuple,list)) or len(roi)!=4 or any(
            isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in roi):
        raise ValueError('ROI must contain four finite normalized numbers')
    x,y,w,h=roi
    if x<0 or y<0 or w<=0 or h<=0 or x+w>1 or y+h>1:
        raise ValueError('ROI must lie inside normalized image bounds')
