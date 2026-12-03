const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
function setup(auto=true){
  const handlers={},timers=new Map();let timer=0;
  const label={textContent:''},focus=[];
  const el={hidden:true,innerHTML:'',querySelector:s=>s==='[data-tv-countdown]'?label:{focus:()=>focus.push(s)}};
  const context={videoPrefs:{autoplayNext:auto},videoPendingNext:null,videoPortalPlayer:{active:true},videoPlayer:{ended:true,addEventListener:(event,fn)=>(handlers['video:'+event]??=[]).push(fn)},
    hideVideoFinished(){context.cancelTvCountdown();el.hidden=true},
    cancelVideoIdle(){},reportVideoPortal:async()=>{},saveVideoPrefs(){},esc:s=>String(s),
    document:{getElementById:id=>id==='video-finished'?el:null,querySelector:s=>s==='[data-tv-countdown]'?label:{focus(){}},addEventListener:(event,fn)=>(handlers[event]??=[]).push(fn)},
    setInterval:fn=>{timers.set(++timer,fn);return timer},clearInterval:id=>timers.delete(id),
    fetch:async()=>({ok:true,json:async()=>({next_episode:{id:'e2',name:'Second',subtitle:'S01E02',type:'Episode'}})}),
    URLSearchParams,playVideoItem:async(...args)=>context.plays.push(args),plays:[]};
  vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'tv_episode.js'),'utf8'),context);
  return{context,handlers,timers,el,label,focus,run:code=>vm.runInContext(code,context),tick:()=>[...timers.values()].forEach(fn=>fn())};
}
test('autoplay off exposes manual continuation without timer',async()=>{
 const s=setup(false);await s.run("tvEpisodeStarted({id:'e1',type:'Episode'}); finishVideoIntentionally()");
 assert.equal(s.timers.size,0);assert.match(s.el.innerHTML,/Play next episode/);assert.equal(s.context.plays.length,0);
});
test('countdown advances exactly once with same player transition',async()=>{
 const s=setup();await s.run("tvEpisodeStarted({id:'e1',type:'Episode'}); finishVideoIntentionally()");
 assert.equal(s.timers.size,1);assert.equal(s.focus[0],'[data-tv-cancel]');
 for(let n=0;n<8;n++)s.tick();await Promise.resolve();
 assert.equal(s.timers.size,0);assert.equal(s.context.plays.length,1);
 assert.equal(s.context.plays[0][0].id,'e2');assert.equal(s.context.plays[0][2].episodeTransition,true);
});
test('cancel countdown leaves manual play available',async()=>{
 const s=setup();await s.run("tvEpisodeStarted({id:'e1',type:'Episode'}); finishVideoIntentionally()");
 const button={hidden:false};const event={target:{closest:selector=>selector==='[data-tv-cancel]'?button:button}};
 s.handlers.click[0](event);for(let n=0;n<12;n++)s.tick();
 assert.equal(s.context.plays.length,0);assert.equal(s.timers.size,0);assert.match(s.label.textContent,/canceled/);
});
test('stale next lookup cannot replace a newer episode',async()=>{
 const s=setup();let complete;
 s.context.fetch=()=>new Promise(resolve=>{complete=resolve});
 const old=s.run("tvLoadNext({id:'e1',type:'Episode'})");
 await s.run("tvLoadNext({id:'movie',type:'Movie'})");
 complete({ok:true,json:async()=>({next_episode:{id:'wrong'}})});await old;
 assert.equal(s.context.videoPendingNext,null);
});
test('close while waiting prevents completion overlay',async()=>{
 const s=setup();let complete;
 s.context.fetch=()=>new Promise(resolve=>{complete=resolve});
 const pending=s.run("tvEpisodeStarted({id:'e1',type:'Episode'}); finishVideoIntentionally()");
 s.run('++tvFinishGeneration;videoPortalPlayer.active=false');
 complete({ok:true,json:async()=>({next_episode:{id:'e2'}})});await pending;
 assert.equal(s.el.hidden,true);assert.equal(s.timers.size,0);
});
test('lookup error and movies never start autoplay',async()=>{
 const s=setup();s.context.fetch=async()=>{throw Error('offline')};
 await s.run("tvEpisodeStarted({id:'e1',type:'Episode'}); finishVideoIntentionally()");
 assert.equal(s.timers.size,0);assert.doesNotMatch(s.el.innerHTML,/data-video-next/);
 const t=setup();await t.run("tvEpisodeStarted({id:'m',type:'Movie'}); finishVideoIntentionally()");
 assert.equal(t.timers.size,0);assert.equal(t.context.plays.length,0);
});
test('replaying or seeking cancels automatic continuation',async()=>{
 for(const event of ['play','seeking']){
  const s=setup();await s.run("tvEpisodeStarted({id:'e1',type:'Episode'}); finishVideoIntentionally()");
  s.handlers['video:'+event][0]();for(let n=0;n<9;n++)s.tick();
  assert.equal(s.el.hidden,true);assert.equal(s.timers.size,0);assert.equal(s.context.plays.length,0);
 }
});
