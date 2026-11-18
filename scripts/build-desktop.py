"""Build an offline macOS runtime; run with the project's desktop+speech environment."""
from pathlib import Path
import shutil
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
target=root/'apps/desktop/src-tauri'
for name in ('ffmpeg','ffprobe'):
    if not shutil.which(name): raise SystemExit(f'{name} is required to build the desktop runtime')
args=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--name','visualsync-sidecar',
      '--distpath',str(root/'build/sidecar-dist'),'--workpath',str(root/'build/sidecar-work'),
      '--specpath',str(root/'build'),'--paths',str(root/'packages/sync-core/src'),
      '--collect-all','python_speech_features','--collect-all','webrtcvad',
      '--hidden-import','visualsync._slate_decode','--hidden-import','visualsync.batch',
      '--hidden-import','uvicorn.logging','--hidden-import','uvicorn.loops.auto','--hidden-import','uvicorn.protocols.http.auto',
      '--hidden-import','uvicorn.lifespan.on','--exclude-module','tkinter','--exclude-module','pytest',
      '--add-binary',f"{shutil.which('ffmpeg')}:.",'--add-binary',f"{shutil.which('ffprobe')}:.",str(root/'scripts/sidecar-entry.py')]
for distribution in ('visualsync','numpy','opencv-python-headless','av','torch','scipy','python_speech_features','webrtcvad-wheels'):
    args[3:3]=['--copy-metadata',distribution]
subprocess.run(args,cwd=root,check=True)
runtime=target/'runtime'
if runtime.exists(): shutil.rmtree(runtime)
shutil.copytree(root/'build/sidecar-dist/visualsync-sidecar',runtime,symlinks=True)
print(f'Offline runtime ready: {runtime}')
