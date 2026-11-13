"""Synthetic source/host checks; capture never enables guards."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from baseline import enablement_snapshot as s
from baseline.tests.test_enablement_evidence import facts

class SnapshotTest(unittest.TestCase):
    def sources(self):
        f=facts();local={'local_head':f['local_head'],'remote_head':f['remote_head'],'heads_match':True,'clean_tracked_and_untracked':True,'remote_review_verified':False,'sandbox_review_verified':False,'inference_authorized':False}
        ci={k:f[k] for k in ('remote_head','base_sha','base_branch','merge_sha','merge_parents','checks')}
        review={'comment_id':42,'url':'synthetic','created_at':'now','review':f['review']}
        return f,local,ci,review
    def test_consistent_mock_sources_only_produce_snapshot(self):
        f,local,ci,review=self.sources()
        with patch.object(s.remote_snapshot,'observe',return_value=local),patch.object(s.content_snapshot,'collect',return_value=f['files']),patch.object(s,'environment',return_value=f['environment']),patch.object(s.ci_collector,'collect',return_value=ci),patch.object(s.manager_review,'fetch',return_value=review),patch.object(s.canary_source,'fetch',return_value=f['canary']):
            result=s.capture(42)
        self.assertEqual(result['snapshot'],f);self.assertNotIn('authorized',result)
    def test_changed_sources_fail_closed(self):
        f,local,ci,review=self.sources()
        for changed in ('head','files','ci','review','environment'):
            second=copy.deepcopy({'head':local,'files':f['files'],'ci':ci,'review':review,'environment':f['environment']}[changed])
            if changed=='head':second['local_head']='f'*40
            elif changed=='files':second[next(iter(second))]='f'*64
            elif changed=='ci':second['base_sha']='f'*40
            elif changed=='review':second['created_at']='later'
            else:second['os']='other'
            values={'head':[local,local],'files':[f['files'],f['files']],'ci':[ci,ci],'review':[review,review],'environment':[f['environment'],f['environment']]};values[changed][1]=second
            with self.subTest(changed=changed),patch.object(s.remote_snapshot,'observe',side_effect=values['head']),patch.object(s.content_snapshot,'collect',side_effect=values['files']),patch.object(s,'environment',side_effect=values['environment']),patch.object(s.ci_collector,'collect',side_effect=values['ci']),patch.object(s.manager_review,'fetch',side_effect=values['review']),patch.object(s.canary_source,'fetch',return_value=f['canary']):
                with self.assertRaisesRegex(ValueError,'changed during'):s.capture(42)
    def test_predownload_is_distinct_from_runtime(self):
        f,local,ci,review=self.sources();manifest='docs/experiments/F03-T04-model-manifest.json'
        del f['files'][manifest];del review['review']['files'][manifest]
        download_key='docs/evidence/F03-T04-local-download.json';del f['files'][download_key];del review['review']['files'][download_key]
        with patch.object(s.remote_snapshot,'observe',return_value=local),patch.object(s.content_snapshot,'collect',return_value=f['files']),patch.object(s,'environment',return_value=f['environment']),patch.object(s.ci_collector,'collect',return_value=ci),patch.object(s.manager_review,'fetch',return_value=review),patch.object(s.canary_source,'fetch',return_value=f['canary']):
            self.assertEqual(s.capture(42,stage='predownload')['stage'],'predownload')
            with self.assertRaisesRegex(ValueError,'missing required'):s.capture(42)
    def test_jdk_tree_content_changes_and_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'x').write_bytes(b'first');first=s._jdk_hash(p)
            (p/'x').write_bytes(b'second');self.assertNotEqual(first,s._jdk_hash(p))
            (p/'link').symlink_to('x')
            with self.assertRaisesRegex(ValueError,'symlink target'):s._jdk_hash(p)

class CanaryCaptureTest(SnapshotTest):
    def test_missing_or_changed_owner_canary_source_never_enables(self):
        f,local,ci,review=self.sources(); changed=copy.deepcopy(f['canary']);changed['sha256']='f'*64
        common=[patch.object(s.remote_snapshot,'observe',return_value=local),patch.object(s.content_snapshot,'collect',return_value=f['files']),patch.object(s,'environment',return_value=f['environment']),patch.object(s.ci_collector,'collect',return_value=ci),patch.object(s.manager_review,'fetch',return_value=review)]
        for p in common:p.start()
        try:
            with patch.object(s.canary_source,'fetch',side_effect=ValueError('missing canary')):
                with self.assertRaises(ValueError):s.capture(42)
            with patch.object(s.canary_source,'fetch',side_effect=[f['canary'],changed]):
                with self.assertRaisesRegex(ValueError,'changed during'):s.capture(42)
        finally:
            for p in reversed(common):p.stop()
