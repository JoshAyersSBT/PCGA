#!/usr/bin/env bash
set -Eeuo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"
sha256sum --check --quiet MANIFEST.sha256
export PYTHONDONTWRITEBYTECODE=1
export PCGA_REQUIRE_NATIVE_RETENTION=1
command -v rsync >/dev/null
python3 -m unittest discover -s tests -p 'test_*.py' -q
exec python3 install.py "$@"
