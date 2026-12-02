let info=null,started=false,runtimeLoaded=false,savedStates=[],stateBytes=null;
const title=document.getElementById('title'),meta=document.getElementById('meta'),core=document.getElementById('core'),bios=document.getElementById('bios'),start=document.getElementById('start'),loading=document.getElementById('loading'),err=document.getElementById('error'),stateSelect=document.getElementById('state'),resumeStatus=document.getElementById('resume-status'),retryStates=document.getElementById('retry-states'),chooseState=document.getElementById('choose-state');
const parameters=new URLSearchParams(location.search),requestedState=parameters.get('state');
const pauseGame=()=>{try{window.EJS_emulator?.pause()}catch(_){}};
function fail(message,recoverable=false){loading.style.display='none';err.style.display='block';document.getElementById('error-message').textContent=message;start.disabled=!recoverable;if(recoverable){started=false;core.disabled=!!stateSelect.value;bios.disabled=false;stateSelect.disabled=false}else if(runtimeLoaded){pauseGame();chooseState.hidden=false}}
function stateSelection(){if(started)return;const state=savedStates.find(x=>String(x.id)===stateSelect.value);if(state){core.value=state.core;core.disabled=true;start.textContent='Resume game';resumeStatus.textContent='Resume '+state.name+' using '+state.core+'. States need a compatible core version.'}else{core.disabled=false;start.textContent='Start game';resumeStatus.textContent='Start without a RomM state. Browser quick saves remain available in the emulator menu.'}err.style.display='none';loading.style.display='grid';loading.textContent=state?'Press Resume game to open the selected RomM state.':'Choose emulator options, then press Start game.';start.disabled=false}
async function loadStates(){
 stateSelect.disabled=true;retryStates.hidden=true;
 try{
  const response=await fetch(`/api/games/rom/${ROM_ID}/states`,{cache:'no-store'}),data=await response.json();if(!response.ok||!data.available)throw Error(data.detail||'RomM saved states are unavailable.');
  savedStates=Array.isArray(data.items)?data.items:[];stateSelect.replaceChildren(new Option('Start without a RomM state',''));
  for(const state of savedStates){const option=new Option(state.name+' · '+(state.core||state.emulator||'Core unknown')+(state.can_resume?'':' · unavailable'),String(state.id));option.disabled=!state.can_resume;option.title=state.reason||'Requires the original core and a compatible core version.';stateSelect.add(option)}
  stateSelect.disabled=false;
  if(requestedState){const requested=savedStates.find(x=>String(x.id)===requestedState);if(!requested?.can_resume){stateSelection();fail(requested?.reason||'This saved state is no longer available for this game. Choose another state or start without a RomM state.',true);return false}stateSelect.value=String(requested.id)}
  stateSelection();return true;
 }catch(e){stateSelect.replaceChildren(new Option('Saved states unavailable',''));stateSelect.disabled=true;retryStates.hidden=false;resumeStatus.textContent=e.message||'RomM saved states are unavailable.';start.disabled=!!requestedState;if(requestedState)fail('The requested saved state could not be checked. Retry saved states or start without a RomM state.');else{loading.textContent='Saved states could not be checked. Retry, or press Start game to play without a RomM state.';start.disabled=false}return false}
}
async function init(){try{
 const response=await fetch(`/api/games/rom/${ROM_ID}`,{cache:'no-store'}),d=await response.json();if(!response.ok)throw Error(d.detail||d.error||response.status);info=d;
 if(d.engine==='playjs'&&d.player_url){if(requestedState)throw Error('Play! cannot open RomM emulator states. Open PS2 normally and use its memory-card backup controls.');location.replace(d.player_url);return}
 if(!d.playable||!d.content_url||!d.cores?.length)throw Error('This game does not have a PCGA browser-emulator mapping.');
 title.firstChild.textContent=d.name||'Console Game';document.title=(d.name||'Console Game')+' · PCGA';meta.textContent=d.platform||d.platform_slug||'';core.replaceChildren(...d.cores.map(x=>new Option(x,x)));core.value=d.default_core||d.cores[0];
 let firmwareCount=0;if(d.platform_id){const response=await fetch(`/api/games/firmware?platform_id=${encodeURIComponent(d.platform_id)}`,{cache:'no-store'});if(response.ok){const data=await response.json(),firmware=data.items||[];firmwareCount=firmware.length;for(const f of firmware)bios.add(new Option(f.name||f.file_name,f.content_url));if(firmwareCount)bios.selectedIndex=1}}
 const ready=await loadStates();if(ready&&!requestedState&&!parameters.has('setup')&&!savedStates.some(x=>x.can_resume)&&d.cores.length===1&&!firmwareCount)await startEmulator();
 }catch(e){fail('Unable to prepare emulator: '+(e.message||e))}}
