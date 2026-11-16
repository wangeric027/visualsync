"""Preserve plausible event alternatives; never identify files from a clap alone."""
from fractions import Fraction

from .slate_types import AudioTransient, VisualClosure, OffsetCandidate, PairEvidence


def align_events(visual: list[VisualClosure], audio: list[AudioTransient]) -> PairEvidence:
    if not visual or not audio:
        return PairEvidence('unmatched', warnings=(
            'No usable visual closure or audio transient; detection limitations may hide a slate.',))
    if len(visual)*len(audio) > 1024:
        raise ValueError('Slate offset candidate limit exceeded; narrow the input or ROI')
    candidates = []
    for vi, closure in enumerate(visual):
        if closure.last_open < 0 or closure.first_closed <= closure.last_open:
            raise ValueError('Invalid visual closure bracket')
        for ai, transient in enumerate(audio):
            if transient.sample < 0 or transient.sample_rate <= 0:
                raise ValueError('Invalid audio event timestamp')
            precision = Fraction(1, transient.sample_rate)
            lower = transient.time - closure.first_closed - precision
            upper = transient.time - closure.last_open + precision
            candidates.append(OffsetCandidate((lower+upper)/2, lower, upper, vi, ai))
    incomplete = any(not event.complete for event in audio)
    unique = not incomplete and len(candidates) == 1 and candidates[0].upper-candidates[0].lower <= Fraction(1,5)
    warnings = ['Known pair supplied by caller; confidence and timing bounds are uncalibrated.']
    if incomplete:
        warnings.append('Audio has an incomplete transient at recording end; its duration is unknown.')
    if not unique:
        warnings.append('Multiple event correspondences or a wide closure bracket require manual review.')
    return PairEvidence('proposed' if unique else 'ambiguous', tuple(candidates), tuple(warnings))
