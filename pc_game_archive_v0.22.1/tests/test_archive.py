import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

HERE=Path(__file__).resolve().parents[1]
loader=importlib.machinery.SourceFileLoader('archive_import',str(HERE/'components/pcga-archive-import'))
spec=importlib.util.spec_from_loader(loader.name,loader);a=importlib.util.module_from_spec(spec);loader.exec_module(a)


class Response(io.BytesIO):
    def __init__(self,data,status=200,headers=None):super().__init__(data);self.status=status;self.headers=headers or {}


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name);self.root=self.base/'archive';self.root.mkdir()
        self.root_file=self.base/'root';self.root_file.write_text(str(self.root))
        self.intake_loader=a.intake_module
        def intake():
            module=self.intake_loader();module.request_romm_rescan=lambda:(True,'scan queued');return module
        self.patches=[patch.object(a,'refresh_music'),patch.object(a,'intake_module',side_effect=intake),patch.object(a,'STATE',self.base/'state'),patch.object(a,'ROOT_FILE',self.root_file),patch.object(a,'INTAKE',HERE/'references/pcga-public-media'),patch.object(a,'HEADROOM',0)]
        for p in self.patches:p.start()
        self.id=a.rpc({'operation':'create','url':'https://archive.org/details/test-item'})['id']
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def nes(self):return b'NES\x1a'+bytes([1,0])+bytes(10)+bytes(16384)
    def zip_bytes(self,files):
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
            for name,data in files.items():z.writestr(name,data)
        return stream.getvalue()
    def set_source(self,data,name='mixed.zip'):
        row={'id':'source','item':'test-item','name':name,'bytes':len(data),'md5':hashlib.md5(data).hexdigest(),'state':'pending','selected':True,'bytes_done':0}
        a.update(self.id,sources=[row],state='preview',phase='preview',approved=True,total_bytes=len(data));return row
    def run_source(self,data):
        with patch.object(a,'open_url',return_value=Response(data)),patch.object(a,'validate_romm'),patch.object(a,'route_ready',wraps=a.route_ready):
            a.process(self.id)
    def test_item_preview_never_downloads_payload(self):
        calls=[]
        def meta(item):calls.append(item);return {'metadata':{'title':'Fixture','licenseurl':'https://creativecommons.org/publicdomain/zero/1.0/'},'files':[{'name':'bundle.zip','size':'123','source':'original'},{'name':'__ia_thumb.jpg','size':'12'}]}
        with patch.object(a,'metadata',side_effect=meta),patch.object(a,'open_url') as download:a.resolve(self.id);download.assert_not_called()
        self.assertEqual(calls,['test-item']);self.assertEqual(a.load(self.id)['total_bytes'],123)
        self.assertFalse(a.stage(self.id).exists())
    def test_collection_cursor_and_nested_collection_deduplicate(self):
        def meta(item):return {'metadata':{'mediatype':'collection'}} if item in ('test-item','nested') else {'metadata':{'title':item},'files':[{'name':'a.zip','size':'9'}]}
        replies=[{'items':[{'identifier':'one'},{'identifier':'nested'}],'cursor':'next'}, {'items':[{'identifier':'two'},{'identifier':'one'}]}, {'items':[{'identifier':'one'}]}]
        with patch.object(a,'metadata',side_effect=meta),patch.object(a,'http_json',side_effect=replies):a.resolve(self.id)
        self.assertEqual({r['item'] for r in a.load(self.id)['sources']},{'one','two'})
    def test_link_validation_and_generated_zip(self):
        self.assertEqual(a.parse_link('https://archive.org/download/item/a%20b.zip')['filename'],'a b.zip')
        self.assertTrue(a.parse_link('https://archive.org/compress/item/formats=ZIP')['generated_zip'])
        self.assertEqual(a.parse_link('https://archive.org/compress/item/formats=ZIP&file=/item.zip')['formats'],['zip'])
        for value in ('https://archive.org.evil.test/details/id','https://user@archive.org/details/id','https://archive.org/download/id/../secret','file:///etc/passwd'):
            with self.assertRaises(ValueError):a.parse_link(value)
        for value in ('http://archive.org/download/item/a','https://evil.test/file','https://archive.org@evil.test/file'):
            with self.assertRaises(ValueError):a.trusted_url(value)
    def test_resume_checks_ranges_and_hashes(self):
        data=b'abcdef'*100;row=self.set_source(data);folder=a.stage(self.id)/'downloads';folder.mkdir(parents=True);(folder/'source.partial').write_bytes(data[:40])
        with patch.object(a,'open_url',return_value=Response(data[40:],206,{'Content-Range':f'bytes 40-{len(data)-1}/{len(data)}'})) as request:
            path,digest=a.download(self.id,row)
        self.assertEqual(path.read_bytes(),data);self.assertEqual(digest,hashlib.sha256(data).hexdigest());self.assertEqual(request.call_args.args[1],{'Range':'bytes=40-'})
    def test_range_ignored_restarts_safely(self):
        data=b'fresh payload';row=self.set_source(data);folder=a.stage(self.id)/'downloads';folder.mkdir(parents=True);(folder/'source.partial').write_bytes(b'bad')
        with patch.object(a,'open_url',return_value=Response(data)):path,_=a.download(self.id,row)
        self.assertEqual(path.read_bytes(),data)
    def test_bad_range_and_checksum_are_rejected(self):
        row=self.set_source(b'good');folder=a.stage(self.id)/'downloads';folder.mkdir(parents=True);(folder/'source.partial').write_bytes(b'g')
        with patch.object(a,'open_url',return_value=Response(b'ood',206,{'Content-Range':'bytes 0-2/4'})):
            with self.assertRaises(ValueError):a.download(self.id,row)
        (folder/'source.partial').unlink()
        with patch.object(a,'open_url',return_value=Response(b'evil')):
            with self.assertRaises(ValueError):a.download(self.id,row)
        self.assertFalse((folder/'source.partial').exists())
    def test_mixed_import_review_then_cleanup(self):
        data=self.zip_bytes({'games/demo.nes':self.nes(),'software/setup.exe':b'MZ'+bytes(64),'software/data.bin':b'installer data','manual.txt':b'read me','mystery.bin':b'unknown'})
        self.set_source(data);a.rpc({'operation':'start','id':self.id});self.run_source(data)
        job=a.load(self.id);self.assertEqual(job['state'],'review');self.assertEqual(sum(u['state']=='imported' for u in job['units']),3);self.assertTrue(a.stage(self.id).exists())
        self.assertEqual(len(list((self.root/'media/library/console-games/roms/nes').iterdir())),1)
        self.assertEqual(len(list((self.root/'media/library/software/Archive Imports').iterdir())),1)
        self.assertFalse((self.root/'ingest/inbox/software').exists())
        for unit in job['units']:
            if unit['state']=='review':
                a.rpc({'operation':'resolve','id':self.id,'unit_id':unit['id'],'category':'support'})
                with patch.object(a,'validate_romm'):a.process(self.id)
        self.assertEqual(a.load(self.id)['state'],'complete');self.assertFalse(a.stage(self.id).exists())
    def test_publication_is_idempotent_after_interrupted_receipt(self):
        data=self.zip_bytes({'demo.nes':self.nes()});self.set_source(data)
        with patch.object(a,'atomic',wraps=a.atomic) as write:
            self.run_source(data)
        job=a.load(self.id);unit=job['units'][0];dest=Path(unit['receipt']['destination']);self.assertTrue(dest.exists())
        # Reconstruct staging as a killed pre-cleanup worker would leave it.
        source=a.stage(self.id)/unit['path'];source.parent.mkdir(parents=True);source.write_bytes(self.nes())
        record=a.publish(self.id,unit);self.assertEqual(record['destination'],str(dest))
        self.assertEqual(len(list(dest.parent.iterdir())),1)
    def test_no_cleanup_for_unresolved_or_failed_archive(self):
        self.set_source(b'not a zip');self.run_source(b'not a zip');job=a.load(self.id)
        self.assertEqual(job['state'],'error');self.assertTrue(a.stage(self.id).exists())
    def test_zip_and_tar_links_traversal_and_collisions(self):
        for name in ('../escape','/absolute','C:/windows','a\\evil','.pcga-classification.json'):
            data=self.zip_bytes({name:b'x'});path=self.base/'bad.zip';path.write_bytes(data)
            with self.assertRaises(ValueError):a.extract(path,self.base/'out',a.Budget(),self.id,label='bad.zip')
        path=self.base/'link.zip'
        with zipfile.ZipFile(path,'w') as z:
            entry=zipfile.ZipInfo('link');entry.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(entry,'/etc/passwd')
        with self.assertRaises(ValueError):a.extract(path,self.base/'links',a.Budget(),self.id,label='link.zip')
        path=self.base/'link.tar'
        with tarfile.open(path,'w') as t:
            entry=tarfile.TarInfo('link');entry.type=tarfile.SYMTYPE;entry.linkname='/etc/passwd';t.addfile(entry)
        with self.assertRaises(ValueError):a.extract(path,self.base/'tarout',a.Budget(),self.id,label='link.tar')
    def test_nested_archives_and_expansion_limits(self):
        path=self.base/'nested.zip';path.write_bytes(self.zip_bytes({'inner.zip':self.zip_bytes({'demo.nes':self.nes()})}))
        a.extract(path,self.base/'nested',a.Budget(),self.id,label='nested.zip');self.assertTrue((self.base/'nested/inner.zip.contents/demo.nes').is_file())
        with patch.object(a,'MAX_EXPANDED',10):
            with self.assertRaises(ValueError):a.extract(path,self.base/'limited',a.Budget(),self.id,label='nested.zip')
    def test_companions_are_kept_as_review_unit(self):
        folder=self.base/'disc';folder.mkdir();(folder/'game.cue').write_text('FILE "game.bin" BINARY\nTRACK 01 MODE1/2352');(folder/'game.bin').write_bytes(b'disc data');(folder/'readme.txt').write_text('notes')
        units=a.unit_candidates(folder);self.assertEqual(len(units),2);self.assertEqual(units[0][1],'review');self.assertTrue((units[0][0]/'game.cue').exists());self.assertTrue((units[0][0]/'game.bin').exists())
    def test_known_firmware_uses_canonical_name(self):
        data=b'generated firmware fixture';digest=hashlib.md5(data).hexdigest();self.set_source(self.zip_bytes({'renamed.bin':data}));payload=self.zip_bytes({'renamed.bin':data})
        with patch.dict(a.FIRMWARE_MD5,{digest:('psx','known.bin')}):self.run_source(payload)
        self.assertTrue((self.root/'media/library/console-games/bios/psx/known.bin').exists())
    def test_cancel_and_low_disk_retain_data(self):
        data=self.zip_bytes({'demo.nes':self.nes()});self.set_source(data);a.rpc({'operation':'cancel','id':self.id});self.run_source(data);self.assertEqual(a.load(self.id)['state'],'paused')
        a.rpc({'operation':'retry','id':self.id})
        with patch.object(a.shutil,'disk_usage',return_value=type('Disk',(),{'free':0})()):
            self.run_source(data)
        self.assertEqual(a.load(self.id)['state'],'error');self.assertFalse((self.root/'media/library').exists())
    def test_category_review_rejects_contradictory_platform(self):
        folder=a.stage(self.id);folder.mkdir(parents=True);src=folder/'demo.nes';src.write_bytes(self.nes());rows,digest=a.inventory(src)
        with self.assertRaises(ValueError):a.publish(self.id,{'id':'u','path':'demo.nes','category':'rom','platform':'n64','digest':digest})
    def test_optical_review_publishes_companions_with_original_names(self):
        data=self.zip_bytes({'disc/game.cue':b'FILE "game.bin" BINARY\nTRACK 01 MODE1/2352','disc/game.bin':b'generated disc fixture'})
        self.set_source(data);self.run_source(data);unit=a.load(self.id)['units'][0]
        a.rpc({'operation':'resolve','id':self.id,'unit_id':unit['id'],'category':'rom','platform':'psx'})
        with patch.object(a,'validate_romm'):a.process(self.id)
        job=a.load(self.id);self.assertEqual(job['state'],'complete');dest=Path(job['units'][0]['receipt']['destination'])
        self.assertEqual((dest/'game.bin').read_bytes(),b'generated disc fixture');self.assertTrue((dest/'game.cue').is_file())
    def test_root_installer_does_not_swallow_nested_console_rom(self):
        data=self.zip_bytes({'setup.exe':b'MZ'+bytes(60),'games/demo.nes':self.nes()});self.set_source(data);self.run_source(data)
        units=a.load(self.id)['units'];self.assertEqual({u['category'] for u in units},{'software','rom'})
    def test_excluded_sources_do_not_download(self):
        self.set_source(b'data')
        with self.assertRaises(ValueError):a.rpc({'operation':'start','id':self.id,'excluded':['source']})
        self.assertEqual(a.load(self.id)['state'],'preview')
    def test_worker_restart_recovers_a_claimed_job(self):
        a.update(self.id,state='running')
        with patch.object(a,'process') as process:a.worker(once=True)
        process.assert_called_once_with(self.id)
    def test_first_source_is_published_and_cleaned_before_second_download(self):
        first=self.zip_bytes({'demo.nes':self.nes()});second=self.zip_bytes({'notes.txt':b'notes'})
        self.set_source(first);job=a.load(self.id);row=dict(job['sources'][0],id='second',name='second.zip',bytes=len(second),md5=hashlib.md5(second).hexdigest())
        a.update(self.id,sources=job['sources']+[row],pipeline_revision=2)
        calls=[]
        def network(target,headers=None):
            calls.append(target)
            if 'second.zip' in target:
                state=a.load(self.id)
                self.assertEqual(state['sources'][0]['state'],'cleaned')
                self.assertEqual(state['units'][0]['state'],'imported')
                self.assertTrue(Path(state['units'][0]['receipt']['destination']).exists())
                return Response(second)
            return Response(first)
        with patch.object(a,'open_url',side_effect=network),patch.object(a,'validate_romm'):a.process(self.id)
        self.assertEqual(len(calls),2);self.assertEqual(a.load(self.id)['state'],'complete')
    def test_later_download_failure_keeps_earlier_verified_import(self):
        first=self.zip_bytes({'demo.nes':self.nes()});self.set_source(first);job=a.load(self.id)
        row=dict(job['sources'][0],id='second',name='bad.zip',bytes=2,md5=hashlib.md5(b'PK').hexdigest())
        a.update(self.id,sources=job['sources']+[row])
        with patch.object(a,'open_url',side_effect=[Response(first),Response(b'PK')]):a.process(self.id)
        job=a.load(self.id);self.assertEqual(job['state'],'error');self.assertEqual(job['sources'][0]['state'],'cleaned');self.assertTrue(Path(job['units'][0]['receipt']['destination']).exists())
    def test_validated_album_routes_to_music_without_changing_audio_or_tags(self):
        audio=b'RIFF generated audio fixture';data=self.zip_bytes({'Album/01 Song.wav':audio,'Album/cover.jpg':b'cover','Album/notes.txt':b'album notes'})
        self.set_source(data)
        with patch.object(a,'probe_audio',return_value={'codecs':['pcm_s16le'],'tags':{'album':'Album'}}):self.run_source(data)
        job=a.load(self.id);self.assertEqual(job['state'],'complete');unit=job['units'][0];self.assertEqual(unit['category'],'music')
        dest=Path(unit['receipt']['destination']);self.assertTrue(dest.is_relative_to(self.root/'media/library/music'));self.assertEqual((dest/'01 Song.wav').read_bytes(),audio);self.assertTrue((dest/'cover.jpg').exists());a.refresh_music.assert_called()
    def test_invalid_audio_stays_for_review(self):
        self.set_source(b'not audio',name='bad.mp3')
        with patch.object(a,'probe_audio',side_effect=ValueError('Invalid audio')):self.run_source(b'not audio')
        self.assertEqual(a.load(self.id)['state'],'review');self.assertFalse((self.root/'media/library/music').exists())
    @unittest.skipUnless(__import__('shutil').which('ffprobe'),'Native audio probe is run on the appliance')
    def test_real_generated_audio_probe(self):
        import wave
        path=self.base/'generated.wav'
        with wave.open(str(path),'wb') as stream:stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(8000);stream.writeframes(bytes(1600))
        self.assertEqual(a.probe_audio(path)['codecs'],['pcm_s16le'])
        if __import__('shutil').which('ffmpeg'):
            for suffix,codec in (('flac','flac'),('m4a','aac')):
                output=self.base/('generated.'+suffix)
                a.subprocess.run(['ffmpeg','-v','error','-i',str(path),'-c:a',codec,'-threads','1',str(output)],check=True,timeout=30)
                self.assertEqual(a.probe_audio(output)['codecs'],[codec])
    def test_packaged_software_is_not_unpacked_as_an_archive(self):
        data=self.zip_bytes({'app.class':b'class fixture'});self.set_source(data,name='app.jar');self.run_source(data)
        self.assertEqual(a.load(self.id)['units'][0]['name'],'app.jar')
    def test_cleanup_cannot_escape_managed_job(self):
        with self.assertRaises(ValueError):a.discard_tree(self.root,self.root)
        with self.assertRaises(ValueError):a.stage('../escape')
    def test_retrying_a_paused_preview_cannot_start_downloads(self):
        self.set_source(b'payload');a.update(self.id,approved=False)
        a.rpc({'operation':'cancel','id':self.id});a.rpc({'operation':'retry','id':self.id})
        with patch.object(a,'open_url') as network:a.process(self.id);network.assert_not_called()
        self.assertEqual(a.load(self.id)['state'],'preview')
    def test_exclusion_and_explicit_staging_disposal(self):
        data=self.zip_bytes({'unknown.bin':b'unknown'});self.set_source(data);self.run_source(data)
        self.assertEqual(a.load(self.id)['state'],'review')
        with self.assertRaises(ValueError):a.rpc({'operation':'discard-job','id':self.id})
        a.rpc({'operation':'discard-job','id':self.id,'confirm':True});a.process(self.id)
        self.assertEqual(a.load(self.id)['state'],'discarded');self.assertFalse(a.stage(self.id).exists())


if __name__=='__main__':unittest.main()
