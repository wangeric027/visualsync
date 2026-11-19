"""Performance reports must not turn short or incomplete runs into release claims."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packages/sync-core/src'))
from visualsync import performance


class PerformanceTests(unittest.TestCase):
    def test_memory_units_are_bytes_on_both_supported_platforms(self):
        self.assertEqual(performance.rss_bytes(1024,'Darwin'),1024)
        self.assertEqual(performance.rss_bytes(1024,'Linux'),1048576)

    def test_summary_separates_cold_warm_and_never_qualifies_demo(self):
        rows=[{'kind':kind,'complete':True,'analysis_seconds':seconds,'elapsed_seconds':seconds+1,
               'cache_hits':hits,'asset_count':5,'extracted_assets':5,'manifest_sha256':'a'*64,
               'model_signature':'model'} for kind,seconds,hits in
              [('cold',9,0),('cold',8,0),('cold',10,0),('seed',8,0),('warm',2,5)]]
        result=performance.summarize(rows)
        self.assertEqual(result['cold_analysis_seconds'],[9,8,10])
        self.assertEqual(result['warm_analysis_seconds'],[2])
        self.assertFalse(result['release_gate_eligible'])
        self.assertEqual(result['reference_gate'],'unvalidated')
        rows[0]['complete']=False
        self.assertFalse(performance.summarize(rows)['all_runs_complete'])

    def test_changed_workload_or_missing_warm_cache_cannot_count_as_valid_measurement(self):
        rows=[{'kind':kind,'complete':True,'analysis_seconds':1,'cache_hits':5 if kind=='warm' else 0,
               'asset_count':5,'extracted_assets':5,'manifest_sha256':'a'*64,'model_signature':'model'}
              for kind in ('cold','cold','cold','seed','warm')]
        self.assertTrue(performance.summarize(rows)['all_runs_complete'])
        rows[4]['cache_hits']=0
        summary=performance.summarize(rows)
        self.assertFalse(summary['all_runs_complete'])
        self.assertEqual(summary['warm_analysis_seconds'],[])
        rows[4]['cache_hits']=5; rows[1]['manifest_sha256']='b'*64
        summary=performance.summarize(rows)
        self.assertFalse(summary['all_runs_complete'])
        self.assertEqual(summary['cold_analysis_seconds'],[1,1])
        rows[1]['manifest_sha256']='a'*64; rows[2]['complete']=False
        self.assertEqual(performance.summarize(rows)['cold_analysis_seconds'],[1,1])

    def test_worker_refuses_changed_manifest_before_model_loading(self):
        from visualsync.fixtures import create_fixture
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); manifest=create_fixture(root/'media'); out=root/'run';out.mkdir()
            request={'directory':str(out),'manifest':str(manifest),'expected_manifest_sha256':'0'*64}
            self.assertEqual(performance._worker(request),1)
            row=json.loads((out/'measurement.json').read_text())
            self.assertIn('Manifest changed',row['error'])
            self.assertFalse((out/'project.sqlite3').exists())

    def test_failed_worker_keeps_diagnostics_and_reports_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            result=performance.run_profile(root/'missing.json',root/'models',root/'out')
            self.assertEqual(result.get('status'),'failed')
            self.assertFalse(result['all_runs_complete'])
            self.assertEqual(len(result['runs']),1)
            self.assertTrue(result['runs'][0]['error'])
            self.assertTrue((root/'out/1-cold/calls.prof').exists())
            self.assertEqual(json.loads((root/'out/summary.json').read_text()),result)

    def test_profile_refuses_existing_output_before_launching_work(self):
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory); marker=target/'keep'; marker.write_text('original')
            with self.assertRaises(FileExistsError):
                performance.run_profile(target/'missing.json',target/'models',target)
            self.assertEqual(marker.read_text(),'original')

class InferenceProfileTests(unittest.TestCase):
    def test_comparison_rejects_shape_mismatch_and_nonfinite_outputs(self):
        import numpy as np
        from visualsync import inference_profile
        reference=np.ones((2,4),np.float32)
        self.assertTrue(inference_profile.compare_embeddings(reference,reference)['within_tolerance'])
        changed=reference.copy(); changed[0,0]+=.1
        self.assertFalse(inference_profile.compare_embeddings(reference,changed)['within_tolerance'])
        for invalid in (np.ones((1,4)),np.full((2,4),np.nan)):
            with self.assertRaises(ValueError): inference_profile.compare_embeddings(reference,invalid)
