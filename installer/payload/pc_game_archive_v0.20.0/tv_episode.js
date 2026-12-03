// Episode continuation is resolved independently of whichever library view is open.
let tvEpisodeGeneration=0,tvNextTimer=null,tvNextLookup=Promise.resolve(null),tvAdvanceBusy=false,tvFinishGeneration=0,tvPlayGeneration=0;
function cancelTvCountdown(){if(tvNextTimer!==null)clearInterval(tvNextTimer);tvNextTimer=null}
function tvAutoplayEnabled(){return videoPrefs.autoplayNext===true}
function tvPlaybackSettings(){
  const anchor=document.getElementById('cc-jellyfin-enabled')?.closest('.settings-row');
  if(!anchor||document.getElementById('setting-tv-autoplay'))return;
  const row=document.createElement('div');row.className='settings-row';
  row.innerHTML='<div><label class="settings-label" for="setting-tv-autoplay">Autoplay next episode</label><div class="settings-help">After an episode ends, continue in 8 seconds. Cancel at any time. Saved on this device.</div></div><div class="settings-control"><input class="tv-focus" id="setting-tv-autoplay" type="checkbox"></div>';
  anchor.after(row);const input=row.querySelector('input');input.checked=tvAutoplayEnabled();
  input.addEventListener('change',()=>{videoPrefs.autoplayNext=input.checked;saveVideoPrefs();if(!input.checked)cancelTvCountdown()});
}
tvPlaybackSettings();
async function tvLoadNext(item){
  const generation=++tvEpisodeGeneration;videoPendingNext=null;
  if(item?.type!=='Episode')return null;
  try{
    const response=await fetch('/api/jellyfin/next-episode?'+new URLSearchParams({item_id:item.id}),{cache:'no-store'});
    const data=await response.json();if(!response.ok)throw Error(data.detail||'Episode guide unavailable');
    if(generation!==tvEpisodeGeneration)return null;
    videoPendingNext=data.next_episode||null;return videoPendingNext;
  }catch(error){if(generation===tvEpisodeGeneration)videoPendingNext=null;return null}
}
function tvEpisodeStarted(item){
  cancelTvCountdown();++tvFinishGeneration;
  tvNextLookup=tvLoadNext(item);
}
async function tvAdvanceEpisode(){
  if(tvAdvanceBusy||!videoPendingNext)return;
  tvAdvanceBusy=true;const next=videoPendingNext;cancelTvCountdown();
  try{await playVideoItem(next,0,{episodeTransition:true})}finally{tvAdvanceBusy=false}
}
async function finishVideoIntentionally(){
  const generation=++tvFinishGeneration;
  // Keep the same video element and fullscreen panel throughout the countdown.
  const finishedPlayer=videoPortalPlayer;
  cancelVideoIdle();await reportVideoPortal('stopped');
  if(videoPortalPlayer===finishedPlayer)finishedPlayer.completed=true;
  const next=await tvNextLookup;
  if(generation!==tvFinishGeneration||!videoPortalPlayer.active||!videoPlayer.ended)return;
  const el=document.getElementById('video-finished');if(!el)return;
  const auto=!!next&&tvAutoplayEnabled();
  el.innerHTML=`<div class="video-finished-panel"><h2>${next?'Up next':'Playback complete'}</h2><p>${next?esc([next.subtitle,next.name].filter(Boolean).join(' · ')):'No next episode is available right now. Return to the library to choose what to watch.'}</p>${next?.overview?`<p class="tv-next-summary">${esc(next.overview)}</p>`:''}<p data-tv-countdown role="status">${auto?'Playing in 8 seconds':'Choose when to continue.'}</p><div class="video-finished-actions">${next?'<button class="tv-focus" data-video-next type="button">Play next episode</button>':''}${auto?'<button class="tv-focus" data-tv-cancel type="button">Cancel autoplay</button>':''}<button class="tv-focus" data-video-done type="button">Return to library</button></div></div>`;
  el.hidden=false;el.querySelector(auto?'[data-tv-cancel]':'.tv-focus')?.focus({preventScroll:true});
  if(!auto)return;
  let remaining=8;
  tvNextTimer=setInterval(()=>{
    if(!tvAutoplayEnabled()||generation!==tvFinishGeneration||el.hidden){cancelTvCountdown();return}
    remaining--;const label=el.querySelector('[data-tv-countdown]');if(label)label.textContent=`Playing in ${remaining} seconds`;
    if(remaining<=0){cancelTvCountdown();tvAdvanceEpisode()}
  },1000);
}
document.addEventListener('click',event=>{
  if(!event.target.closest('[data-tv-cancel]'))return;
  cancelTvCountdown();const label=document.querySelector('[data-tv-countdown]');if(label)label.textContent='Autoplay canceled. Play the next episode whenever you are ready.';
  event.target.closest('button').hidden=true;document.querySelector('[data-video-next]')?.focus({preventScroll:true});
});
document.addEventListener('keydown',event=>{
  if((event.key==='Escape'||event.key==='BrowserBack')&&tvNextTimer!==null){cancelTvCountdown();++tvFinishGeneration}
},true);
for(const event of ['play','seeking'])videoPlayer.addEventListener(event,()=>{
  const finished=document.getElementById('video-finished');
  if(finished&&!finished.hidden){++tvFinishGeneration;hideVideoFinished()}
});
