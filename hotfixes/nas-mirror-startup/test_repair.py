import ast
from pathlib import Path, PurePosixPath
import sys
import unittest
from unittest.mock import Mock

import repair

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'pc_game_archive_v0.22.5'))
import install


class RepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        baseline = (ROOT / 'pc_game_archive_v0.22.5/references/pcga-control-0.22.4').read_text(encoding='utf-8')
        cls.source = install.patch_control(baseline)

    def test_only_timeout_changes_and_repeat_is_safe(self):
        fixed = repair.patch(self.source)
        self.assertEqual(fixed, self.source.replace('"--property=TimeoutStartSec=0"',
                                                  '"--property=TimeoutStartSec=infinity"', 1))
        self.assertEqual(repair.patch(fixed), fixed)

    def test_unknown_versions_and_launchers_are_rejected(self):
        for source in (self.source.replace("VERSION = '0.22.5'", "VERSION = '0.22.6'"),
                       self.source.replace('"--property=TimeoutStartSec=0"',
                                           '"--property=TimeoutStartSec=1"')):
            with self.assertRaises(ValueError):
                repair.patch(source)

    def launcher(self, state='inactive', result=0):
        node = next(n for n in ast.parse(repair.patch(self.source)).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'start_nas_job')
        runner = Mock(side_effect=[Mock(stdout=state), Mock(),
                                   Mock(returncode=result, stdout='', stderr='')])
        ns = {'run': runner, 'NAS_HELPER': PurePosixPath('/usr/local/sbin/pcga-nas-storage')}
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'launcher', 'exec'), ns)
        return ns['start_nas_job'], runner

    def test_sync_launches_actual_helper_with_explicit_infinity(self):
        fn, runner = self.launcher()
        self.assertEqual(fn('sync')['state'], 'started')
        cmd = runner.call_args.args[0]
        self.assertIn('--property=TimeoutStartSec=infinity', cmd)
        self.assertEqual(cmd[-2:], ['/usr/local/sbin/pcga-nas-storage', 'sync'])

    def test_active_jobs_are_not_duplicated_and_invalid_actions_rejected(self):
        fn, runner = self.launcher('active')
        self.assertEqual(fn('sync')['state'], 'already-running')
        self.assertEqual(runner.call_count, 1)
        with self.assertRaises(ValueError):
            fn('delete')
        self.assertEqual(runner.call_count, 1)

    def test_launch_failures_remain_failures(self):
        fn, _ = self.launcher(result=1)
        self.assertFalse(fn('sync')['ok'])


if __name__ == '__main__':
    unittest.main()
