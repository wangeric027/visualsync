"""Read-only local media probing and content fingerprints."""
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess


class MediaError(ValueError):
    """Media could not be read or does not meet the requested contract."""


@dataclass(frozen=True)
class MediaInfo:
    kind: str
    duration: Fraction
    streams: tuple[dict, ...]
    format: dict


def parse_probe(data: dict) -> MediaInfo:
    try:
        streams = tuple(data['streams'])
        format_info = data['format']
        types = {s['codec_type'] for s in streams}
        kind = 'video' if 'video' in types else 'audio' if 'audio' in types else None
        duration = Fraction(str(format_info['duration']))
        if kind is None or duration <= 0:
            raise ValueError('No usable audiovisual streams or duration')
        return MediaInfo(kind, duration, streams, format_info)
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise MediaError('Invalid or unsupported FFprobe metadata') from exc


def probe(path: Path, ffprobe: str = 'ffprobe') -> MediaInfo:
    path = Path(path).resolve()
    if not path.is_file():
        raise MediaError(f'Media file not found: {path}')
    try:
        result = subprocess.run(
            [ffprobe, '-v', 'error', '-protocol_whitelist', 'file',
             '-show_format', '-show_streams', '-of', 'json', str(path)],
            check=True, capture_output=True, text=True, timeout=60,
        )
        return parse_probe(json.loads(result.stdout))
    except FileNotFoundError as exc:
        raise MediaError('FFprobe not found; install FFmpeg and add it to PATH') from exc
    except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise MediaError(f'FFprobe could not read {path.name}: {exc}') from exc


def fingerprint(path: Path) -> str:
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()
