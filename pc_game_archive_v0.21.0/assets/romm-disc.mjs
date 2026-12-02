// Adapter for Play!'s asynchronous discImageDevice ABI. ROMs remain in RomM.
export class RomMDisc {
  constructor(module, url, size, onError, fetcher = (...args) => fetch(...args)) {
    this.module = module; this.url = url; this.size = size;
    this.onError = onError; this.fetcher = fetcher;
    this.done = true; this.error = null; this.cache = new Map();
    this.blockSize = 1024 * 1024;
  }
  static async open(module, url, onError, fetcher = (...args) => fetch(...args)) {
    const r = await fetcher(url, {headers: {Range: 'bytes=0-0'}, cache: 'no-store'});
    const match = /^bytes 0-0\/(\d+)$/.exec(r.headers.get('Content-Range') || '');
    if (r.status !== 206 || !match) {
      await r.body?.cancel();
      throw Error('RomM must support byte-range reads for this disc.');
    }
    if ((await r.arrayBuffer()).byteLength !== 1) throw Error('Invalid RomM range response.');
    const size = Number(match[1]);
    if (!Number.isSafeInteger(size) || size < 1) throw Error('Invalid disc size.');
    return new RomMDisc(module, url, size, onError, fetcher);
  }
  getFileSize() { return this.size; }
  isDone() { if (this.error) throw this.error; return this.done; }
  async block(index) {
    if (this.cache.has(index)) {
      const data = this.cache.get(index); this.cache.delete(index); this.cache.set(index, data); return data;
    }
    const start = index * this.blockSize, end = Math.min(start + this.blockSize, this.size) - 1;
    const r = await this.fetcher(this.url, {headers: {Range: `bytes=${start}-${end}`}, cache: 'no-store'});
    if (r.status !== 206 || r.headers.get('Content-Range') !== `bytes ${start}-${end}/${this.size}`) {
      await r.body?.cancel(); throw Error('RomM returned an invalid disc range. Reload to retry.');
    }
    const data = new Uint8Array(await r.arrayBuffer());
    if (data.length !== end - start + 1) throw Error('RomM returned a truncated disc range.');
    this.cache.set(index, data);
    while (this.cache.size > 16) this.cache.delete(this.cache.keys().next().value);
    return data;
  }
  read(ptr, offset, size) {
    this.done = false;
    (async () => {
      if (![ptr, offset, size].every(Number.isSafeInteger) || ptr < 0 || offset < 0 || size < 0 ||
          size > 8 * this.blockSize || offset + size > this.size || ptr + size > this.module.HEAPU8.length)
        throw Error('Invalid disc read requested by Play!.');
      let copied = 0;
      while (copied < size) {
        const position = offset + copied, index = Math.floor(position / this.blockSize);
        const block = await this.block(index), within = position % this.blockSize;
        const count = Math.min(size - copied, block.length - within);
        this.module.HEAPU8.set(block.subarray(within, within + count), ptr + copied);
        copied += count;
      }
      this.done = true;
    })().catch(error => { this.error = error; this.onError(error); });
  }
}
