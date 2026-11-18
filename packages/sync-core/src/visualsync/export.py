"""Approval-gated, packet-preserving export with exact PCM validation."""
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .media import fingerprint, probe
from .storage import AssetStore, database_paths
from .publication import publish_exclusive

PCM = {'pcm_s16le': ('s16le', 2), 'pcm_s24le': ('s24le', 3), 'pcm_s32le': ('s32le', 4)}


def command(args, **kwargs):
    result = subprocess.run(args, capture_output=True, timeout=7200, **kwargs)
    if result.returncode or result.stderr:
        raise ValueError('Media operation failed: ' + result.stderr.decode(errors='replace')[-2000:])
    return result.stdout


def video_packets(path):
    data = json.loads(command(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file',
        '-select_streams', 'v:0', '-show_packets', '-show_data_hash', 'sha256',
        '-show_entries', 'packet=pts_time,dts_time,duration_time,data_hash', '-of', 'json', str(path)]))
    packets = data['packets']
    if not packets or any('pts_time' not in p or 'data_hash' not in p for p in packets):
        raise ValueError('Video has missing packet timestamps or data')
    return packets


def timeline(path):
    packets = video_packets(path)
    origin = min(Fraction(p['pts_time']) for p in packets)
    if any(Fraction(p.get('duration_time', '0')) <= 0 for p in packets):
        raise ValueError('Video packet durations are unavailable; export cannot verify timing')
    duration = max(Fraction(p['pts_time']) + Fraction(p['duration_time']) for p in packets) - origin
    info = probe(path)
    stream = next(s for s in info.streams if s['codec_type'] == 'video')
    if abs(info.duration - duration) <= Fraction(stream['time_base']):
        duration = info.duration
    if not 0 < duration <= 1800:
        raise ValueError('Video duration exceeds supported export limits')
    return packets, origin, duration


def aligned_pcm(audio, offset, duration, directory):
    """Normalize once at source sample precision, without channel remixing."""
    info = probe(audio)
    stream = next(s for s in info.streams if s['codec_type'] == 'audio')
    codec = stream['codec_name']
    if codec not in PCM:
        raise ValueError('Export supports 16-, 24-, or 32-bit little-endian integer PCM WAV')
    fmt, width = PCM[codec]
    rate, channels = int(stream['sample_rate']), int(stream['channels'])
    if not 1 <= channels <= 32 or not 8000 <= rate <= 192000 or info.duration > 1800:
        raise ValueError('Audio format or duration exceeds supported limits')
    shift, count = round(Fraction(offset) * rate), round(Fraction(duration) * rate)
    raw, aligned = Path(directory)/'source.pcm', Path(directory)/'aligned.pcm'
    command(['ffmpeg', '-v', 'error', '-nostdin', '-n', '-protocol_whitelist', 'file', '-i', str(audio),
             '-map', '0:a:0', '-c:a', codec, '-f', fmt, str(raw)])
    frame = channels * width
    if raw.stat().st_size % frame:
        raise ValueError('Incomplete audio sample frame')
    with raw.open('rb') as src, aligned.open('xb') as dst:
        padding = min(count, max(0, -shift)) * frame
        remaining = count * frame
        zero = bytes(1024 * 1024)
        while padding:
            n = min(padding, len(zero)); dst.write(zero[:n]); padding -= n; remaining -= n
        src.seek(max(0, shift) * frame)
        while remaining:
            chunk = src.read(min(remaining, 1024 * 1024))
            if not chunk:
                break
            dst.write(chunk); remaining -= len(chunk)
        while remaining:
            n = min(remaining, len(zero)); dst.write(zero[:n]); remaining -= n
    return aligned, {'codec': codec, 'raw_format': fmt, 'sample_width': width, 'sample_rate': rate,
                     'channels': channels, 'channel_layout': stream.get('channel_layout'),
                     'offset_samples': shift, 'sample_frames': count, 'effective_offset': str(Fraction(shift, rate))}


