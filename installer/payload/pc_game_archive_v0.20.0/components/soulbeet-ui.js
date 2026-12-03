async function openSoulbeetSource(){
 audioHubMode='soulbeet';
 const box=document.getElementById('music-browser'),panel=document.getElementById('music-panel');
 box.classList.add('show');
 panel.innerHTML='<div class="music-empty">Checking audio sources…</div>';
 let d={};try{d=await audioJson('/api/control/audio/soulbeet/status',{cache:'no-store'})}catch(e){d.error=e.message||String(e)}
 if(audioHubMode!=='soulbeet'||!box.classList.contains('show'))return;
 const url=new URL(location.href);url.protocol='https:';url.port='8445';url.pathname='/';url.search='';url.hash='';
 panel.innerHTML=`<div class="music-browser-head"><div><div class="music-browser-title">Soulbeet</div><div class="music-browser-sub">Discover and source music. Listen through your PCGA music library.</div></div><button class="music-close tv-focus" data-music-close aria-label="Close">×</button></div>${audioHubTabs()}<div class="audio-detail"><section class="settings-card"><h2>Music discovery</h2><p class="settings-note">${d.error?esc(d.error):d.running?'Audio source services are running.':'Audio source services are stopped or starting.'}</p><div class="audio-card-actions"><a class="control-button primary tv-focus" href="${esc(url.href)}" target="_blank" rel="noopener">Open Soulbeet</a><button class="control-button tv-focus" data-soulbeet-action="start">Start services</button><button class="control-button tv-focus" data-soulbeet-action="stop">Stop services</button><button class="control-button tv-focus" data-soulbeet-refresh>Refresh</button></div><p class="settings-help">Sign in with your PCGA appliance account. First use requires connecting the source in Soulbeet Settings. Your existing music player stays available.</p></section><section class="settings-card"><h2>Soulseek account</h2><p class="settings-note">${d.account_configured?'An account is saved. Enter credentials only to replace it.':'Add your source account to enable network searches.'}</p><form id="soulbeet-account-form"><div class="settings-row"><label for="soulbeet-user">Username</label><input class="tv-focus" id="soulbeet-user" name="username" autocomplete="username" maxlength="160" required></div><div class="settings-row"><label for="soulbeet-password">Password</label><input class="tv-focus" id="soulbeet-password" name="password" type="password" autocomplete="current-password" maxlength="1024" required></div><button class="control-button tv-focus" type="submit">Save source account</button></form><p class="settings-help">Account changes require the HTTPS portal.</p></section></div>`;
 panel.querySelector('.tv-focus')?.focus({preventScroll:true});
}
let soulbeetActionBusy=false;
async function soulbeetAction(action,payload={}){
 if(soulbeetActionBusy)return;
 if(action==='configure'&&location.protocol!=='https:'){showStatus('Use the secure portal','Source account changes require HTTPS.','warn',6000);return}
 soulbeetActionBusy=true;
 try{const d=await audioJson('/api/control/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'soulbeet-'+action,...payload})});showStatus('Audio sources',d.detail||'Source action completed.','good',6000);if(audioHubMode==='soulbeet')await openSoulbeetSource()}
 catch(e){showStatus('Source action failed',e.message||String(e),'warn',8000)}
 finally{soulbeetActionBusy=false}
}
document.addEventListener('click',e=>{const b=e.target.closest('[data-soulbeet-action]');if(b){e.preventDefault();soulbeetAction(b.dataset.soulbeetAction)}if(e.target.closest('[data-soulbeet-refresh]')){e.preventDefault();openSoulbeetSource()}});
document.addEventListener('submit',e=>{if(e.target.id!=='soulbeet-account-form')return;e.preventDefault();const password=document.getElementById('soulbeet-password'),username=document.getElementById('soulbeet-user');const payload={username:username.value,password:password.value};password.value='';soulbeetAction('configure',payload)});
