import sys
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_pairing as upgrade


class VenvRecoveryTests(unittest.TestCase):
    def test_missing_ensurepip_installs_matching_package_then_builds(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            common = types.SimpleNamespace(run=Mock(side_effect=[types.SimpleNamespace(returncode=1), None, None, None]))
            with patch.object(upgrade.shutil, 'which', return_value='/usr/bin/apt-get'):
                upgrade.ensure_runtime_venv(common, root, root / 'unit')
            commands = [call.args[0] for call in common.run.call_args_list]
            self.assertEqual(commands[1][-1], f'python{sys.version_info.major}.{sys.version_info.minor}-venv')
            self.assertEqual(commands[2][1:3], ['-m', 'venv'])

    def test_partial_environment_is_recreated_without_deleting_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root / 'venv/bin').mkdir(parents=True)
            (root / 'venv/bin/python').write_text('partial')
            common = types.SimpleNamespace(run=Mock(side_effect=[types.SimpleNamespace(returncode=1), types.SimpleNamespace(returncode=0), None, None]))
            upgrade.ensure_runtime_venv(common, root, root / 'unit')
            self.assertEqual(common.run.call_args_list[2].args[0][1:3], ['-m', 'venv'])
            self.assertTrue((root / 'venv/bin/python').exists())

    def test_healthy_environment_is_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root / 'venv/bin').mkdir(parents=True)
            (root / 'venv/bin/python').touch()
            common = types.SimpleNamespace(run=Mock(return_value=types.SimpleNamespace(returncode=0)))
            upgrade.ensure_runtime_venv(common, root, root / 'unit')
            common.run.assert_called_once()

    def test_referenced_partial_environment_is_not_modified(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); unit = root / 'unit'; unit.write_text(str(root / 'venv'))
            common = types.SimpleNamespace(run=Mock())
            with self.assertRaisesRegex(RuntimeError, 'refusing'):
                upgrade.ensure_runtime_venv(common, root, unit)
            common.run.assert_not_called()


if __name__ == '__main__': unittest.main()
