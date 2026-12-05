(function(){
  const note=document.getElementById('cc-nas-connection-detail');if(!note)return;
  let busy=false;
  const bytes=value=>(Number(value||0)/1024**4).toFixed(2)+' TiB';
  async function refresh(){
    if(busy||document.hidden)return;busy=true;
    const button=document.getElementById('cc-nas-refresh-connection');button.disabled=true;
    try{
      const response=await fetch('/api/control/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'nas-status'}),cache:'no-store'});
      const nas=await response.json();if(!response.ok||nas.ok===false)throw Error(nas.detail||nas.error||'NAS status unavailable');
      const connected=nas.enabled&&nas.mounted;
      document.getElementById('cc-nas-state').textContent=connected?'Mounted · '+nas.mode:nas.enabled?'Not connected':'Disabled';
      document.getElementById('cc-nas-free').textContent=connected&&Number.isFinite(nas.disk?.free)?bytes(nas.disk.free)+' free':'Not mounted';
      note.setAttribute('role',nas.enabled&&!nas.mounted?'alert':'status');
      note.textContent=connected?'Connected to '+nas.remote+' at '+nas.mount_point+'. '+bytes(nas.disk.total)+' total; '+bytes(nas.disk.free)+' free.':nas.enabled?'Not connected to '+nas.remote+'. '+(nas.state?.last_error||'Use Save & connect to attempt mounting the share.'):'NAS storage is disabled. Select the correct NAS host and shared folder, then Save & connect.';
    }catch(e){note.setAttribute('role','alert');note.textContent='Could not refresh NAS connection: '+e.message;}
    finally{busy=false;button.disabled=false;}
  }
  document.getElementById('cc-nas-refresh-connection').onclick=refresh;
  refresh();setInterval(refresh,5000);
})();
