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
