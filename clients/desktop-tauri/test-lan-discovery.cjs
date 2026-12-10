'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { localCandidates } = require('./backend/lan-discovery.cjs');

const iface = (address, prefix) => [{ address, cidr: `${address}/${prefix}`, internal: false }];

test('discovers Wi-Fi when VPN and virtual adapters appear before it', () => {
  const adapters = {
    VPN: iface('10.2.0.2', 32),
    wt0: iface('100.117.98.54', 16),
    virtual: iface('172.18.176.1', 20),
    wifi: iface('192.168.50.20', 22),
  };
  const candidates = localCandidates(adapters);
  assert.ok(candidates.includes('192.168.50.45'));
  assert.ok(!candidates.includes('192.168.50.20'));
  assert.ok(candidates.every(host => !host.startsWith('10.2.0.') && !host.startsWith('100.')));
  assert.equal(localCandidates(adapters, '192.168.50.45')[0], '192.168.50.45');
});

test('balances the scan cap and stays within small directly attached subnets', () => {
  const candidates = localCandidates({ first: iface('10.5.0.18', 28), second: iface('192.168.1.50', 24) }, '192.168.88.5', 6);
  assert.deepEqual(candidates, ['10.5.0.17', '192.168.1.1', '192.168.1.2', '10.5.0.19', '192.168.1.3', '10.5.0.20']);
});
