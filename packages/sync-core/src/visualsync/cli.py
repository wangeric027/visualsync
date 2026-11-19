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
    benchmark.add_argument('--method', choices=['baseline','slate','speech','batch'], default='baseline')
    benchmark.add_argument('--models', type=Path)
    benchmark.add_argument('--max-offset', type=float, default=30)
    benchmark.add_argument('--top-k', type=int, default=5)
    benchmark.add_argument('--channel', type=int, default=0)
    benchmark.add_argument('--with-slate', action='store_true')
    slate = commands.add_parser('slate', help='Analyze a known video/WAV pair with visual slate detection')
    slate.add_argument('video', type=Path)
    slate.add_argument('audio', type=Path)
    slate.add_argument('--channel', type=int, default=0)
    slate.add_argument('--roi', type=float, nargs=4, metavar=('X','Y','WIDTH','HEIGHT'))
    slate.add_argument('--report', type=Path)
    speech = commands.add_parser('speech', help='Analyze a known silent video/external WAV speech pair')
    speech.add_argument('video', type=Path)
    speech.add_argument('audio', type=Path)
    speech.add_argument('--models', type=Path, required=True)
    speech.add_argument('--channel', type=int, default=0)
    speech.add_argument('--max-offset', type=float, default=30, help='Search +/- seconds, at most 300')
    speech.add_argument('--cache', type=Path, help='Optional local feature cache; omit for cold analysis')
    speech.add_argument('--report', type=Path)
    models = commands.add_parser('models', help='Explicit model setup (network access only during install)')
    models.add_argument('action', choices=['install','verify'])
    models.add_argument('directory', type=Path)
    match = commands.add_parser('match', help='Match unordered video/WAV folders, with unmatched outcomes')
    match.add_argument('--videos', type=Path, required=True)
    match.add_argument('--audio', type=Path, required=True)
    match.add_argument('--models', type=Path, required=True)
    match.add_argument('--database', type=Path, required=True)
    match.add_argument('--report', type=Path, required=True)
    match.add_argument('--channel', type=int, default=0)
    match.add_argument('--max-offset', type=float, default=30)
    match.add_argument('--top-k', type=int, default=5)
    match.add_argument('--cache', type=Path)
    match.add_argument('--with-slate', action='store_true')
    profile = commands.add_parser('profile', help='Three isolated cold runs and a separate seed/warm profile')
    profile.add_argument('manifest', type=Path)
    profile.add_argument('--models', type=Path, required=True)
    profile.add_argument('--output', type=Path, required=True, help='New output directory')
    profile.add_argument('--channel', type=int, default=0)
    profile.add_argument('--max-offset', type=float, default=30)
    profile.add_argument('--top-k', type=int, default=5)
    profile.add_argument('--with-slate', action='store_true')
    decide = commands.add_parser('decide', help='Explicitly approve or reject a saved batch candidate; no export')
    decide.add_argument('--database', type=Path, required=True)
    decide.add_argument('--run-id', required=True)
    decide.add_argument('--video', required=True, help='Video asset ID from the report')
    decide.add_argument('--audio', required=True, help='Audio asset ID from the report')
    decide.add_argument('--status', choices=['approved','rejected'], required=True)
    decide.add_argument('--offset', help='Optional manually reviewed source offset in seconds or rational form')
    args = parser.parse_args(argv)
    try:
        if args.command == 'profile':
            from .performance import run_profile
            result=run_profile(args.manifest,args.models,args.output,args.channel,args.max_offset,args.top_k,args.with_slate)
        elif args.command == 'match':
            from .batch_runner import discover_assets, run_batch
            inputs,ignored=discover_assets(args.videos,args.audio)
            result=run_batch(inputs,args.database,args.report,args.models,args.channel,args.max_offset,
                             args.top_k,args.cache,args.with_slate,ignored_files=ignored)
        elif args.command == 'decide':
            if not args.database.is_file(): raise ValueError('Project database does not exist')
            with AssetStore(args.database) as store:
                result=store.decide(args.run_id,args.video,args.audio,args.status,args.offset)
        elif args.command == 'models':
            from .speech_models import install_models, ModelBundle
            if args.action == 'install': result=install_models(args.directory)
            else:
                bundle=ModelBundle(args.directory)
                result={'directory':str(bundle.directory),'sha256':bundle.hashes,'signature':bundle.signature}
        elif args.command == 'fixture':
            if args.slate:
                from .slate import require_slate
                require_slate()
                from .slate_fixtures import create_slate_fixture
                result = {'manifest': str(create_slate_fixture(args.directory))}
            else:
                result = {'manifest': str(create_fixture(args.directory))}
        elif args.command == 'benchmark':
            result = run_benchmark(args.manifest, args.database, args.report, args.method, args.models, args.max_offset, args.top_k, args.channel, args.with_slate)
        elif args.command in ('slate','speech'):
            if args.report is not None:
                target=args.report.resolve()
                if target in (args.video.resolve(),args.audio.resolve()):
                    raise ValueError('Report must not overwrite source media')
                if target.exists():
                    raise FileExistsError(f'Report already exists: {target}')
            if args.command == 'slate':
                from .slate import analyze_paths
                result=analyze_paths(args.video,args.audio,args.channel,args.roi)
            else:
                from .speech import analyze_paths
                result=analyze_paths(args.video,args.audio,args.models,args.channel,args.max_offset,args.cache)
            if args.report is not None:
                target.parent.mkdir(parents=True,exist_ok=True)
                _write_report(target,result)
        else:
            if args.command == 'import':
                protect_sources(args.database, [args.path])
            with AssetStore(args.database) as store:
                result = store.import_asset(args.path, args.kind) if args.command == 'import' else store.list_assets()
        print(json.dumps(result, indent=2, allow_nan=False))
        return 2 if isinstance(result,dict) and result.get("status") in ("partial","failed") else 0
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f'visualsync: {exc}', file=sys.stderr)
        return 2
