"""Pair quality, coverage and timing remain separate; empty denominators are null."""
from fractions import Fraction
import math
import statistics

from .baseline import Prediction
from .manifest import TruthPair, validate_pairs


def _rate(numerator, denominator):
    return numerator / denominator if denominator else None


def evaluate(truth: tuple[TruthPair, ...], predictions: list[Prediction],
             video_ids: set[str], audio_ids: set[str]) -> dict:
    validate_pairs(truth, video_ids, audio_ids)
    validate_pairs(predictions, video_ids, audio_ids)
    expected = {(pair.video_id, pair.audio_id): pair.offset for pair in truth}
    errors = sorted(abs(p.offset - expected[(p.video_id, p.audio_id)])
                    for p in predictions if (p.video_id, p.audio_id) in expected)
    true_v, true_a = {p.video_id for p in truth}, {p.audio_id for p in truth}
    proposed_v, proposed_a = {p.video_id for p in predictions}, {p.audio_id for p in predictions}
    unmatched_v, unmatched_a = video_ids - true_v, audio_ids - true_a
    return {
        'eligible_pairs': len(truth), 'proposed_pairs': len(predictions), 'correct_pairs': len(errors),
        'pair_precision': _rate(len(errors), len(predictions)),
        'pair_recall': _rate(len(errors), len(truth)),
        'video_coverage': _rate(len(proposed_v), len(video_ids)),
        'audio_coverage': _rate(len(proposed_a), len(audio_ids)),
        'within_100ms': _rate(sum(e <= Fraction(1, 10) for e in errors), len(errors)),
        'timing_error_median_ms': float(statistics.median(errors) * 1000) if errors else None,
        'timing_error_p95_ms': float(errors[math.ceil(len(errors) * .95) - 1] * 1000) if errors else None,
        'unmatched_video_false_match_rate': _rate(len(proposed_v & unmatched_v), len(unmatched_v)),
        'unmatched_audio_false_match_rate': _rate(len(proposed_a & unmatched_a), len(unmatched_a)),
        'unmatched_video_false_rejection_rate': _rate(len(true_v - proposed_v), len(true_v)),
        'unmatched_audio_false_rejection_rate': _rate(len(true_a - proposed_a), len(true_a)),
        'unmatched_videos': sorted(video_ids - proposed_v),
        'unmatched_audio': sorted(audio_ids - proposed_a),
        'high_confidence_precision': None,
    }
