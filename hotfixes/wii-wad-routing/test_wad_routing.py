from pathlib import Path
import struct
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

from repair import patch_worker, requeue_wad_jobs


PACKAGE = Path(__file__).resolve().parents[2] / 'pc_game_archive_v0.22.4'
sys.path.insert(0, str(PACKAGE / 'tests'))
import test_archive as legacy

SOURCE = (PACKAGE / 'components/pcga-archive-import').read_text()


def installable_wad():
    header = struct.pack('>I4s6I', 32, b'Is\0\0', 64, 0, 676, 520, 256, 0)
    return header.ljust(64, b'\0') + bytes(64 + 704 + 576 + 256)


class WadRoutingTests(unittest.TestCase):
    def setUp(self):
        self.old = legacy.a
        self.worker = ModuleType('patched_worker')
        exec(patch_worker(SOURCE), self.worker.__dict__)
        self.use = patch.object(legacy, 'a', self.worker)
        self.use.start()
        self.addCleanup(self.use.stop)
        legacy.ArchiveTests.setUp(self)
        self.addCleanup(legacy.ArchiveTests.tearDown, self)

    set_source = legacy.ArchiveTests.set_source
    run_source = legacy.ArchiveTests.run_source
    zip_bytes = legacy.ArchiveTests.zip_bytes

    def stage_source(self, data, name='Example.WAD'):
        self.set_source(data, name)
        self.worker.rpc({'operation': 'start', 'id': self.id})
        self.run_source(data)

    def job(self):
        return self.worker.load(self.id)

    def choose_wii(self):
        self.worker.rpc(dict(operation='resolve', id=self.id, unit_id=self.job()['units'][0]['id'],
                             category='rom', platform='wii'))

    def resume(self):
        with patch.object(self.worker, 'download', side_effect=AssertionError('Unexpected download')), \
             patch.object(self.worker, 'validate_romm'):
            self.worker.worker(once=True)

    def verify_import(self, data):
        job = self.job()
        self.assertEqual(job['state'], 'complete')
        self.assertEqual(self.worker.snapshot(job)['counts']['review'], 0)
        unit, = job['units']
        dest = Path(unit['receipt']['destination'])
        self.assertEqual(dest.parent, self.root / 'media/library/console-games/roms/wii')
        self.assertEqual(dest.read_bytes(), data)
        self.assertEqual(unit['receipt']['digest'], unit['digest'])
        self.assertEqual(job['sources'][0]['state'], 'cleaned')
        self.assertFalse(self.worker.stage(self.id).exists())
        self.assertEqual(list(dest.parent.iterdir()), [dest])

    def old_review(self, manual):
        with patch.object(self.worker, 'classify_rom_payload', return_value=('review', '', 'Unknown type')), \
             patch.object(self.worker, 'CLASSIFIER_REVISION', self.old.CLASSIFIER_REVISION):
            self.stage_source(installable_wad())
            if manual:
                self.choose_wii()
                with patch.object(self.worker, 'ROM_RULES', self.old.ROM_RULES):
                    self.resume()
                self.assertIn('non-ROM files', self.job()['units'][0]['error'])
        self.assertEqual(self.job()['state'], 'review')

    def test_new_mixed_case_wad_from_archive(self):
        data = installable_wad()
        self.stage_source(self.zip_bytes({'games/Example.WaD': data}), 'games.zip')
        self.verify_import(data)

    def test_old_failed_manual_choice_requeues_and_cleans_once(self):
        self.old_review(manual=True)
        self.assertEqual(requeue_wad_jobs(vars(self.worker)), [self.id])
        self.assertEqual(requeue_wad_jobs(vars(self.worker)), [])
        self.resume()
        self.verify_import(installable_wad())
        self.assertTrue(self.job()['units'][0]['reviewed'])
        self.assertEqual(requeue_wad_jobs(vars(self.worker)), [])

    def test_old_unreviewed_item_routes_on_upgrade(self):
        self.old_review(manual=False)
        self.assertEqual(requeue_wad_jobs(vars(self.worker)), [self.id])
        self.resume()
        self.verify_import(installable_wad())

    def test_manual_wii_action_completes(self):
        self.old_review(manual=False)
        self.choose_wii()
        self.resume()
        self.verify_import(installable_wad())

    def test_doom_and_truncated_wads_remain_in_review(self):
        wad = installable_wad()
        files = {'Doom.wad': b'IWAD' + bytes(2048), 'Mod.wad': b'PWAD' + bytes(2048),
                 'short.WAD': wad[:20], 'truncated.wad': wad[:-1]}
        self.stage_source(self.zip_bytes(files), 'Wii.zip')
        self.assertEqual(self.worker.snapshot(self.job())['counts']['review'], len(files))
        self.choose_wii()
        self.resume()
        self.assertIn('Wii WAD header', self.job()['units'][0]['error'])
        self.assertEqual(requeue_wad_jobs(vars(self.worker)), [])
        self.assertFalse((self.root / 'media/library/console-games/roms/wii').exists())

    def test_previous_manual_choice_still_verifies_staged_bytes(self):
        self.old_review(manual=True)
        unit, = self.job()['units']
        (self.worker.stage(self.id) / unit['path']).write_bytes(installable_wad() + b'extra')
        self.assertEqual(requeue_wad_jobs(vars(self.worker)), [self.id])
        self.resume()
        self.assertEqual(self.job()['state'], 'review')
        self.assertIn('changed', self.job()['units'][0]['error'])
        self.assertEqual(requeue_wad_jobs(vars(self.worker)), [])

    def test_unrelated_errors_and_paused_jobs_preserved(self):
        self.old_review(manual=True)
        self.worker.update(self.id, state='paused')
        self.assertEqual(requeue_wad_jobs(vars(self.worker)), [])
        self.worker.update(self.id, state='review')
        self.worker.update_row(self.id, 'units', self.job()['units'][0]['id'], error='Destination collision')
        self.assertEqual(requeue_wad_jobs(vars(self.worker)), [])


if __name__ == '__main__':
    unittest.main()
