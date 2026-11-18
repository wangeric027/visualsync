import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest
from urllib.request import Request, urlopen
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))

class SidecarTests(unittest.TestCase):
    def test_managed_start_uses_ephemeral_port_and_stops_on_parent_pipe_close(self):
        with tempfile.TemporaryDirectory() as root:
            env=dict(os.environ,PYTHONPATH=str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
            script='import asyncio,uvicorn; original=uvicorn.Server.startup\nasync def delayed(self,*a,**k):\n await asyncio.sleep(.5)\n await original(self,*a,**k)\n from pathlib import Path\n import sys\n Path(sys.argv[1]).write_text("ready")\nuvicorn.Server.startup=delayed\nfrom visualsync.sidecar import main\nmain()'
            p=subprocess.Popen([sys.executable,'-c',script,str(Path(root)/'server-ready')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
            try:
                token='test-sidecar-secret-12345678901234567890'
                p.stdin.write((json.dumps({'token':token,'workspace':root})+'\n').encode()); p.stdin.flush()
                self.assertTrue(select.select([p.stdout],[],[],10)[0],'No startup handshake')
                line=p.stdout.readline()
                if not line: self.fail(p.stderr.read().decode())
                self.assertTrue((Path(root)/'server-ready').exists(),'Handshake arrived before HTTP startup completed')
                ready=json.loads(line)
                self.assertNotIn(token,line.decode()); self.assertGreater(ready['port'],0)
                req=Request(f"http://127.0.0.1:{ready['port']}/state",headers={'Authorization':'Bearer '+token})
                with urlopen(req,timeout=1) as response: self.assertIsNone(json.load(response)['project'])
                p.stdin.close(); self.assertEqual(p.wait(timeout=5),0)
            finally:
                if p.poll() is None: p.kill(); p.wait()
                p.stdout.close(); p.stderr.close()

    def test_frozen_decoder_command_dispatch(self):
        from unittest.mock import patch
        from visualsync.slate_video import decoder_command
        with patch.object(sys,'frozen',True,create=True):
            self.assertEqual(decoder_command(Path('/a.mov'),'bgr24'),[sys.executable,'--decode','/a.mov','bgr24'])
