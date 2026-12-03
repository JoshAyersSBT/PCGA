#!/usr/bin/env python3
"""Rebuild the 0.20.0 component and browser preview from reviewed patch inputs."""
from pathlib import Path
import sys
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import upgrade_pairing

server = upgrade_pairing.patched((ROOT / 'tools/server-v0.19.76-reference.py').read_text(encoding='utf-8'))
(ROOT / 'components/pcga-status-server.py').write_text(server, encoding='utf-8', newline='\n')
(ROOT / 'components/pcga-netbird-remote').write_text(upgrade_pairing.patch_netbird((ROOT / 'tools/netbird-remote-v0.19.76-reference.py').read_text(encoding='utf-8')), encoding='utf-8', newline='\n')
(ROOT / 'components/pcga-control').write_text(upgrade_pairing.patch_control_version((ROOT / 'components/pcga-control').read_text(encoding='utf-8')), encoding='utf-8', newline='\n')
(ROOT / 'tools/portal-v0.20.0.html').write_text(upgrade_pairing.portal_html(), encoding='utf-8', newline='\n')
print('Assembled PCGA 0.20.0 portal, QR adapter and guarded NetBird settings bridge.')
