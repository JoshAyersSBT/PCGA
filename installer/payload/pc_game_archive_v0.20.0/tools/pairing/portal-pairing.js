(function () {
  'use strict';
  var create = document.getElementById('pcga-pair-create');
  if (!create) return;
  var display = document.getElementById('pcga-pair-display'), image = document.getElementById('pcga-pair-qr');
  var message = document.getElementById('pcga-pair-message'), countdown = document.getElementById('pcga-pair-countdown');
  var link = document.getElementById('pcga-pair-link'), code = '', expires = 0, timer = null, poll = null, sequence = 0;
  function clear() {
    clearInterval(timer); clearTimeout(poll); timer = poll = null;
    code = ''; link.value = ''; image.removeAttribute('src'); display.hidden = true;
    create.textContent = 'Show pairing QR code';
  }
  function api(body, keepalive) {
    return fetch('/api/mobile-pairing', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body), credentials: 'same-origin', cache: 'no-store', keepalive: !!keepalive})
      .then(function (response) { return response.json().then(function (value) {
        if (!response.ok) throw new Error(value.error || 'pairing-unavailable');
        return value;
      }); });
  }
  function errorText(error) {
    if (error.message === 'pairing-not-configured') return 'Finish server setup below: save a NetBird enrollment API token and the mobile access group ID, then show a new code. These credentials stay on the server.';
    if (error.message === 'https-required' || error.message === 'same-origin-required') return 'Open this PCGA Control Center over HTTPS to show a pairing code.';
    if (error.message === 'pairing-code-not-found') return 'This code was replaced. Show a new code and scan it again.';
    return 'Pairing service unavailable. Check that the server pairing companion and portal connection are configured, then try again.';
  }
  function tick() {
    var seconds = Math.max(0, Math.ceil((expires - Date.now()) / 1000));
    countdown.textContent = 'Expires in ' + Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
    if (!seconds) { clear(); message.textContent = 'Code expired. Show a new code to continue.'; }
  }
  function check(current, ticket) {
    api({action: 'status', code_id: current}).then(function (value) {
      if (ticket !== sequence || current !== code) return;
      if (value.status !== 'pending') {
        clear(); message.textContent = value.status === 'paired' ? 'Device paired. Finish private access setup on the phone with Proton active.' : 'Code no longer active. Show a new code to continue.';
        return;
      }
      expires = Date.now() + value.expires_in * 1000; tick();
      if (code) poll = setTimeout(function () { check(current, ticket); }, 2500);
    }).catch(function (error) {
      if (ticket !== sequence || current !== code) return;
      clear(); message.textContent = errorText(error);
    });
  }
  create.addEventListener('click', function () {
    var ticket = ++sequence;
    clear(); create.disabled = true; message.textContent = 'Creating a one-use pairing code…';
    api({action: 'create'}).then(function (value) {
      if (ticket !== sequence) { api({action: 'cancel', code_id: value.code_id}, true).catch(function () {}); return; }
      if (typeof value.qr_svg !== 'string' || !/^[A-Za-z0-9+/=]+$/.test(value.qr_svg) || !/^pcga:\/\/pair\?/.test(value.pairing_link) || !/^[A-Za-z0-9_-]{43}$/.test(value.code_id)) throw new Error('invalid-response');
      code = value.code_id; link.value = value.pairing_link;
      image.src = 'data:image/svg+xml;base64,' + value.qr_svg;
      display.hidden = false; create.textContent = 'Replace with new code';
      message.textContent = 'Scan this code on the phone, then confirm the server. Keep this screen open until it says Device paired.';
      expires = Date.now() + value.expires_in * 1000;
      timer = setInterval(tick, 1000); tick(); check(code, ticket);
    }).catch(function (error) { if (ticket === sequence) { clear(); message.textContent = errorText(error); } })
      .finally(function () { if (ticket === sequence) create.disabled = false; });
  });
  function cancel() {
    var old = code, ticket = ++sequence; clear(); create.disabled = false;
    if (!old) return;
    message.textContent = 'Cancelling code…';
    api({action: 'cancel', code_id: old}).then(function (value) { if (ticket === sequence) message.textContent = value.status === 'paired' ? 'Device already paired. Hiding its used code does not revoke the device.' : 'Code cancelled. It can no longer pair a device.'; })
      .catch(function () { if (ticket === sequence) message.textContent = 'Code hidden. Cancellation could not be confirmed; it expires within five minutes. Show a new code to replace it.'; });
  }
  document.getElementById('pcga-pair-cancel').addEventListener('click', cancel);
  var modal = document.getElementById('settings-modal');
  if (modal) new MutationObserver(function () {
    if (!modal.classList.contains('show')) cancel();
  }).observe(modal, {attributes: true, attributeFilter: ['class']});
  document.getElementById('pcga-pair-copy').addEventListener('click', function () {
    if (navigator.clipboard && code) navigator.clipboard.writeText(link.value).then(function () {
      message.textContent = 'Temporary link copied. Share it only with the device you are pairing.';
    }).catch(function () { message.textContent = 'Copy unavailable. Select the temporary link manually or scan the QR code.'; });
    else { link.focus(); link.select(); }
  });
  window.addEventListener('pagehide', function () {
    var old = code; ++sequence; clear();
    if (old) api({action: 'cancel', code_id: old}, true).catch(function () {});
  });
}());
