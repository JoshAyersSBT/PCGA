"""Disposable Linux FFmpeg integration; never touches the real media library."""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
def load(path,name):
    spec=importlib.util.spec_from_loader(name,importlib.machinery.SourceFileLoader(name,str(path)))
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result


@unittest.skipUnless(os.name=='posix' and shutil.which('ffmpeg') and shutil.which('ffprobe'),'Linux FFmpeg/FFprobe not installed in this test environment')
class RealQueueTests(unittest.TestCase):
    def test_generated_video_backup_encode_publish_and_rollback(self):
        c=load(ROOT/'components/pcga-compression','real_queue')
        installed=Path('/usr/local/sbin/pcga-low-loss-encode');installed_tier=Path('/usr/local/sbin/pcga-low-loss-tier')
        engine=load(installed if installed.exists() else ROOT/'references/pcga-low-loss-encode','real_encoder')
        tier=load(installed_tier if installed_tier.exists() else ROOT/'references/pcga-low-loss-tier','real_tier')
        if not engine.encoder_available('hevc'):self.skipTest('libx265 unavailable')
        with tempfile.TemporaryDirectory(prefix='pcga-compression-check-') as directory:
            base=Path(directory);root=base/'archive';source=root/'media/library/movies/Generated test.mkv';source.parent.mkdir(parents=True)
            subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:rate=12',
                            '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','12','-threads','1',
                            '-c:v','mpeg4','-q:v','1','-c:a','pcm_s16le',str(source)],check=True,timeout=40)
            self.assertGreater(source.stat().st_size,1<<20)
            original=engine.checksum(source);tier.NAS_MOUNT=base/'test-nas';tier.NAS_MOUNT.mkdir();tier.NAS_LOCK=base/'nas.lock';engine.MIN_AGE=0
            endpoint={'base_dir':'Test','host':'disposable','share':'test','protocol':'smb','mount_source':'//disposable/test'}
            with patch.object(c,'STATE',base/'queue'),patch.object(tier,'mount_details',return_value=(tier.NAS_MOUNT,endpoint)),patch.object(engine,'refresh_jellyfin'):
                with c.transaction() as data:
                    c.enqueue(data,{'source':'movies/Generated test.mkv','fingerprint':c.fingerprint(source)},c.normalize({'backup_raw':True,'publish':True,'min_savings':0}),'bulk')
                    job=dict(next(iter(data['jobs'].values())))
                c.process(engine,tier,root,job)
                with c.transaction() as data:result=dict(data['jobs'][job['id']])
                self.assertEqual(result['state'],'published',result.get('detail'))
                self.assertEqual(engine.video_stream(engine.probe(source))['codec_name'],'hevc')
                live,staged,record,master=engine.locations(root,'movies/Generated test.mkv')
                self.assertEqual(engine.checksum(master),original)
                backups=list((tier.NAS_MOUNT/'Test/media/raw-backups/movies').iterdir())
                self.assertEqual(len(backups),1);self.assertEqual(engine.checksum(backups[0]),original)
                engine.rollback(root,'movies/Generated test.mkv')
                self.assertEqual(engine.checksum(source),original);self.assertTrue(staged.exists())


if __name__=='__main__':unittest.main()
