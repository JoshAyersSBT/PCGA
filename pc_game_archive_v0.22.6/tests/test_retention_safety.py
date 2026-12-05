import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1];sys.path.insert(0,str(HERE))
import patch as patch_tier
sys.path.insert(0,str(HERE/"components"))
import storage_activity
spec=importlib.util.spec_from_loader('retention_test',__import__('importlib.machinery').machinery.SourceFileLoader('retention_test',str(HERE/'references/pcga-compression-retention')))
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)

class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name);self.root=self.base/'archive';self.root.mkdir()
        self.e=r.load(HERE/'references/pcga-low-loss-encode','retention_test_engine');self.e.MIN_AGE=0
        tierfile=self.base/'tier.py';tierfile.write_text(patch_tier.tier((HERE/'references/pcga-low-loss-tier').read_text()))
        self.t=r.load(tierfile,'retention_test_tier');self.t.NAS_MOUNT=self.base/'nas';self.t.NAS_MOUNT.mkdir();self.t.NAS_LOCK=self.base/'nas.lock'
        self.endpoint={'protocol':'smb','host':'fixture','share':'originals','base_dir':'PCGA','mount_source':'//fixture/originals'}
        self.mount_patch=patch.object(self.t,'mount_details',side_effect=lambda:(self.t.NAS_MOUNT/'PCGA/media/cold-archive/low-loss-masters',dict(self.endpoint)));self.mount=self.mount_patch.start()
        self.patches=[patch.object(storage_activity,"STATE",self.base/"activity"),patch.object(r,'STATE',self.base/'retention'),patch.object(r,'QUEUE',self.base/'queue')]
        for p in self.patches:p.start()
        r.QUEUE.mkdir();self.source='movies/film.mkv';self.live,self.staged,self.record,self.master=self.e.locations(self.root,self.source)
        self.raw=b'original-high-quality-data'*10000;self.encoded=b'encoded-HEVC'*1000
        for p,data in [(self.live,self.encoded),(self.master,self.raw)]:p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        self.meta={'schema':1,'state':'published','source':self.source,'codec':'hevc','source_bytes':len(self.raw),'encoded_bytes':len(self.encoded),'source_sha256':hashlib.sha256(self.raw).hexdigest(),'encoded_sha256':hashlib.sha256(self.encoded).hexdigest(),'source_mtime_ns':self.master.stat().st_mtime_ns}
        self.e.save_record(self.record,self.meta)
        self.job={'id':'test-job','source':self.source,'state':'published','created_at':1,'finished_at':2,'settings':{'codec':'hevc'},'fingerprint':[len(self.raw),self.meta['source_mtime_ns']]}
        self.jobs=[self.job];self.write_queue()
        metadata={'streams':[{'codec_type':'video','codec_name':'h264','width':640,'height':360,'pix_fmt':'yuv420p'}],'format':{'duration':'6'}}
        def probe(path):
            value=copy.deepcopy(metadata)
            if path==self.live:value['streams'][0]['codec_name']='hevc'
            return value
        self.probe=patch.object(self.e,'probe',side_effect=probe);self.probe.start()
        self.policy=self.save(True,True)
    def tearDown(self):
        self.probe.stop();self.mount_patch.stop()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def write_queue(self):(r.QUEUE/'state.json').write_text(json.dumps({'jobs':{j['id']:j for j in self.jobs}}))
    def save(self,enabled,completed,revision=None):
        if revision is None:
            with r.transaction(False) as d:revision=d['revision']
        r.rpc({'operation':'save','settings':{'enabled':enabled,'include_completed':completed},'revision':revision,'confirm':True},self.t)
        with r.transaction(False) as d:return copy.deepcopy(d)
    def run_worker(self):r.tick(self.e,self.t,self.root)
    def item(self):return r.rpc({'operation':'state'},self.t)['items'][0]
    def assert_retained(self):self.assertTrue(self.master.exists());self.assertNotEqual(self.item()['state'],'offloaded')

    def test_verified_nas_copy_precedes_local_removal_and_restore_is_supported(self):
        original=self.master.read_bytes();self.run_worker()
        self.assertFalse(self.master.exists());self.assertEqual(self.live.read_bytes(),self.encoded)
        receipt=self.t.read_json(self.t.paths(self.root,Path(self.source))[3]);remote=self.t.NAS_MOUNT/receipt['remote_relpath']
        self.assertEqual(remote.read_bytes(),original);self.assertEqual(self.item()['reclaimed_bytes'],len(original))
        self.assertEqual(self.t.restore(self.root,self.source)['state'],'restored');self.assertEqual(self.master.read_bytes(),original)
        self.run_worker();self.assertTrue(self.master.exists(),'an explicitly restored master is not automatically deleted again')

    def test_staged_failed_skipped_and_av1_jobs_never_remove_originals(self):
        for state,codec in [('encoded','hevc'),('error','hevc'),('skipped','hevc'),('encoding','hevc'),('published','av1')]:
            self.job.update(state=state,settings={'codec':codec});self.write_queue();self.run_worker();self.assertTrue(self.master.exists())
        self.assertEqual(r.rpc({'operation':'state'},self.t)['items'],[])

    def test_nas_unavailable_waits_without_touching_original(self):
        self.mount.side_effect=ValueError('NAS not mounted');self.run_worker();self.assertTrue(self.master.exists())
        with r.transaction(False) as d:self.assertEqual(d['worker']['state'],'waiting_nas')

    def test_modified_playable_copy_blocks_cleanup(self):
        self.live.write_bytes(b'corrupted');self.run_worker();self.assert_retained()

    def test_modified_original_blocks_cleanup(self):
        self.master.write_bytes(b'corrupted');self.run_worker();self.assert_retained()

    def test_existing_different_nas_bytes_are_not_overwritten(self):
        remote=self.t.remote_path(self.t.mount_details()[0],Path(self.source))
        remote.parent.mkdir(parents=True);remote.write_bytes(b'unrelated');self.run_worker();self.assert_retained();self.assertEqual(remote.read_bytes(),b'unrelated')

    def test_no_nas_space_retains_local_master(self):
        with patch.object(self.t.shutil,'disk_usage',return_value=types.SimpleNamespace(free=0)):self.run_worker()
        self.assert_retained()

    def test_policy_disabled_during_copy_retains_original(self):
        copy_file=self.t.copy_verified
        def transfer(*args):copy_file(*args);self.save(False,True)
        with patch.object(self.t,'copy_verified',side_effect=transfer):self.run_worker()
        self.assert_retained()

    def test_playable_copy_changed_during_nas_transfer_retains_original(self):
        copy_file=self.t.copy_verified
        def transfer(*args):copy_file(*args);self.live.write_bytes(b'changed while copying')
        with patch.object(self.t,'copy_verified',side_effect=transfer):self.run_worker()
        self.assert_retained()

    def test_policy_disabled_during_final_checksum_retains_original(self):
        checksum=self.e.checksum
        def verify(path,*args):
            if path==self.live:self.save(False,True)
            return checksum(path,*args)
        with patch.object(self.e,'checksum',side_effect=verify):self.run_worker()
        self.assert_retained()

    def test_remounted_nas_retains_original(self):
        copy_file=self.t.copy_verified
        def transfer(*args):copy_file(*args);self.endpoint['host']='different'
        with patch.object(self.t,'copy_verified',side_effect=transfer):self.run_worker()
        self.assert_retained()

    def test_job_manifest_generation_mismatch_retains_original(self):
        self.job['fingerprint'][1]+=1;self.write_queue();self.run_worker();self.assert_retained()

    def test_symlinked_master_and_escaping_job_are_rejected(self):
        self.master.unlink();outside=self.base/'outside.mkv';outside.write_bytes(self.raw);self.master.symlink_to(outside)
        self.run_worker();self.assertTrue(self.master.is_symlink());self.assertEqual(outside.read_bytes(),self.raw)
        self.job['source']='../outside.mkv';self.write_queue();self.run_worker();self.assertEqual(outside.read_bytes(),self.raw)

    def test_source_cleanup_can_coexist_with_other_encoding_shared_storage_lock(self):
        with self.e.lock(self.root,shared=True):self.run_worker()
        self.assertFalse(self.master.exists())

    def test_interrupted_after_unlink_recovers_verified_nas_receipt_idempotently(self):
        atomic=self.t.atomic_json
        def crash(path,value):
            if value.get('state')=='offloaded':raise OSError('simulated power interruption')
            return atomic(path,value)
        with patch.object(self.t,'atomic_json',side_effect=crash):self.run_worker()
        self.assertFalse(self.master.exists())
        with r.transaction() as d:d['items'][self.job['id']]['retry_after']=0
        self.run_worker();self.assertEqual(self.item()['state'],'offloaded')
        self.assertEqual(self.item()['reclaimed_bytes'],len(self.raw))

    def test_scope_excludes_prior_completed_jobs_without_explicit_selection(self):
        self.save(False,False);self.save(True,False);self.run_worker();self.assertTrue(self.master.exists())
        self.job['state']='queued';self.write_queue();self.save(False,False);self.save(True,False)
        self.job['state']='published';self.write_queue();self.run_worker();self.assertFalse(self.master.exists())

    def test_save_requires_confirmation_and_revision(self):
        for request in [{'revision':self.policy['revision'],'settings':{'enabled':True,'include_completed':True}}, {'revision':-1,'confirm':True,'settings':{'enabled':True,'include_completed':True}}]:
            with self.assertRaises(ValueError):r.rpc(dict(request,operation='save'),self.t)

    def test_real_hevc_encode_publish_nas_copy_restore(self):
        available=bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))
        if not available:
            if os.environ.get('PCGA_REQUIRE_NATIVE_RETENTION')=='1':self.fail('FFmpeg and FFprobe are required for native retention validation')
            self.skipTest('FFmpeg/FFprobe unavailable in this local environment; appliance preflight requires them')
        self.probe.stop();self.live.unlink();self.master.unlink();self.record.unlink()
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=640x360:rate=24','-t','6','-c:v','ffv1','-threads','1',str(self.live)],check=True,timeout=90)
        self.e.PROFILES['hevc']['balanced']=('libx265','20','ultrafast');original=self.e.checksum(self.live)
        identity=[self.live.stat().st_size,self.live.stat().st_mtime_ns]
        self.assertEqual(self.e.encode(self.root,self.source,'hevc',min_savings=0,threads=1)['state'],'encoded')
        with patch.object(self.e,'refresh_jellyfin'):self.e.publish(self.root,self.source)
        self.job['fingerprint']=identity;self.write_queue();self.run_worker();self.assertFalse(self.master.exists())
        self.t.restore(self.root,self.source);self.assertEqual(self.e.checksum(self.master),original)

if __name__=='__main__':unittest.main()
