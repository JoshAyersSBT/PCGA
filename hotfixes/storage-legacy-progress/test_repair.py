import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch as mockpatch
import repair

BASE=Path(__file__).resolve().parents[2]/'pc_game_archive_v0.22.6/components/storage_activity.py'

class LegacyObserverTests(unittest.TestCase):
    def test_patch_is_guarded_and_idempotent(self):
        fixed=repair.patch(BASE.read_text());self.assertEqual(repair.patch(fixed),fixed)
        with self.assertRaises(ValueError):repair.patch('unsupported code')
    @unittest.skipUnless(os.name=='posix','Linux process identity required')
    def test_live_legacy_job_refreshes_without_duplicate_or_false_stall(self):
        with tempfile.TemporaryDirectory() as td:
            module=SimpleNamespace(__name__='storage_fixture');exec(compile(repair.patch(BASE.read_text()),'fixture','exec'),module.__dict__)
            module.STATE=Path(td)
            output=f'Id=pcga-nas-manual-sync.service\nMainPID={os.getpid()}\nActiveState=active\n'
            with mockpatch.object(module.subprocess,'run',return_value=SimpleNamespace(stdout=output)):
                first=module.collect();job=next(j for j in first['jobs'] if j.get('legacy'))
                job['updated_at']-=100;module.save(job)
                second=module.collect();matches=[j for j in second['jobs'] if j['id']==job['id']]
                self.assertEqual(len(matches),1);self.assertFalse(matches[0]['stalled'])
                self.assertGreater(matches[0]['updated_at'],job['updated_at'])

if __name__=='__main__':unittest.main()
