let consoleMetadataScanBusy=false,consoleMetadataScanMessage='';
async function refreshRomMetadata(){
 if(consoleMetadataScanBusy)return;
 consoleMetadataScanBusy=true;
 const buttons=[...document.querySelectorAll('[data-game-rescan]')],labels=buttons.map(button=>button.textContent);
 for(const button of buttons){button.disabled=true;button.textContent='Queuing scan…'}
 const status=document.getElementById('console-metadata-status');if(status)status.textContent='Queuing a RomM library scan…';
 try{
  const response=await fetch('/api/games/rescan',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}),data=await response.json().catch(()=>({}));
  if(!response.ok||data.ok===false)throw Error(data.detail||data.error||response.status);
  consoleMetadataScanMessage='Library scan queued in RomM. Use Reload collected details after the scan finishes; provider results may still have missing fields.';
  showStatus('Console metadata scan queued',consoleMetadataScanMessage,'good',8000);
 }catch(error){consoleMetadataScanMessage='The scan could not be queued: '+(error.message||String(error));showStatus('Metadata scan failed',error.message||String(error),'warn',9000)}
 finally{consoleMetadataScanBusy=false;buttons.forEach((button,index)=>{if(button.isConnected){button.disabled=false;button.textContent=labels[index]}});const current=document.getElementById('console-metadata-status');if(current)current.textContent=consoleMetadataScanMessage}
}
