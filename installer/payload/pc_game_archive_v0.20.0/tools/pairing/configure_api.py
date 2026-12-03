def configure_api(req=None):
    import re
    from urllib.parse import urlsplit
    req = req if isinstance(req, dict) else read_payload()
    token = str(req.get('api_token') or '').strip()
    group = str(req.get('mobile_group_id') or '').strip()
    management = str(req.get('management_url') or '').strip().rstrip('/')
    if not token:
        try: token = MANAGEMENT_API_TOKEN.read_text().strip()
        except OSError: token = ''
    if not token or len(token) > 4096 or any(ch in token for ch in '\r\n'):
        return {'ok': False, 'provider': 'netbird', 'error': 'api-token-required',
                'detail': 'Save a NetBird enrollment API token on this server.'}
    if group and not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', group):
        return {'ok': False, 'provider': 'netbird', 'error': 'invalid-mobile-group',
                'detail': 'Enter the ID of the NetBird group that permits the intended mobile media access.'}
    if management:
        uri = urlsplit(management)
        if uri.scheme != 'https' or not uri.hostname or uri.username or uri.password or uri.path not in ('', '/') or uri.query or uri.fragment or len(management) > 512 or any(ch in management for ch in '\r\n'):
            return {'ok': False, 'provider': 'netbird', 'error': 'invalid-management-url', 'detail': 'Use a NetBird HTTPS origin without a path or credentials.'}
    try:
        _write_secret(MANAGEMENT_API_TOKEN, token)
        if management:
            _write_secret(MANAGEMENT_URL, management)
            _write_secret(SETUP_DIR / 'enrollment-management-url', management)
        if group: _write_secret(SETUP_DIR / 'mobile-group-id', group)
    except OSError:
        return {'ok': False, 'provider': 'netbird', 'error': 'settings-write-failed', 'detail': 'Could not save all enrollment settings. Check server permissions and free space.'}
    try:
        applied = run(['/usr/local/sbin/pcga-device-pairing', 'configure'], timeout=45)
        reply = json.loads(applied.stdout) if applied.returncode == 0 else {}
    except (OSError, ValueError):
        reply = {}
    ready = reply.get('ok') is True and reply.get('configured') is True
    return {'ok': True, 'provider': 'netbird', 'client_enrollment_ready': True,
            'pairing_ready': ready, 'configured': status().get('configured', False),
            'detail': 'Enrollment settings saved. QR pairing is ready.' if ready else 'Enrollment settings saved. QR pairing needs a mobile group and a running pairing service; check the server setup.'}
