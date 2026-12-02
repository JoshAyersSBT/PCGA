#!/bin/bash
set -Eeuo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"
sha256sum --check --quiet MANIFEST.sha256
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -p 'test_*.py' -q
python3 tests/native_encode_smoke.py
python3 install.py --check
exec python3 install.py "$@"
