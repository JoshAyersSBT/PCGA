import io
import json
from pathlib import Path
import struct
import unittest
from unittest.mock import patch
import test_archive as legacy

a = legacy.a


class RoutingTests(unittest.TestCase):
    setUp = legacy.ArchiveTests.setUp
    tearDown = legacy.ArchiveTests.tearDown
    zip_bytes = legacy.ArchiveTests.zip_bytes
    set_source = legacy.ArchiveTests.set_source
    run_source = legacy.ArchiveTests.run_source
    nes = legacy.ArchiveTests.nes

    def file(self, name, data):
        p = self.base/'fixtures'/name;p.parent.mkdir(parents=True, exist_ok=True);p.write_bytes(data);return p

    def classify(self, name, data, **context):
        p = self.file(name, data)
        return a.classify_rom_payload(p, {'boundary': str(self.base/'fixtures')} | context)

    def nds(self):
        rom = bytearray(32768);rom[0:12] = b'TEST FIXTURE'
        for offset, position in [(0x20, 0x400), (0x30, 0x800)]:
            struct.pack_into('<I', rom, offset, position);struct.pack_into('<I', rom, offset+12, 0x100)
        return bytes(rom)

    def gb(self, color=False):
        rom=bytearray(32768);rom[0x104:0x10a]=bytes.fromhex('ceed6666cc0d');rom[0x134:0x13b]=b'FIXTURE';rom[0x143]=0x80 if color else 0
        rom[0x14d]=(-(sum(rom[0x134:0x14d])+0x19))&255;return bytes(rom)

    def gba(self):
        rom=bytearray(32768);rom[0xb2]=0x96;rom[0xbd]=(-(sum(rom[0xa0:0xbd])+0x19))&255;return bytes(rom)

    def test_real_snes_failure_shape_has_extension_and_collection_fallback(self):
        category, platform, reason=self.classify('CornBustere.smc',bytes(2031616),title='My SNES roms')
        self.assertEqual((category,platform),('rom','snes'));self.assertIn('Archive.org title',reason)

    def test_standard_snes_extension_alone_and_copier_header(self):
        for suffix in ['smc','sfc']:
            for size in [32768,32768+512]:
                with self.subTest(suffix=suffix,size=size):self.assertEqual(self.classify('game.'+suffix,bytes(size))[:2],('rom','snes'))

    def test_specific_cartridge_extensions_cover_registry(self):
        for suffix,platform in [('sms','sms'),('gg','gamegear'),('32x','sega32'),('a26','atari2600'),('a52','atari5200'),('a78','atari7800'),('j64','jaguar'),('pce','tg16'),('vb','virtualboy'),('ws','wonderswan'),('wsc','wonderswan-color'),('ngp','neo-geo-pocket'),('ngc','neo-geo-pocket-color'),('col','colecovision'),('d64','c64'),('adf','amiga'),('tzx','zxs')]:
            with self.subTest(suffix=suffix):self.assertEqual(self.classify('fixture.'+suffix,bytes(32768))[:2],('rom',platform))

    def test_handheld_headers_auto_route_and_bad_ds_is_retained(self):
        for suffix,data,platform in [('gb',self.gb(),'gb'),('gbc',self.gb(True),'gbc'),('gba',self.gba(),'gba'),('nds',self.nds(),'nds')]:
            with self.subTest(suffix=suffix):self.assertEqual(self.classify('fixture.'+suffix,data)[:2],('rom',platform))
        broken=bytearray(self.nds());struct.pack_into('<I',broken,0x2c,2**30)
        self.assertEqual(self.classify('bad.nds',broken,title='Nintendo DS ROMs')[0],'review')
        self.assertEqual(self.classify('dual-mode.gb',self.gb(True))[:2],('rom','gb'))

    def test_header_beats_broad_collection_context_but_not_wrong_extension(self):
        self.assertEqual(self.classify('demo.nes',self.nes(),title='PS2 compilation')[:2],('rom','nes'))
        self.assertEqual(self.classify('demo.nds',self.nes(),title='Nintendo DS')[0],'review')

    def test_ambiguous_disc_needs_one_platform_and_narrow_folder_wins(self):
        self.assertEqual(self.classify('game.iso',bytes(32768))[0],'review')
        self.assertEqual(self.classify('game.iso',bytes(32768),title='PS1 PS2 Wii collection')[0],'review')
        self.assertEqual(self.classify('PS2/game.iso',bytes(32768),title='PS1 PS2 Wii collection')[:2],('rom','ps2'))
        self.assertEqual(self.classify('PSP/game.iso',bytes(32768),title='PlayStation')[:2],('rom','psp'))

    def test_context_source_subject_collection_and_description(self):
        for context in [{'source_name':'Nintendo GameCube.zip'},{'subject':['Wii','software']},{'collection':['playstation_2']},{'description':'<b>PSP</b> disc collection'}]:
            with self.subTest(context=context):
                expected='ngc' if 'source_name' in context else 'wii' if 'subject' in context else 'ps2' if 'collection' in context else 'psp'
                self.assertEqual(self.classify('game.iso',bytes(32768),**context)[:2],('rom',expected))

    def test_longer_platform_names_suppress_prefix_aliases(self):
        for text,expected in [('Super Nintendo',{'snes'}),('PlayStation 2',{'ps2'}),('Game Boy Advance',{'gba'}),('Game Boy Color',{'gbc'}),('PC Engine CD',{'turbografx-cd'}),('Neo Geo Pocket Color',{'neo-geo-pocket-color'}),('WonderSwan Color',{'wonderswan-color'})]:
            self.assertEqual(a.classification_mentions(text),expected,text)
        self.assertEqual(a.classification_mentions('Customndsroms'),{'nds'})
        self.assertEqual(a.classification_mentions('MySNESRoms'),{'snes'})

    def test_shared_bin_requires_context_and_small_firmware_is_not_rom(self):
        self.assertEqual(self.classify('unknown.bin',bytes(1024**2))[0],'review')
        self.assertEqual(self.classify('game.bin',bytes(1024**2),title='Sega Genesis')[:2],('rom','genesis'))
        self.assertEqual(self.classify('unknown.bin',bytes(512*1024),title='PlayStation games')[0],'review')

    def test_save_files_and_markdown_never_become_roms(self):
        for suffix in ['srm','sav','state','rtc','eep','mcr','dsv']:
            self.assertEqual(self.classify('FinalFantasyViGold.'+suffix,bytes(8192),title='SNES ROMs')[0],'support')
        self.assertEqual(self.classify('README.md',b'# Hello\n'*1000,title='Mega Drive games')[0],'support')
        rom=bytearray(32768);rom[0x100:0x110]=b'SEGA MEGA DRIVE '
        self.assertEqual(self.classify('game.md',rom)[:2],('rom','genesis'))

    def test_executable_misnamed_rom_and_truncated_cartridge_stay_distinct(self):
        self.assertEqual(self.classify('fake.smc',b'MZ'+bytes(32768))[0],'software')
        for name,data in [('fake.nes',b'NES\x1a'+bytes(12)),('fake.smc',bytes(50)),('fake.nds',b'PK\x03\x04'+bytes(32768)),('bad.gbc',bytes(32768))]:
            self.assertEqual(self.classify(name,data,title='Nintendo games')[0],'review',name)

    def test_explicit_firmware_context_only(self):
        self.assertEqual(self.classify('PS1/BIOS/boot.bin',bytes(512*1024))[:2],('firmware','psx'))
        self.assertEqual(self.classify('BIOS/boot.bin',bytes(512*1024))[0],'review')
        self.assertEqual(self.classify('unknown.bin',bytes(512*1024),description='PS1 firmware')[0],'review')

    def test_safe_optical_context_routes_complete_set(self):
        folder=self.base/'fixtures'/'PlayStation 2';folder.mkdir(parents=True)
        (folder/'game.cue').write_text('FILE "game.bin" BINARY\n TRACK 01 MODE2/2352\n INDEX 01 00:00:00\n');(folder/'game.bin').write_bytes(bytes(32768))
        units=a.unit_candidates(folder,context={'boundary':str(self.base/'fixtures'),'title':'Mixed PS1 PS2 collection'})
        self.assertEqual(len(units),1);self.assertEqual(units[0][1:3],('rom','ps2'))
        self.assertTrue((units[0][0]/'game.cue').exists());self.assertTrue((units[0][0]/'game.bin').exists())

    def test_missing_traversal_and_unrelated_disc_members_not_routed(self):
        for descriptor in ['FILE "missing.bin" BINARY','FILE "../outside.bin" BINARY']:
            folder=self.base/('disc'+str(len(descriptor)));folder.mkdir(exist_ok=True);(folder/'game.cue').write_text(descriptor)
            self.assertEqual(a.classify_rom_payload(folder,{'title':'PS2'})[0],'review')

    def test_mixed_installer_does_not_swallow_standard_rom(self):
        folder=self.base/'fixtures';folder.mkdir();(folder/'hacked.smc').write_bytes(bytes(32768));(folder/'setup.exe').write_bytes(b'MZ'+bytes(64))
        units=a.unit_candidates(folder,context={'title':'SNES roms'});self.assertIn(('rom','snes'),[(x[1],x[2]) for x in units]);self.assertIn('software',[x[1] for x in units])

    def test_installer_binary_companions_not_guessed_from_broad_context(self):
        folder=self.base/'fixtures';folder.mkdir();(folder/'data.bin').write_bytes(bytes(2*1024**2));(folder/'setup.exe').write_bytes(b'MZ'+bytes(64))
        units=a.unit_candidates(folder,context={'title':'PlayStation 2 collection'})
        self.assertEqual(len(units),1);self.assertEqual(units[0][1],'software');self.assertEqual(units[0][0],folder)

    def test_contextual_import_publishes_disc_and_preserves_save_file(self):
        data=self.zip_bytes({'PS2/game.cue':b'FILE "game.bin" BINARY\n TRACK 01 MODE2/2352\n INDEX 01 00:00:00\n','PS2/game.bin':bytes(32768),'SNES/CornBustere.smc':bytes(2031616),'SNES/FinalFantasyViGoldu.srm':bytes(8192)})
        self.set_source(data);self.run_source(data);job=a.load(self.id)
        self.assertEqual(job['state'],'complete');self.assertEqual(len(job['units']),3)
        self.assertEqual({(u['category'],u['platform']) for u in job['units']},{('rom','ps2'),('rom','snes'),('support','')})

    def test_legacy_review_rechecked_without_download_or_changing_ids(self):
        folder=a.stage(self.id)/'extracted'/'source';folder.mkdir(parents=True);path=folder/'CornBustere.smc';path.write_bytes(bytes(2031616));rows,digest=a.inventory(path)
        unit={'id':'existing-unit','source_id':'source','path':path.relative_to(a.stage(self.id)).as_posix(),'name':path.name,'category':'review','platform':'','state':'review','digest':digest,'bytes':path.stat().st_size,'file_count':1}
        a.update(self.id,approved=True,state='review',phase='review',pipeline_revision=2,units=[unit],sources=[{'id':'source','item':'test-item','name':path.name,'state':'processed','selected':True,'classified':True,'bytes_done':0}],items=[{'identifier':'test-item','title':'My SNES roms'}])
        a.rpc({'operation':'retry','id':self.id})
        with patch.object(a,'open_url') as download,patch.object(a,'validate_romm'):a.process(self.id);download.assert_not_called()
        result=a.load(self.id);self.assertEqual(result['state'],'complete');self.assertEqual(result['units'][0]['id'],'existing-unit');self.assertEqual(result['units'][0]['platform'],'snes')

    def test_rules_do_not_rewrite_manual_choices_errors_or_imported_units(self):
        units=[{'id':str(i),'state':state,'category':'review','path':'unused','reviewed':reviewed,'error':error} for i,(state,reviewed,error) in enumerate([('imported',False,''),('review',True,''),('review',False,'Destination collision')])]
        a.update(self.id,units=units)
        with patch.object(a,'inventory') as inventory:a.reclassify_pending_units(self.id);inventory.assert_not_called()
        self.assertEqual(a.load(self.id)['units'],units)

    def test_staged_digest_mismatch_never_routes(self):
        folder=a.stage(self.id)/'extracted'/'source';folder.mkdir(parents=True);p=folder/'hacked.smc';p.write_bytes(bytes(32768))
        a.update(self.id,units=[{'id':'u','state':'review','category':'review','path':p.relative_to(a.stage(self.id)).as_posix(),'digest':'wrong'}])
        a.reclassify_pending_units(self.id);unit=a.load(self.id)['units'][0];self.assertEqual(unit['state'],'review');self.assertIn('changed',unit['error'])

    def test_rule_extensions_agree_with_publication_allowlist(self):
        intake=a.intake_module()
        for platform,(extensions,_) in a.ROM_RULES.items():self.assertTrue(extensions<=intake.ROM_PLATFORMS[platform]['exts'],platform)


if __name__=='__main__':unittest.main()
