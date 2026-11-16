"""Headless developer CLI. Does not export media or approve proposed matches."""
import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

from .fixtures import create_fixture
from .runner import run_benchmark
from .storage import AssetStore


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='visualsync', description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    media = commands.add_parser('import', help='Probe and register one source file')
    media.add_argument('path', type=Path)
    media.add_argument('--kind', choices=['audio','video'], required=True)
    media.add_argument('--database', type=Path, required=True)
    assets = commands.add_parser('assets', help='List persistent project assets')
    assets.add_argument('--database', type=Path, required=True)
    fixture = commands.add_parser('fixture', help='Create synthetic media in a NEW directory')
    fixture.add_argument('directory', type=Path)
    benchmark = commands.add_parser('benchmark', help='Run the known-pair anchored baseline')
    benchmark.add_argument('manifest', type=Path)
    benchmark.add_argument('--database', type=Path, required=True)
    benchmark.add_argument('--report', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'fixture':
            result = {'manifest': str(create_fixture(args.directory))}
        elif args.command == 'benchmark':
            result = run_benchmark(args.manifest, args.database, args.report)
        else:
            if args.command == 'import' and args.database.resolve() == args.path.resolve():
                raise ValueError('Database must not be source media')
            with AssetStore(args.database) as store:
                result = store.import_asset(args.path, args.kind) if args.command == 'import' else store.list_assets()
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f'visualsync: {exc}', file=sys.stderr)
        return 2
