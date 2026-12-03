#!/usr/bin/env bash
set -Eeuo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
[[ $EUID -eq 0 ]] || exec sudo -E bash "$0" "$@"
cd "$HERE"
export PYTHONDONTWRITEBYTECODE=1
sha256sum --check --quiet MANIFEST.sha256
python3 -m unittest discover -s "$HERE/tests" -p 'test_venv_recovery200.py' -q
python3 -m unittest discover -s "$HERE/tests" -p 'test_selfhosted_netbird200.py' -q
python3 -m unittest discover -s "$HERE/tests" -p 'test_pairing_release200.py' -q
python3 -m unittest discover -s "$HERE/tests" -p 'test_versions200.py' -q
python3 -m unittest discover -s "$HERE/tests" -p 'test_tv1976.py' -q
python3 -m unittest discover -s "$HERE/tests" -p 'test_album_download1975.py' -q
python3 "$HERE/upgrade_pairing.py" "$@"
