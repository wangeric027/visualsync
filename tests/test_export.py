import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync.storage import AssetStore
from visualsync.media import fingerprint


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.video=self.root/'picture.mkv'; self.audio=self.root/'sound.wav'; self.db=self.root/'project.sqlite3'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=64x48:rate=25:duration=1',
                        '-c:v','ffv1',str(self.video)],check=True)
        self.frames=b''.join((int(i%2000).to_bytes(3,'little',signed=True)+int(-i%1800).to_bytes(3,'little',signed=True)) for i in range(12000))
        with wave.open(str(self.audio),'wb') as f:
            f.setnchannels(2); f.setsampwidth(3); f.setframerate(8000); f.writeframes(self.frames)
        with AssetStore(self.db) as s:
            self.run=s.start_run('fixture')
            s.finish_run(self.run,{'assets':[{'id':i,'kind':k,'path':str(p),'sha256':fingerprint(p)} for i,k,p in [('v','video',self.video),('a','audio',self.audio)]], 'predictions':[], 'pair_evidence':[]})

    def tearDown(self): self.temp.cleanup()

    def review(self,offset='0',status='approved'):
        with AssetStore(self.db) as s: return s.save_manual_review(self.run,'v','a',offset,status)

    def export(self,name='out.mkv'):
        from visualsync.export import export_approved
        return export_approved(self.db,self.video,self.audio,self.root/name)

    def pcm(self,path):
        return subprocess.run(['ffmpeg','-v','error','-i',str(path),'-map','0:a:0','-f','s24le','-'],check=True,capture_output=True).stdout

    def test_signed_offsets_preserve_picture_and_exact_multichannel_samples(self):
        before=[fingerprint(self.video),fingerprint(self.audio)]
        for offset,start in [('1/4',2000),('-1/4',-2000),('0',0),('2',16000),('-2',-16000)]:
            self.review(offset); name=f'out{start}.mkv'; result=self.export(name)
            expected=(bytes(max(0,-start)*6)+self.frames[max(0,start)*6:])[:8000*6].ljust(8000*6,b'\0')
            self.assertEqual(self.pcm(self.root/name),expected)
            self.assertTrue(result['validation']['video_packets_preserved'])
            self.assertEqual(result['audio']['channels'],2)
            self.assertEqual(result['audio']['sample_width'],3)
            self.assertEqual(json.loads((self.root/(name+'.visualsync.json')).read_text()),result)
        self.assertEqual(before,[fingerprint(self.video),fingerprint(self.audio)])

    def test_approval_required_and_edit_revokes_export(self):
        with self.assertRaisesRegex(ValueError,'approv'): self.export()
        self.review('0','draft')
        with self.assertRaisesRegex(ValueError,'approv'): self.export()
        self.review(); self.review('1/10','draft')
        with self.assertRaisesRegex(ValueError,'approv'): self.export()
        with AssetStore(self.db) as s:
            self.assertEqual(s.list_decisions()[0]['offset'],'1/10')
            self.assertEqual(s.list_decisions()[0]['status'],'draft')

    def test_changed_sources_revoke_approval(self):
        self.review(); self.audio.write_bytes(self.audio.read_bytes()+b'changed')
        with self.assertRaisesRegex(ValueError,'changed'): self.export()
        self.assertFalse((self.root/'out.mkv').exists())

    def test_refuses_overwrite_and_unsupported_container(self):
        self.review(); self.export()
        before=fingerprint(self.root/'out.mkv')
        with self.assertRaises((ValueError,FileExistsError)): self.export()
        self.assertEqual(before,fingerprint(self.root/'out.mkv'))
        with self.assertRaisesRegex(ValueError,'container'): self.export('out.mp4')

    def test_rejected_pair_can_be_revisited_and_approved(self):
        self.review('-1/4','rejected'); self.review('-1/4','draft'); self.review('-1/4','approved')
        self.export()

    def test_invalid_offsets_and_incomplete_run_refused(self):
        for value in ('nan','inf','1/0','999999999'):
            with self.assertRaises(ValueError): self.review(value)
        with AssetStore(self.db) as s:
            running=s.start_run('incomplete')
            with self.assertRaises(ValueError): s.save_manual_review(running,'v','a','0','approved')

    def test_draft_is_not_treated_as_rejection_by_reanalysis(self):
        from visualsync.batch import _decisions
        from visualsync.manifest import AnalysisInput, Asset
        self.review('0','draft')
        inputs=AnalysisInput(tuple(Asset(i,k,p,fingerprint(p)) for i,k,p in [('v','video',self.video),('a','audio',self.audio)]),())
        with AssetStore(self.db) as s: decisions=s.list_decisions()
        self.assertEqual(_decisions(inputs,{'v','a'},decisions)[1],set())

    def test_mov_bframes_nonzero_pts_and_six_channels(self):
        other=self.root/'shifted.mov'
        subprocess.run(['ffmpeg','-v','error','-i',str(self.video),'-vf','setpts=PTS+2/TB','-c:v','libx264','-bf','2',str(other)],check=True)
        self.video=other
        with wave.open(str(self.audio),'wb') as f:
            f.setnchannels(6); f.setsampwidth(2); f.setframerate(8000)
            f.writeframes(b''.join((i*100).to_bytes(2,'little') for i in range(6))*8000)
        with AssetStore(self.db) as s:
            self.run=s.start_run('shifted')
            s.finish_run(self.run,{'assets':[{'id':i,'kind':k,'path':str(p),'sha256':fingerprint(p)} for i,k,p in [('v','video',self.video),('a','audio',self.audio)]]})
        self.review('1/16000')
        result=self.export('shifted-output.mov')
        self.assertEqual(result['video_origin'],'2')
        self.assertEqual(result['audio']['channels'],6)
        self.assertEqual(result['audio']['sample_width'],2)
        self.assertEqual(result['audio']['offset_samples'],0)

    def test_explicit_channel_layout_is_preserved_or_container_refused(self):
        from visualsync.media import probe
        for layout in ('5.1(side)','quad','3.0(back)'):
            named=self.root/(layout.replace('/','-')+'.wav')
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',f'anullsrc=r=8000:cl={layout}',
                            '-t','1','-c:a','pcm_s24le',str(named)],check=True)
            self.audio=named
            with AssetStore(self.db) as s:
                self.run=s.start_run(layout)
                s.finish_run(self.run,{'assets':[{'id':i,'kind':k,'path':str(p),'sha256':fingerprint(p)} for i,k,p in [('v','video',self.video),('a','audio',self.audio)]]})
            self.review()
            with self.assertRaisesRegex(ValueError,'layout'):
                self.export(layout+'.mkv')
            self.assertFalse((self.root/(layout+'.mkv')).exists())
            with AssetStore(self.db) as s: s.save_manual_review(self.run,'v','a','0','rejected')

    def test_source_change_during_output_hash_is_caught_before_publication(self):
        from unittest.mock import patch
        from visualsync import export
        self.review(); original=export.fingerprint; changed=False
        def hashing(path):
            nonlocal changed
            digest=original(path)
            if Path(path).name=='output.mkv' and not changed:
                changed=True; self.audio.write_bytes(self.audio.read_bytes()+b'changed')
            return digest
        with patch.object(export,'fingerprint',side_effect=hashing):
            with self.assertRaisesRegex(ValueError,'changed'): self.export()
        self.assertTrue(changed); self.assertFalse((self.root/'out.mkv').exists())

    def test_publication_works_without_hardlink_support(self):
        import errno
        from unittest.mock import patch
        self.review()
        with patch('os.link',side_effect=OSError(errno.EOPNOTSUPP,'Hard links not supported')):
            self.export()
        self.assertTrue((self.root/'out.mkv').is_file())

    def test_interruption_after_manifest_can_resume_without_overwriting(self):
        import os
        from visualsync import export
        self.assertTrue(hasattr(export,'publish_exclusive'),'An exclusive, recoverable publication operation is required')
        self.review()
        script='''
import os,sys
from pathlib import Path
from visualsync import export
original=export.publish_exclusive
def interrupted(source,destination):
 original(source,destination)
 if str(destination).endswith('.visualsync.json'): os._exit(77)
export.publish_exclusive=interrupted
export.export_approved(*map(Path,sys.argv[1:]))
'''
        result=subprocess.run([sys.executable,'-c',script,str(self.db),str(self.video),str(self.audio),str(self.root/'out.mkv')],
            env={**os.environ,'PYTHONPATH':str(Path(__file__).resolve().parents[1]/'packages/sync-core/src')},capture_output=True)
        self.assertEqual(result.returncode,77,result.stderr.decode())
        self.assertFalse((self.root/'out.mkv').exists())
        manifest=self.root/'out.mkv.visualsync.json'; self.assertTrue(manifest.exists()); original=manifest.read_bytes()
        self.export()
        self.assertEqual(original,manifest.read_bytes()); self.assertTrue((self.root/'out.mkv').is_file())
        with self.assertRaises(FileExistsError): self.export()
