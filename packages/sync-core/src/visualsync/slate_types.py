"""Timestamped observations and uncalibrated SlateSync evidence."""
from dataclasses import dataclass, field
from fractions import Fraction


@dataclass(frozen=True)
class AudioTransient:
    sample: int
    end_sample: int
    sample_rate: int
    channel: int
    peak: float
    noise_ratio: float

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
