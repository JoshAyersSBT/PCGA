'use strict';

const { isIPv4 } = require('node:net');

function toNumber(address) {
  return address.split('.').reduce((value, part) => (value * 256 + Number(part)) >>> 0, 0);
}

function toAddress(value) {
  return [24, 16, 8, 0].map(shift => (value >>> shift) & 255).join('.');
}

function isPrivate(address) {
  const [first, second] = address.split('.').map(Number);
  return first === 10 || (first === 172 && second >= 16 && second <= 31) || (first === 192 && second === 168);
}

function localCandidates(interfaces, rememberedHost, limit = 512) {
  const candidates = new Set();
  const scanRanges = new Map();
  const ownAddresses = new Set();
  for (const rows of Object.values(interfaces)) {
    for (const iface of rows || []) {
      if (!iface.internal && isIPv4(iface.address)) ownAddresses.add(iface.address);
      const [address, bits] = (iface.cidr || '').split('/');
      const prefix = Number(bits);
      if (iface.internal || !isIPv4(address) || !isPrivate(address) || address !== iface.address
          || !Number.isInteger(prefix) || prefix < 8 || prefix > 30) continue;
      const ip = toNumber(address);
      const size = 2 ** (32 - prefix);
      const network = Math.floor(ip / size) * size;
      const nearby = Math.floor(ip / 256) * 256;
      const first = Math.max(network + 1, nearby);
      const last = Math.min(network + size - 2, nearby + 255);
      scanRanges.set(`${first}:${last}`, { first, last });
    }
  }
  if (isIPv4(rememberedHost) && isPrivate(rememberedHost) && !ownAddresses.has(rememberedHost)) {
    const prior = toNumber(rememberedHost);
    if ([...scanRanges.values()].some(({ first, last }) => prior >= first && prior <= last)) {
      candidates.add(rememberedHost);
    }
  }
  for (let offset = 0; offset < 256 && candidates.size < limit; offset++) {
    for (const { first, last } of scanRanges.values()) {
      if (first + offset > last) continue;
      const host = toAddress(first + offset);
      if (!ownAddresses.has(host)) candidates.add(host);
      if (candidates.size >= limit) break;
    }
  }
  return [...candidates];
}

module.exports = { localCandidates };
