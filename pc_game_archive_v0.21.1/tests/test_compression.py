import ast
import contextlib
import copy
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

# Production is Linux-only. Windows test runs use native byte-range locks.
if sys.platform=='win32':
    import msvcrt
    def flock(fd,operation):
        if hasattr(fd,'fileno'):fd=fd.fileno()
        os.lseek(fd,0,0)
        msvcrt.locking(fd,msvcrt.LK_NBLCK if operation&4 else msvcrt.LK_LOCK,1)
    sys.modules['fcntl']=types.SimpleNamespace(flock=flock,LOCK_EX=2,LOCK_NB=4)

ROOT=Path(__file__).resolve().parents[1]
def load(path,name):
    spec=importlib.util.spec_from_loader(name,importlib.machinery.SourceFileLoader(name,str(path)))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

c=load(ROOT/'components/pcga-compression','compression_tests')
installer=load(ROOT/'install.py','compression_installer')


class CompressionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name)
        self.engine=load(ROOT/'references/pcga-low-loss-encode','compression_test_encoder')
        if sys.platform=='win32':
            original=self.engine.relative_file
            self.engine.relative_file=lambda value:original(value.as_posix() if isinstance(value,Path) else value)
        self.tier=load(ROOT/'references/pcga-low-loss-tier','compression_test_tier')
        if sys.platform=='win32':self.tier.sync_dir=lambda path:None
        self.root=self.base/'archive';self.root.mkdir();self.library=self.root/'media/library/movies';self.library.mkdir(parents=True)
        self.rootfile=self.base/'root';self.rootfile.write_text(str(self.root));self.engine.ROOT_FILE=self.rootfile;self.engine.MIN_AGE=0
        self.tier.NAS_MOUNT=self.base/'nas';self.tier.NAS_MOUNT.mkdir();self.tier.NAS_LOCK=self.base/'nas.lock'
        self.state=patch.object(c,'STATE',self.base/'state');self.state.start()
        self.encoder=patch.object(self.engine,'encoder_available',return_value=True);self.encoder.start()
        self.meta={'streams':[{'codec_type':'video','codec_name':'h264','pix_fmt':'yuv420p','width':1920,'height':1080}], 'format':{'duration':'120'}}
        self.probe=patch.object(self.engine,'probe',return_value=self.meta);self.probe.start()
        self.endpoint={'base_dir':'PCGA','host':'test','share':'test','protocol':'smb','mount_source':'//test/test'}
        self.mount=patch.object(self.tier,'mount_details',return_value=(self.tier.NAS_MOUNT,self.endpoint));self.mount.start()

    def tearDown(self):
        self.mount.stop();self.probe.stop();self.encoder.stop();self.state.stop();self.temp.cleanup()

    def file(self,name='one.mkv'):
        path=self.library/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'original-data'*100000);return path

    def rpc(self,operation,**kwargs):return c.rpc(dict(operation=operation,**kwargs),self.engine,self.tier)
    def job(self,path,**settings):
        with c.transaction() as data:
            c.enqueue(data,{'source':path.relative_to(self.root/'media/library').as_posix(),'fingerprint':c.fingerprint(path)},c.normalize(settings),'bulk')
            return copy.deepcopy(next(reversed(data['jobs'].values())))
    def stored(self,job):
        with c.transaction() as data:return copy.deepcopy(data['jobs'][job['id']])

    def test_validation_and_settings_conflict(self):
        for settings in ({'codec':'bad'},{'min_gib':-1},{'min_gib':float('nan')},{'backup_raw':'true'},{'library':'../movies'}):
            with self.assertRaises(ValueError):c.normalize(settings)
        result=self.rpc('save',settings={},revision=0)
        self.assertEqual(result['revision'],1)
        with self.assertRaisesRegex(ValueError,'elsewhere'):self.rpc('save',settings={'enabled':True},revision=0)
        self.assertFalse(self.rpc('state')['settings']['enabled'])

    def test_status_poll_does_not_rewrite_settings(self):
        self.rpc('save',settings={},revision=0)
        state=c.STATE/'state.json';before=state.stat().st_mtime_ns
        self.rpc('state');self.rpc('state')
        self.assertEqual(state.stat().st_mtime_ns,before)

    def test_enabling_defaults_excludes_existing_library(self):
        old=self.file('old.mkv')
        self.rpc('save',settings={'enabled':True},revision=0)
        c.ingest_scan(self.engine,self.root)
        self.assertEqual(self.rpc('state')['jobs'],[])
        new=self.file('new.mkv');c.ingest_scan(self.engine,self.root);c.ingest_scan(self.engine,self.root)
        jobs=self.rpc('state')['jobs'];self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]['source'],'movies/new.mkv');self.assertEqual(jobs[0]['origin'],'ingest')

    def test_preview_filters_estimates_and_queue_snapshot(self):
        path=self.file();self.file('other.mkv')
        result=self.rpc('preview',settings={'name':'one','min_height':1080})
        with c.transaction() as data:plan=copy.deepcopy(data['plans'][result['plan_id']])
        summary=c.analyse(self.engine,self.root,plan)
        self.assertEqual(summary['count'],1);self.assertGreater(summary['estimated_saved'],0)
        self.assertLess(summary['estimated_saved'],summary['source_bytes'])
        with c.transaction() as data:data['plans'][plan['id']].update(summary,state='ready')
        with self.assertRaises(ValueError):self.rpc('queue',plan_id=plan['id'])
        self.assertEqual(self.rpc('queue',plan_id=plan['id'],confirm=True)['queued'],1)
        with self.assertRaises(ValueError):self.rpc('queue',plan_id=plan['id'],confirm=True)

    def test_already_compressed_and_hdr_are_not_blindly_reencoded(self):
        self.file()
        plan={'id':'test','settings':c.normalize({})}
        with patch.object(self.engine,'probe',return_value={'streams':[dict(self.meta['streams'][0],codec_name='hevc')],'format':self.meta['format']}):
            self.assertEqual(c.analyse(self.engine,self.root,plan)['count'],0)
        with patch.object(self.engine,'probe',return_value={'streams':[dict(self.meta['streams'][0],color_transfer='smpte2084')],'format':self.meta['format']}):
            self.assertEqual(c.analyse(self.engine,self.root,plan)['count'],0)

    def test_changed_source_is_never_encoded(self):
        path=self.file();job=self.job(path);path.write_bytes(b'changed')
        with patch.object(self.engine,'encode') as encode:c.process(self.engine,self.tier,self.root,job)
        encode.assert_not_called();self.assertEqual(self.stored(job)['state'],'error')

    def test_absent_nas_waits_without_encoding(self):
        path=self.file();original=path.read_bytes();job=self.job(path,backup_raw=True)
        with patch.object(self.tier,'mount_details',side_effect=ValueError('NAS is not mounted')),patch.object(self.engine,'encode') as encode:
            c.process(self.engine,self.tier,self.root,job)
        encode.assert_not_called();self.assertEqual(path.read_bytes(),original);self.assertEqual(self.stored(job)['state'],'waiting_nas')

    def test_backup_verified_before_encode_and_original_retained(self):
        path=self.file();original=path.read_bytes();job=self.job(path,backup_raw=True)
        def encode(*args,**kwargs):
            self.assertEqual(self.stored(job)['backup']['sha256'],self.engine.checksum(path))
            backups=list((self.tier.NAS_MOUNT/'PCGA/media/raw-backups').rglob('*.mkv.*'))
            self.assertEqual(len(backups),1);self.assertEqual(backups[0].read_bytes(),original)
            kwargs['progress']({'state':'encoding','percent':42.5})
            self.assertEqual(self.stored(job)['percent'],42.5)
            return {'ok':True,'state':'skipped','detail':'minimum savings not met'}
        with patch.object(self.engine,'encode',side_effect=encode):c.process(self.engine,self.tier,self.root,job)
        self.assertEqual(self.stored(job)['state'],'skipped');self.assertEqual(path.read_bytes(),original)

    def test_bad_backup_does_not_allow_compression(self):
        path=self.file();job=self.job(path,backup_raw=True)
        with patch.object(self.tier,'digest',return_value='0'*64),patch.object(self.engine,'encode') as encode:
            c.process(self.engine,self.tier,self.root,job)
        encode.assert_not_called();self.assertEqual(self.stored(job)['state'],'error');self.assertTrue(path.exists())

    def test_cancel_retry_and_deduplication(self):
        path=self.file();job=self.job(path)
        with c.transaction() as data:self.assertEqual(c.enqueue(data,job,job['settings'],'bulk'),0)
        self.rpc('cancel',id=job['id']);self.assertEqual(self.stored(job)['state'],'cancelled')
        with self.assertRaises(ValueError):self.rpc('retry',id=job['id'])
        c.update_item(job['id'],state='error');self.rpc('retry',id=job['id']);self.assertEqual(self.stored(job)['state'],'queued')
        c.update_item(job['id'],state='encoding')
        with self.assertRaises(ValueError):self.rpc('cancel',id=job['id'])

    def test_opt_in_publication_only(self):
        for should_publish in (False,True):
            path=self.file('pub'+str(should_publish)+'.mkv');job=self.job(path,publish=should_publish)
            with patch.object(self.engine,'encode',return_value={'ok':True,'state':'encoded'}),patch.object(self.engine,'publish',return_value={'ok':True,'state':'published'}) as publish:
                c.process(self.engine,self.tier,self.root,job)
            self.assertEqual(publish.called,should_publish)
            self.assertEqual(self.stored(job)['state'],'published' if should_publish else 'encoded')

    def test_restart_marks_running_jobs_interrupted(self):
        path=self.file();job=self.job(path);c.update_item(job['id'],state='encoding')
        with patch.object(c,'module',side_effect=[self.engine,self.tier]):c.worker(once=True)
        self.assertEqual(self.stored(job)['state'],'interrupted')


