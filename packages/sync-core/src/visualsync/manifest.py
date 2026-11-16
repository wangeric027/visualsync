"""Versioned benchmark labels, isolated from analysis inputs."""
from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
import re

from .media import fingerprint


@dataclass(frozen=True)
class Asset:
    id: str
    kind: str
    path: Path
    sha256: str


@dataclass(frozen=True)
class Anchor:
    video_id: str
    audio_id: str
    video_time: Fraction
    channel: int = 0


@dataclass(frozen=True)
class TruthPair:
    video_id: str
    audio_id: str
    offset: Fraction


@dataclass(frozen=True)
class AnalysisInput:
    assets: tuple[Asset, ...]
    anchors: tuple[Anchor, ...]


@dataclass(frozen=True)
class Manifest:
    name: str
    inputs: AnalysisInput
    truth: tuple[TruthPair, ...]
    sha256: str


def rational(value) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError('Time must be a finite number or rational string')
    try:
        return Fraction(str(value))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError('Time must be finite and have a nonzero denominator') from exc


def validate_pairs(pairs, video_ids: set[str], audio_ids: set[str]) -> None:
    seen_v, seen_a = set(), set()
    for pair in pairs:
        if pair.video_id not in video_ids or pair.audio_id not in audio_ids:
            raise ValueError('Pair references unknown or wrong-kind asset')
        if pair.video_id in seen_v or pair.audio_id in seen_a:
            raise ValueError('Pairs must be one-to-one')
        seen_v.add(pair.video_id)
        seen_a.add(pair.audio_id)


def load_manifest(path: Path) -> Manifest:
    path = Path(path).resolve()
    # Hash the same bytes parsed, not a second potentially changed read.
    import hashlib
    raw = path.read_bytes()
    try:
        data = json.loads(raw)
        if type(data['schema_version']) is not int or data['schema_version'] != 1:
            raise ValueError('Unsupported manifest schema_version; expected 1')
        if not isinstance(data['name'], str) or not data['name'].strip():
            raise ValueError('Manifest name is required')
        assets = []
        for a in data['assets']:
            if not isinstance(a['id'], str) or not a['id'] or a['kind'] not in ('video', 'audio'):
                raise ValueError('Invalid asset id or kind')
            if not isinstance(a['path'], str) or not a['path']:
                raise ValueError('Asset path is required')
            if not isinstance(a['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', a['sha256']):
                raise ValueError('Invalid SHA-256 checksum')
            assets.append(Asset(a['id'], a['kind'], (path.parent / a['path']).resolve(), a['sha256']))
        if not assets or len({a.id for a in assets}) != len(assets):
            raise ValueError('Asset IDs must be nonempty and unique')
        if len({a.path for a in assets}) != len(assets):
            raise ValueError('Asset paths must be unique')
        anchors = tuple(Anchor(a['video_id'], a['audio_id'], rational(a['video_time']), a.get('channel', 0))
                        for a in data.get('anchors', []))
        for a in anchors:
            if a.video_time < 0 or type(a.channel) is not int or a.channel < 0:
                raise ValueError('Anchor time and channel must be nonnegative')
        truth = tuple(TruthPair(t['video_id'], t['audio_id'], rational(t['offset'])) for t in data['ground_truth'])
        videos = {a.id for a in assets if a.kind == 'video'}
        audios = {a.id for a in assets if a.kind == 'audio'}
        validate_pairs(anchors, videos, audios)
        validate_pairs(truth, videos, audios)
        return Manifest(data['name'], AnalysisInput(tuple(assets), anchors), truth, hashlib.sha256(raw).hexdigest())
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f'Malformed benchmark manifest: {exc}') from exc


def verify_assets(manifest: Manifest) -> None:
    for asset in manifest.inputs.assets:
        if not asset.path.is_file():
            raise ValueError(f'Benchmark asset missing: {asset.id}: {asset.path}')
        if fingerprint(asset.path) != asset.sha256:
            raise ValueError(f'Benchmark checksum mismatch: {asset.id}')