async function readState(state){
 // The server checks ROM ownership, exact core, current file size and an
 // allowlisted upstream path again. Do not accept a content URL from a query.
 const response=await fetch(`/api/games/rom/${ROM_ID}/states/${state.id}/content?core=${encodeURIComponent(core.value)}`,{cache:'no-store'});
 if(!response.ok){const error=await response.json().catch(()=>({}));throw Error(error.detail||'The saved-state download failed.')}
 const bytes=new Uint8Array(await response.arrayBuffer());if(!bytes.byteLength||bytes.byteLength!==state.size_bytes||bytes.byteLength>128*1048576)throw Error('The saved-state file is incomplete or changed. Refresh saved states and retry.');return bytes;
}
async function applyState(){
 if(!stateBytes)return;
 // Match RomM's bundled EmulatorJS adapter: wait for the game manager and
 // initial frames before injecting a state (threaded cores boot asynchronously).
 const deadline=Date.now()+10000;let manager;
 while(Date.now()<deadline){manager=window.EJS_emulator?.gameManager;if(manager?.FS&&typeof manager.loadState==='function')break;await new Promise(resolve=>setTimeout(resolve,100))}
 if(!manager?.FS||typeof manager.loadState!=='function')throw Error('The emulator did not become ready to open this state.');
 if(typeof manager.supportsStates!=='function'||!manager.supportsStates())throw Error('The selected emulator core does not support saved states.');
 await new Promise(resolve=>setTimeout(resolve,500));manager.loadState(stateBytes);stateBytes=null;
 const state=savedStates.find(x=>String(x.id)===stateSelect.value);resumeStatus.textContent='RomM state · '+state.name+' · '+core.value; // EmulatorJS reports core-level restore errors in its own message area.
}
async function startEmulator(){
 if(started||!info)return;started=true;err.style.display='none';start.disabled=true;core.disabled=true;bios.disabled=true;stateSelect.disabled=true;loading.style.display='grid';loading.textContent='Checking emulator pipeline…';
 try{
  const response=await fetch('/api/games/health?refresh=1',{cache:'no-store'}),data=await response.json().catch(()=>({}));if(!response.ok||!data.available)throw Error(data.detail||'The emulator pipeline is unavailable.');
  const selected=core.value||info.default_core;if(['dosbox_pure','ppsspp','azahar'].includes(selected)&&!crossOriginIsolated)throw Error('This emulator core requires cross-origin isolation.');
  const state=savedStates.find(x=>String(x.id)===stateSelect.value);if(state){if(!state.can_resume||state.core!==selected)throw Error('The selected state and emulator core do not match.');loading.textContent='Downloading RomM saved state…';stateBytes=await readState(state)}
  window.EJS_player='#game';window.EJS_core=selected;window.EJS_pathtodata='/api/games/ejs/';window.EJS_gameUrl=info.content_url;window.EJS_gameID=info.id;window.EJS_gameName=info.name;window.EJS_biosUrl=bios.value||'';window.EJS_color=getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()||'#e8a15e';window.EJS_backgroundColor=getComputedStyle(document.documentElement).getPropertyValue('--panel-solid').trim()||'#050403';window.EJS_alignStartButton='center';window.EJS_startOnLoaded=true;window.EJS_fullscreenOnLoaded=false;window.EJS_threads=['dosbox_pure','ppsspp','azahar'].includes(selected);window.EJS_controlScheme=info.control_scheme||null;window.EJS_defaultOptions={'save-state-location':'browser',rewindEnabled:'enabled'};window.EJS_netplayServer='';window.EJS_disableAutoLang=true;
  loading.textContent=state?'Starting emulator to resume saved state…':'Loading EmulatorJS…';
  const timer=setTimeout(()=>fail('The game did not start within 90 seconds. Check the emulator pipeline, then reload to retry.'),90000);
  window.EJS_onGameStart=async()=>{
   clearTimeout(timer);chooseState.hidden=false;
   try{if(stateBytes){loading.textContent='Opening RomM saved state…';await applyState()}loading.style.display='none';document.body.classList.add('playing')}catch(e){stateBytes=null;fail('Unable to open saved state: '+(e.message||e));return}
   fetch('/api/control/game-activity',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:'console-game',id:String(info.id),title:info.name||'Console Game',subtitle:info.platform||info.platform_slug||'Console Game',platform:info.platform||'',platform_slug:info.platform_slug||'',art_url:info.metadata_state==='identified'?(info.cover_url||''):''})}).catch(()=>{});
  };
  const script=document.createElement('script');script.src='/api/games/ejs/loader.js';script.onerror=()=>{clearTimeout(timer);stateBytes=null;fail('The EmulatorJS runtime could not be loaded. Reload to retry.');chooseState.hidden=false};runtimeLoaded=true;document.body.appendChild(script);
 }catch(e){stateBytes=null;fail('Unable to start game: '+(e.message||e),!runtimeLoaded)}
}
start.addEventListener('click',startEmulator);stateSelect.addEventListener('change',stateSelection);retryStates.addEventListener('click',loadStates);
chooseState.addEventListener('click',()=>{if(confirm('Leave this session to choose a RomM state? Save your progress first.'))location.assign(location.pathname+'?setup=1')});
init();
