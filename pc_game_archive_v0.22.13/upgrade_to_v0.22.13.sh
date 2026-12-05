#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
sha256sum --check --quiet MANIFEST.sha256
PYTHONPATH=/usr/local/sbin python3 -B -m unittest discover -s . -q
exec python3 -B install.py "$@"
