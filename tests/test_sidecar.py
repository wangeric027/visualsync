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
            p=subprocess.Popen([sys.executable,'-m','visualsync.sidecar'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
            try:
                token='test-sidecar-secret-12345678901234567890'
                p.stdin.write((json.dumps({'token':token,'workspace':root})+'\n').encode()); p.stdin.flush()
                self.assertTrue(select.select([p.stdout],[],[],10)[0],'No startup handshake')
                line=p.stdout.readline()
                if not line: self.fail(p.stderr.read().decode())
                ready=json.loads(line)
                self.assertNotIn(token,line.decode()); self.assertGreater(ready['port'],0)
                req=Request(f"http://127.0.0.1:{ready['port']}/state",headers={'Authorization':'Bearer '+token})
                import time
                for attempt in range(30):
                    try:
                        with urlopen(req,timeout=1) as response: self.assertIsNone(json.load(response)['project'])
                        break
                    except OSError:
                        if attempt==29: raise
                        time.sleep(.1)
                p.stdin.close(); self.assertEqual(p.wait(timeout=5),0)
            finally:
                if p.poll() is None: p.kill(); p.wait()
                p.stdout.close(); p.stderr.close()

    def test_frozen_decoder_command_dispatch(self):
        from unittest.mock import patch
        from visualsync.slate_video import decoder_command
        with patch.object(sys,'frozen',True,create=True):
            self.assertEqual(decoder_command(Path('/a.mov'),'bgr24'),[sys.executable,'--decode','/a.mov','bgr24'])