def approval(store, video, audio):
    row = store.connection.execute("SELECT * FROM match_decisions WHERE video_path=? AND audio_path=? AND status='approved'",
                                   (str(video), str(audio))).fetchone()
    if row is None:
        raise ValueError('An explicit saved approval is required before export')
    return dict(row)


def check_sources(decision):
    for kind in ('video', 'audio'):
        if fingerprint(Path(decision[kind + '_path'])) != decision[kind + '_sha256']:
            raise ValueError('Source changed after approval; review it again')


def export_approved(database, video_path, audio_path, output):
    video, audio, output = map(lambda p: Path(p).resolve(), (video_path, audio_path, output))
    manifest_path = Path(str(output) + '.visualsync.json')
    if output.suffix.lower() not in ('.mov', '.mkv'):
        raise ValueError('Export container must be MOV or MKV; picture is never transcoded')
    if {output, manifest_path} & ({video, audio} | database_paths(database)):
        raise ValueError('Export must not replace sources or project data')
    if os.path.lexists(output):
        raise FileExistsError('Export already exists; choose a new name')
    with AssetStore(database) as store:
        decision = approval(store, video, audio)
        pending = store.connection.execute("SELECT * FROM export_publications WHERE output=? AND status='pending'", (str(output),)).fetchone()
        if pending is not None:
            return recover_publication(store, dict(pending), decision, output, manifest_path)
    if os.path.lexists(manifest_path):
        raise FileExistsError('Export manifest already exists; choose a new name')
    check_sources(decision)
    packets, origin, duration = timeline(video)
    with tempfile.TemporaryDirectory(prefix='.visualsync-export-', dir=output.parent) as temp:
        aligned, audio_info = aligned_pcm(audio, decision['offset'], duration, temp)
        staged = Path(temp)/('output' + output.suffix.lower())
        args = ['ffmpeg', '-v', 'error', '-nostdin', '-n', '-copyts', '-itsoffset', str(float(-origin)),
                '-protocol_whitelist', 'file', '-i', str(video), '-f', audio_info['raw_format'],
                '-ar', str(audio_info['sample_rate']), '-ac', str(audio_info['channels'])]
        if audio_info['channel_layout']:
            args += ['-channel_layout', audio_info['channel_layout']]
        args += ['-i', str(aligned), '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy',
                 '-c:a', audio_info['codec'], '-avoid_negative_ts', 'disabled', str(staged)]
        command(args)
        info = probe(staged)
        out_packets = video_packets(staged)
        if [p['data_hash'] for p in packets] != [p['data_hash'] for p in out_packets]:
            raise ValueError('Container cannot preserve original encoded video packets')
        video_stream = next(s for s in info.streams if s['codec_type'] == 'video')
        tolerance = max(Fraction(video_stream['time_base']), Fraction(1, 1000000))
        for src, dst in zip(packets, out_packets):
            for field in ('pts_time', 'dts_time', 'duration_time'):
                if field not in src:
                    continue
                expected = Fraction(src[field]) - (origin if field != 'duration_time' else 0)
                if field not in dst or abs(Fraction(dst[field]) - expected) > tolerance:
                    raise ValueError('Export altered video timing or order')
        out_audio = next(s for s in info.streams if s['codec_type'] == 'audio')
        if (out_audio['codec_name'] != audio_info['codec'] or int(out_audio['channels']) != audio_info['channels']
                or int(out_audio['sample_rate']) != audio_info['sample_rate']
                or abs(Fraction(out_audio.get('start_time', '0'))) > tolerance):
            raise ValueError('Export altered audio format, channels, or start time')
        output_layout = out_audio.get('channel_layout') or {1:'mono',2:'stereo'}.get(audio_info['channels'])
        if audio_info['channel_layout'] and output_layout != audio_info['channel_layout']:
            raise ValueError('Export container lost the source channel layout; choose MOV instead')
        decoded = Path(temp)/'verified.pcm'
        command(['ffmpeg', '-v', 'error', '-nostdin', '-n', '-i', str(staged), '-map', '0:a:0',
                 '-c:a', audio_info['codec'], '-f', audio_info['raw_format'], str(decoded)])
        digest = fingerprint(aligned)
        if fingerprint(decoded) != digest or decoded.stat().st_size != audio_info['sample_frames'] * audio_info['channels'] * audio_info['sample_width']:
            raise ValueError('Export changed audio samples, padding, duration, or channel order')
        result = {'schema_version': 1, 'output': str(output), 'output_sha256': fingerprint(staged),
                  'approval': decision, 'video_origin': str(origin), 'duration': str(duration), 'audio': audio_info,
                  'validation': {'video_packets_preserved': True, 'video_packet_count': len(packets),
                                 'video_timing_preserved': True, 'audio_samples_sha256': digest,
                                 'audio_samples_preserved': True, 'channel_layout_preserved': True, 'readable': True}}
        staged_manifest = Path(temp)/'manifest.json'
        staged_manifest.write_text(json.dumps(result, indent=2) + '\n')
        for durable in (staged, staged_manifest):
            with durable.open('rb') as file:
                os.fsync(file.fileno())
        with AssetStore(database) as store:
            # Commit the recovery record before either public filename appears.
            with store.connection:
                store.connection.execute('INSERT INTO export_publications VALUES (?,?,?,?,?)',
                    (str(output),str(staged),fingerprint(staged_manifest),json.dumps(result),'pending'))
            manifest_published=False
            try:
                store.connection.execute('BEGIN IMMEDIATE')
                if approval(store, video, audio) != decision:
                    raise ValueError('Approval changed during export')
                check_sources(decision)
                publish_exclusive(staged_manifest, manifest_path)
                manifest_published=True
                publish_exclusive(staged, output)  # Movie appears only after its validation record.
                store.connection.execute("UPDATE export_publications SET status='complete' WHERE output=?",(str(output),))
                store.connection.commit()
            except Exception:
                store.connection.rollback()
                if not output.exists():
                    if manifest_published and manifest_path.is_file() and fingerprint(manifest_path)==fingerprint_bytes(json.dumps(result,indent=2)+'\n'):
                        manifest_path.unlink()
                    with store.connection:
                        store.connection.execute('DELETE FROM export_publications WHERE output=?',(str(output),))
                raise
    return result


