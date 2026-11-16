"""Headless developer CLI. Does not export media or approve proposed matches."""
import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

from .fixtures import create_fixture
from .runner import run_benchmark, _write_report
from .storage import AssetStore, protect_sources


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
    fixture.add_argument('--slate', action='store_true', help='Generate hinged-slate fixtures')
    benchmark = commands.add_parser('benchmark', help='Run the known-pair anchored baseline')
    benchmark.add_argument('manifest', type=Path)
    benchmark.add_argument('--database', type=Path, required=True)
    benchmark.add_argument('--report', type=Path, required=True)
    benchmark.add_argument('--method', choices=['baseline','slate'], default='baseline')
    slate = commands.add_parser('slate', help='Analyze a known video/WAV pair with visual slate detection')
    slate.add_argument('video', type=Path)
    slate.add_argument('audio', type=Path)
    slate.add_argument('--channel', type=int, default=0)
    slate.add_argument('--roi', type=float, nargs=4, metavar=('X','Y','WIDTH','HEIGHT'))
    slate.add_argument('--report', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'fixture':
            if args.slate:
                from .slate import require_slate
                require_slate()
                from .slate_fixtures import create_slate_fixture
                result = {'manifest': str(create_slate_fixture(args.directory))}
            else:
                result = {'manifest': str(create_fixture(args.directory))}
        elif args.command == 'benchmark':
            result = run_benchmark(args.manifest, args.database, args.report, args.method)
        elif args.command == 'slate':
            if args.report is not None:
                target=args.report.resolve()
                if target in (args.video.resolve(),args.audio.resolve()):
                    raise ValueError('Report must not overwrite source media')
                if target.exists():
                    raise FileExistsError(f'Report already exists: {target}')
            from .slate import analyze_paths
            result=analyze_paths(args.video,args.audio,args.channel,args.roi)
            if args.report is not None:
                target.parent.mkdir(parents=True,exist_ok=True)
                _write_report(target,result)
        else:
            if args.command == 'import':
                protect_sources(args.database, [args.path])
            with AssetStore(args.database) as store:
                result = store.import_asset(args.path, args.kind) if args.command == 'import' else store.list_assets()
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f'visualsync: {exc}', file=sys.stderr)
        return 2
