import {test} from 'node:test';
import assert from 'node:assert/strict';
import {RomMDisc} from './assets/romm-disc.mjs';
const tick = () => new Promise(resolve => setTimeout(resolve,10));
function fixture(size = 3*1024*1024) {
  const calls=[];
  const fetcher=async (url,options) => {
    calls.push(options.headers.Range);
    const [,a,b]=/bytes=(\d+)-(\d+)/.exec(options.headers.Range), start=Number(a),end=Number(b);
    return new Response(new Uint8Array(end-start+1).map((_,i)=>(start+i)%251),{status:206,headers:{'Content-Range':`bytes ${start}-${end}/${size}`}});
  };
  return {calls,fetcher};
}
test('disc probe, cross-block reads and bounded LRU', async () => {
  const {calls,fetcher}=fixture(30*1024*1024), module={HEAPU8:new Uint8Array(200)};
  const device=await RomMDisc.open(module,'/rom',assert.fail,fetcher);
  assert.equal(device.getFileSize(),30*1024*1024);
  device.read(0,1024*1024-10,100); await tick(); assert.equal(device.isDone(),true);
  for(let i=0;i<100;i++)assert.equal(module.HEAPU8[i],(1024*1024-10+i)%251);
  const count=calls.length; device.read(0,1024*1024-10,100);await tick();assert.equal(calls.length,count);
  for(let i=0;i<25;i++)await device.block(i);assert.equal(device.cache.size,16);
  assert.equal(calls[0],'bytes=0-0');
});
test('refuses full-file fallback, truncated ranges and changed size',async()=>{
  await assert.rejects(RomMDisc.open({},'/rom',()=>{},async()=>new Response('whole disc')));
  const d=new RomMDisc({},'/rom',500,()=>{},async()=>new Response('x',{status:206,headers:{'Content-Range':'bytes 0-499/500'}}));
  await assert.rejects(d.block(0),/truncated/);
  d.fetcher=async()=>new Response('x',{status:206,headers:{'Content-Range':'bytes 0-499/501'}});
  await assert.rejects(d.block(0),/invalid/);
});
test('network errors surface instead of an endless pending read',async()=>{
  let error;
  const d=new RomMDisc({HEAPU8:new Uint8Array(50)},'/rom',500,e=>error=e,async()=>{throw Error('offline')});
  d.read(0,0,10);await tick();assert.match(error.message,/offline/);assert.throws(()=>d.isDone(),/offline/);
});
test('invalid read boundaries fail before network access',async()=>{
  let error,called=false;
  const d=new RomMDisc({HEAPU8:new Uint8Array(50)},'/rom',500,e=>error=e,async()=>{called=true});
  d.read(0,499,10);await tick();assert.match(error.message,/Invalid/);assert.equal(called,false);
});