def fingerprint_bytes(value):
    return hashlib.sha256(value.encode()).hexdigest()


def recover_publication(store, pending, decision, output, manifest_path):
    """Resume only a publication owned by this project's durable transaction."""
    result=json.loads(pending['result']); staged=Path(pending['staged'])
    if staged.parent.parent!=output.parent or not staged.parent.name.startswith('.visualsync-export-'):
        raise ValueError('Invalid interrupted export location')
    if result['approval']!=decision:
        raise ValueError('Approval changed since interrupted export; choose a new destination')
    if not staged.is_file() or fingerprint(staged)!=result['output_sha256']:
        raise ValueError('Interrupted export data is missing or changed; choose a new destination')
    available_manifest=manifest_path if os.path.lexists(manifest_path) else staged.parent/'manifest.json'
    if not available_manifest.is_file() or fingerprint(available_manifest)!=pending['manifest_sha256']:
        raise ValueError('Interrupted export manifest changed; choose a new destination')
    store.connection.execute('BEGIN IMMEDIATE')
    try:
        if approval(store,Path(decision['video_path']),Path(decision['audio_path']))!=decision:
            raise ValueError('Approval changed during export recovery')
        check_sources(decision)
        if available_manifest!=manifest_path:
            publish_exclusive(available_manifest,manifest_path)
        publish_exclusive(staged,output)
        store.connection.execute("UPDATE export_publications SET status='complete' WHERE output=?",(str(output),))
        store.connection.commit()
    except Exception:
        store.connection.rollback(); raise
    shutil.rmtree(staged.parent)
    return result
