"""The familiar Python entry point must invoke the current validated installer."""
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class EntrypointTests(unittest.TestCase):
    def test_ui_command_routes_to_current_installer_and_preserves_arguments(self):
        class InterceptExec(Exception):
            pass
        with patch('os.execv', side_effect=InterceptExec) as execute, patch.object(sys, 'argv', ['upgrade_ui.py', '--check']):
            with self.assertRaises(InterceptExec):
                runpy.run_path(str(ROOT / 'upgrade_ui.py'), run_name='__main__')
        execute.assert_called_once_with('/bin/bash', ['bash', str(ROOT / 'upgrade.sh'), '--check'])


if __name__ == '__main__':
    unittest.main()
