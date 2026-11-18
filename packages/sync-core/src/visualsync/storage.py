"""Transactional project storage; source files are always opened read-only."""
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import uuid

from .media import MediaError, fingerprint, probe


def database_paths(database: Path) -> set[Path]:
    database = Path(database).resolve()
    return {Path(str(database) + suffix).resolve()
            for suffix in ('', '-journal', '-wal', '-shm')}


def protect_sources(database: Path, sources) -> None:
    if database_paths(database) & {Path(p).resolve() for p in sources}:
        raise ValueError('Database and SQLite sidecars must not be source media or manifest')


def signature(path: Path) -> tuple[int, int, int, int]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


class AssetStore:
    def __init__(self, database: Path):
        self.database = Path(database)
        self.connection = sqlite3.connect(database)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript('''
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS assets (
                id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
                sha256 TEXT NOT NULL, revision INTEGER NOT NULL,
                metadata TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS match_decisions (
                video_path TEXT NOT NULL, audio_path TEXT NOT NULL,
                video_sha256 TEXT NOT NULL, audio_sha256 TEXT NOT NULL,
                status TEXT NOT NULL, offset TEXT NOT NULL, run_id TEXT NOT NULL,
                PRIMARY KEY(video_path,audio_path)
            );
            CREATE TABLE IF NOT EXISTS export_publications (
                output TEXT PRIMARY KEY, staged TEXT NOT NULL,
                manifest_sha256 TEXT NOT NULL, result TEXT NOT NULL,
                status TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY, status TEXT NOT NULL,
                manifest_sha256 TEXT NOT NULL, results TEXT, error TEXT
            );
        ''')

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.connection.close()

    def import_asset(self, path: Path, kind: str) -> dict:
        protect_sources(self.database, [path])
        if kind not in ('audio', 'video'):
            raise MediaError('Asset kind must be video or audio')
        path = Path(path).resolve()
        try:
            before = signature(path)
            digest = fingerprint(path)
            info = probe(path)
            if before != signature(path):
                raise MediaError(f'Source changed during import: {path}')
        except OSError as exc:
            raise MediaError(f'Cannot read media: {path}') from exc
        if info.kind != kind:
            raise MediaError(f'Expected {kind}, found {info.kind}: {path}')
        metadata = json.dumps(asdict(info), default=str)
        with self.connection:
            old = self.connection.execute('SELECT * FROM assets WHERE path=?', (str(path),)).fetchone()
            asset_id = old['id'] if old else str(uuid.uuid4())
            revision = old['revision'] + (old['sha256'] != digest) if old else 1
            self.connection.execute('''
                INSERT INTO assets VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET kind=excluded.kind, sha256=excluded.sha256,
                    revision=excluded.revision, metadata=excluded.metadata
            ''', (asset_id, str(path), kind, digest, revision, metadata))
        return self._asset(self.connection.execute('SELECT * FROM assets WHERE id=?', (asset_id,)).fetchone())

    @staticmethod
    def _asset(row) -> dict:
        result = dict(row)
        result['metadata'] = json.loads(result['metadata'])
        return result

    def list_assets(self) -> list[dict]:
        return [self._asset(row) for row in self.connection.execute('SELECT * FROM assets ORDER BY path')]

    def start_run(self, manifest_sha256: str) -> str:
        run_id = str(uuid.uuid4())
        with self.connection:
            self.connection.execute('INSERT INTO runs(id,status,manifest_sha256) VALUES (?,?,?)',
                                    (run_id, 'running', manifest_sha256))
        return run_id

    def save_review(self, run_id: str, results: dict) -> None:
        """Checkpoint incomplete evidence without marking a run complete."""
        with self.connection:
            self.connection.execute('UPDATE runs SET results=? WHERE id=?',
                                    (json.dumps(results, allow_nan=False), run_id))

    def finish_run(self, run_id: str, results: dict) -> None:
        with self.connection:
            self.connection.execute('UPDATE runs SET status=?, results=? WHERE id=?',
                                    ('complete', json.dumps(results, allow_nan=False), run_id))

    def fail_run(self, run_id: str, error: str) -> None:
        with self.connection:
            self.connection.execute('UPDATE runs SET status=?, error=? WHERE id=?', ('failed', error, run_id))

    def list_decisions(self):
        return [dict(row) for row in self.connection.execute('SELECT * FROM match_decisions ORDER BY video_path,audio_path')]

    def decide(self, run_id, video_id, audio_id, status, offset=None):
        from fractions import Fraction
        if status not in ('approved','rejected'): raise ValueError('Decision must be approved or rejected')
        run=self.connection.execute('SELECT status,results FROM runs WHERE id=?',(run_id,)).fetchone()
        if run is None or run['status']!='complete': raise ValueError('Only complete runs can receive decisions')
        result=json.loads(run['results']); assets={a['id']:a for a in result.get('assets',[])}
        v,a=assets.get(video_id),assets.get(audio_id)
        if v is None or a is None or v['kind']!='video' or a['kind']!='audio': raise ValueError('Unknown decision asset')
        eligible=result.get('predictions',[]) if status=='approved' else result.get('pair_evidence',[])
        pair=next((p for p in eligible if p['video_id']==video_id and p['audio_id']==audio_id),None)
        if pair is None: raise ValueError('Decision must reference a proposed match or reviewed candidate')
        if status=='approved' and (fingerprint(Path(v['path']))!=v['sha256'] or fingerprint(Path(a['path']))!=a['sha256']):
            raise ValueError('Source changed since this proposal')
        try: value=str(Fraction(str(offset if offset is not None else pair.get('offset','0'))))
        except (ValueError,ZeroDivisionError) as exc: raise ValueError('Invalid decision offset') from exc
        # Reserve write lock before checking conflicts, including concurrent callers.
        self.connection.execute('BEGIN IMMEDIATE')
        try:
            if status=='approved':
                conflict=self.connection.execute("SELECT 1 FROM match_decisions WHERE status='approved' AND (video_path=? OR audio_path=?) AND NOT (video_path=? AND audio_path=?)",
                    (v['path'],a['path'],v['path'],a['path'])).fetchone()
                if conflict: raise ValueError('Conflicting approval; explicitly reject the previous decision first')
            self.connection.execute('INSERT INTO match_decisions VALUES (?,?,?,?,?,?,?) ON CONFLICT(video_path,audio_path) DO UPDATE SET video_sha256=excluded.video_sha256,audio_sha256=excluded.audio_sha256,status=excluded.status,offset=excluded.offset,run_id=excluded.run_id',
                (v['path'],a['path'],v['sha256'],a['sha256'],status,value,run_id))
            self.connection.commit()
        except Exception:
            self.connection.rollback(); raise
        return {'video_id':video_id,'audio_id':audio_id,'status':status,'offset':value,'run_id':run_id}

    def save_manual_review(self, run_id, video_id, audio_id, offset, status='draft'):
        """Explicit human review, including alternatives the matcher abstained on."""
        from fractions import Fraction
        if status not in ('draft', 'approved', 'rejected'):
            raise ValueError('Unknown review status')
        try:
            value = Fraction(str(offset))
            if abs(value) > 1800:
                raise ValueError('Offset exceeds the 30-minute source limit')
        except (ValueError, ZeroDivisionError) as exc:
            raise ValueError('Invalid review offset') from exc
        run = self.connection.execute('SELECT status,results FROM runs WHERE id=?', (run_id,)).fetchone()
        if run is None or run['status'] not in ('complete', 'partial'):
            raise ValueError('Review requires a completed inventory or analysis')
        assets = {a['id']: a for a in json.loads(run['results']).get('assets', [])}
        v, a = assets.get(video_id), assets.get(audio_id)
        if not v or not a or v['kind'] != 'video' or a['kind'] != 'audio':
            raise ValueError('Unknown review asset')
        for asset in (v, a):
            asset['path'] = str(Path(asset['path']).resolve())
            if fingerprint(Path(asset['path'])) != asset['sha256']:
                raise ValueError('Source changed since import; import it again')
        self.connection.execute('BEGIN IMMEDIATE')
        try:
            if status == 'approved':
                conflict = self.connection.execute("SELECT 1 FROM match_decisions WHERE status='approved' AND (video_path=? OR audio_path=?) AND NOT (video_path=? AND audio_path=?)",
                    (v['path'], a['path'], v['path'], a['path'])).fetchone()
                if conflict:
                    raise ValueError('Conflicting approval; reject the previous decision first')
            self.connection.execute('INSERT INTO match_decisions VALUES (?,?,?,?,?,?,?) ON CONFLICT(video_path,audio_path) DO UPDATE SET video_sha256=excluded.video_sha256,audio_sha256=excluded.audio_sha256,status=excluded.status,offset=excluded.offset,run_id=excluded.run_id',
                (v['path'], a['path'], v['sha256'], a['sha256'], status, str(value), run_id))
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return {'video_id': video_id, 'audio_id': audio_id, 'offset': str(value), 'status': status, 'run_id': run_id}