class PatchingTests(unittest.TestCase):
    def test_portal_preserves_play_and_versions(self):
        original=(ROOT/'references/portal-0.21.0.py').read_text(encoding='utf-8')
        candidate=installer.patch_portal(original);compile(candidate,'candidate','exec')
        self.assertEqual(installer.patch_portal(candidate),candidate)
        self.assertIn('def serve_playjs(',candidate)
        html=ast.literal_eval(installer.assignment(candidate,'INDEX_HTML').value)
        self.assertEqual(html.count('id="cc-compression"'),1)
        self.assertIn("PORTAL_BUILD_VERSION='0.21.1'",html)
        self.assertIn("compression_origin.netloc.lower()",candidate)
        with self.assertRaises(ValueError):installer.patch_portal(original.replace("VERSION = '0.21.0'","VERSION = '0.20.0'",1))

    def test_control_only_adds_authenticated_actions(self):
        original=(ROOT/'references/pcga-control-0.20.0.py').read_text(encoding='utf-8')
        candidate=installer.patch_control(original);compile(candidate,'control','exec')
        self.assertEqual(installer.patch_control(candidate),candidate)
        self.assertIn("request = dict(payload, operation=operation)",candidate)
        self.assertIn('if not self.authorized():',candidate)
        self.assertIn('def start_low_loss_job',candidate)
        legacy=original.replace("VERSION = '0.20.0'","VERSION = '0.19.49'",1)
        self.assertIn("VERSION = '0.21.1'",installer.patch_control(legacy))
        live_version_reference=(ROOT/'references/pcga-control-0.19.49.py').read_text(encoding='utf-8')
        self.assertIn("VERSION = '0.21.1'",installer.patch_control(live_version_reference))


if __name__=='__main__':unittest.main()
