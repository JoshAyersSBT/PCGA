"""Versioned setup preferences. Shared validation, with no shell or service access."""
import ipaddress
from pathlib import Path
import re

FIELDS = {'storage', 'admin_user', 'gpu', 'media_drives', 'enable_immich', 'lan_ip', 'skip_nvidia_driver'}


def validate_preferences(data, *, users, drives):
    if not isinstance(data, dict) or set(data)-FIELDS:
        raise ValueError('The setup preferences contain unknown fields.')
    result = {'storage':data.get('storage', '/srv/pc-game-archive'),
              'admin_user':data.get('admin_user', ''), 'gpu':data.get('gpu', 'auto'),
              'media_drives':data.get('media_drives', []), 'enable_immich':data.get('enable_immich', True),
              'lan_ip':data.get('lan_ip', ''), 'skip_nvidia_driver':data.get('skip_nvidia_driver', False)}
    errors = {}
    path = result['storage']
    if not isinstance(path, str) or not re.fullmatch(r'/[A-Za-z0-9_./-]+', path) or path == '/' or '..' in Path(path).parts:
        errors['storage'] = 'Choose an absolute local mount path without spaces or parent traversal.'
    if not isinstance(result['admin_user'], str) or result['admin_user'] not in users or result['admin_user'] == 'root':
        errors['admin_user'] = 'Choose an existing regular administrator account.'
    if result['gpu'] not in ['auto', 'amd', 'intel', 'nvidia', 'none']:
        errors['gpu'] = 'Choose one of the available GPU modes.'
    selected = result['media_drives']
    if not isinstance(selected, list) or any(not isinstance(d, str) or d not in drives for d in selected) or len(set(selected)) != len(selected):
        errors['media_drives'] = 'Choose only the optical drives detected on this host.'
    for name in ['enable_immich', 'skip_nvidia_driver']:
        if type(result[name]) is not bool:
            errors[name] = 'Choose enabled or disabled.'
    address = result['lan_ip']
    if not isinstance(address, str):
        errors['lan_ip'] = 'Enter a private IPv4 address, or leave this blank for detection.'
    elif address:
        try:
            value = ipaddress.IPv4Address(address)
            if not any(value in ipaddress.IPv4Network(block) for block in ['10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16']):
                raise ValueError()
        except ValueError:
            errors['lan_ip'] = 'Enter the reserved private IPv4 address of this server.'
    return result, errors


def cli_arguments(preferences):
    result = ['--apply', '--yes', '--experimental-fresh', '--storage', preferences['storage'],
              '--admin-user', preferences['admin_user'], '--gpu', preferences['gpu']]
    if preferences['lan_ip']:
        result += ['--lan-ip', preferences['lan_ip']]
    if not preferences['enable_immich']:
        result.append('--no-immich')
    if preferences['skip_nvidia_driver']:
        result.append('--skip-nvidia-driver')
    for drive in preferences['media_drives']:
        result += ['--media-drive', drive]
    return result
