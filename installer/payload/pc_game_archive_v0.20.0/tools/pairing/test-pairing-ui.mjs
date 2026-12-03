// Exercise the real portal script's lifecycle without network or browser SDKs.
import vm from 'node:vm';
import fs from 'node:fs';
import assert from 'node:assert/strict';
const script=fs.readFileSync(new URL('./portal-pairing.js',import.meta.url),'utf8');
const nodes=new Map(),events={},timers=new Map(),requests=[];
let timerId=0,codeNumber=0,clock=100000,serverStatus='pending',observer;
function node(id){if(!nodes.has(id))nodes.set(id,{value:'',textContent:'',hidden:false,disabled:false,handlers:{},
  addEventListener(name,fn){this.handlers[name]=fn;},removeAttribute(name){delete this[name];},
  classList:{contains(){return modalOpen;}},focus(){},select(){}});return nodes.get(id);}
let modalOpen=true;
const date=class extends Date{static now(){return clock;}};
const context={document:{getElementById:node},navigator:{},Date:date,
  setInterval(fn){const id=++timerId;timers.set(id,fn);return id;},clearInterval(id){timers.delete(id);},
  setTimeout(fn){const id=++timerId;timers.set(id,fn);return id;},clearTimeout(id){timers.delete(id);},
  MutationObserver:class{constructor(fn){observer=fn;}observe(){}},
  window:{addEventListener(name,fn){events[name]=fn;}},
  fetch:async(url,options)=>{const body=JSON.parse(options.body);requests.push(body);assert.equal(url,'/api/mobile-pairing');
    const code=String(++codeNumber).padStart(43,'A');
    return {ok:true,json:async()=>body.action==='create'?{code_id:code,qr_svg:'PHN2Zy8+',pairing_link:'pcga://pair?test',expires_in:300}:
      {status:body.action==='cancel'?'cancelled':serverStatus,expires_in:300}};}};
vm.runInNewContext(script,context);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const click=async id=>{node(id).handlers.click();await flush();};
await click('pcga-pair-create');
assert.equal(node('pcga-pair-display').hidden,false);
assert.ok(node('pcga-pair-qr').src.startsWith('data:image/svg+xml;base64,'));
assert.match(node('pcga-pair-countdown').textContent,/5:00/);
await click('pcga-pair-cancel');
assert.equal(node('pcga-pair-display').hidden,true);assert.equal(node('pcga-pair-link').value,'');
assert.equal(requests.at(-1).action,'cancel');
await click('pcga-pair-create');
serverStatus='paired';
for(const fn of [...timers.values()])fn();await flush();
assert.match(node('pcga-pair-message').textContent,/Device paired/);
assert.equal(node('pcga-pair-display').hidden,true);
serverStatus='pending';await click('pcga-pair-create');
clock+=301000;
// Only the countdown callback is needed to expire the display.
timers.values().next().value();await flush();
assert.match(node('pcga-pair-message').textContent,/Code expired/);
assert.equal(node('pcga-pair-display').hidden,true);
await click('pcga-pair-create');modalOpen=false;observer();await flush();
assert.equal(requests.at(-1).action,'cancel');assert.equal(node('pcga-pair-display').hidden,true);
modalOpen=true;await click('pcga-pair-create');events.pagehide();await flush();
assert.equal(requests.at(-1).action,'cancel');assert.equal(node('pcga-pair-qr').src,undefined);
console.log('PASS: portal QR display, countdown, cancellation, pairing confirmation, expiry and modal/page exit.');
