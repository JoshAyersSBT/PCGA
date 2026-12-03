#!/usr/bin/env bash
set -Eeuo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
command -v python3 >/dev/null 2>&1 || { printf 'PCGA needs Python 3.11 or newer. On Ubuntu: sudo apt install python3\n' >&2; exit 1; }
exec python3 "$HERE/installer/main.py" "$@"
