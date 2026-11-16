"""Exact source-time arithmetic; never derive VFR timestamps from frame rate."""
from fractions import Fraction


def pts_seconds(pts: int, time_base: str) -> Fraction:
    try:
        base = Fraction(time_base)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError('Invalid presentation timebase') from exc
    if base <= 0:
        raise ValueError('Presentation timebase must be positive')
    return pts * base


def sample_seconds(sample: int, sample_rate: int) -> Fraction:
    if sample_rate <= 0:
        raise ValueError('Sample rate must be positive')
    return Fraction(sample, sample_rate)


def sync_offset(video_time: Fraction, audio_time: Fraction) -> Fraction:
    """audio_source_time = video_source_time + offset."""
    return audio_time - video_time
