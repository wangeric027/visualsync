"""Read-only local media probing and content fingerprints."""
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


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
        primary = next((s for s in streams if s['codec_type'] == kind), None)
        if primary is None:
            raise ValueError('No usable stream')
        if 'duration_ts' in primary and 'time_base' in primary:
            duration = int(primary['duration_ts']) * Fraction(primary['time_base'])
        elif 'duration' in primary:
            duration = Fraction(primary['duration'])
        elif 'matroska' in format_info.get('format_name', '').split(','):
            # Matroska DURATION tags produced by FFmpeg are end timestamps.
            end = primary.get('tags', {}).get('DURATION')
            if end is not None:
                hours, minutes, seconds = end.split(':')
                end_time = int(hours)*3600 + int(minutes)*60 + Fraction(seconds)
            elif len(streams) == 1:
                end_time = Fraction(format_info['duration'])
            else:
                raise ValueError('Cannot establish primary stream duration')
            duration = end_time - Fraction(primary.get('start_time', '0'))
        else:
            if Fraction(primary.get('start_time', '0')) != 0:
                raise ValueError('Cannot establish nonzero-start stream duration')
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
        validate_wave_container(path)
        result = subprocess.run(
            [ffprobe, '-v', 'error', '-protocol_whitelist', 'file',
             '-show_format', '-show_streams', '-of', 'json', str(path)],
            check=True, capture_output=True, text=True, timeout=60,
        )
        info = parse_probe(json.loads(result.stdout))
        # Demux every packet without retaining packet output. Metadata alone can
        # succeed on truncated containers; FFprobe can report damage with exit 0.
        with tempfile.TemporaryFile() as diagnostics:
            scanned = subprocess.run(
                [ffprobe, '-v', 'error', '-protocol_whitelist', 'file',
                 '-show_packets', '-show_entries', 'packet=pts', '-of', 'csv=p=0', str(path)],
                stdout=subprocess.DEVNULL, stderr=diagnostics, timeout=60,
            )
            if scanned.returncode != 0 or diagnostics.tell():
                raise MediaError(f'Invalid or truncated media container: {path.name}')
        return info
    except FileNotFoundError as exc:
        raise MediaError('FFprobe not found; install FFmpeg and add it to PATH') from exc
    except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise MediaError(f'FFprobe could not read {path.name}: {exc}') from exc


def validate_wave_container(path: Path) -> None:
    """Check RIFF/WAVE chunk extents without loading audio payload into memory."""
    with Path(path).open('rb') as source:
        header = source.read(12)
        if len(header) != 12 or header[:4] != b'RIFF' or header[8:] != b'WAVE':
            return  # Other containers (including RF64) use FFprobe validation.
        end = int.from_bytes(header[4:8], 'little') + 8
        source.seek(0, 2)
        if end > source.tell():
            raise MediaError('Invalid or truncated WAV container')
        source.seek(12)
        while source.tell() < end:
            chunk = source.read(8)
            if len(chunk) != 8:
                raise MediaError('Invalid or truncated WAV chunk header')
            size = int.from_bytes(chunk[4:], 'little')
            next_chunk = source.tell() + size + (size % 2)
            if next_chunk > end:
                raise MediaError('Invalid or truncated WAV chunk')
            source.seek(next_chunk)


def fingerprint(path: Path) -> str:
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()
