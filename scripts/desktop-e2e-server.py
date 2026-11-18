"""Isolated real-service fixtures for browser tests; never reads user projects."""
import json
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.desktop import create_app
from visualsync.fixtures import create_fixture
import uvicorn
with tempfile.TemporaryDirectory(prefix='visualsync-e2e-') as temp:
    root=Path(temp).resolve()
    create_fixture(root/'media')
    token='visualsync-e2e-session-secret-123456789'
    (Path(__file__).resolve().parents[1]/'apps/desktop/test-context.json').write_text(json.dumps({'root':str(root),'url':'http://127.0.0.1:1421','token':token}))
    uvicorn.run(create_app(token,root/'workspace',development=True),host='127.0.0.1',port=1421,log_level='error')
