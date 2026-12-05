(function(){
  const box=document.getElementById('rip-modal');if(!box)return;
  const baseRender=renderRips,baseKind=ripKind,sources=new Map();
  sources.set('optical',typeof latestStatus!=='undefined'?latestStatus?.process?.active_ingests||[]:[]);
  sources.set('compression',[]);sources.set('storage',[]);
  const list=box.querySelector('[data-pipeline-tasks]'),toggle=document.getElementById('pipeline-summary-toggle');
  let waitingCount=0,queueNote='',minimized=false,timer=null,pointerInside=false,activeCount=0,previousKeys=new Set();
  ripKind=function(task){return task.activity_label||baseKind(task)};
  function cancelTimer(){if(timer!==null){clearTimeout(timer);timer=null}}
  function measure(){requestAnimationFrame(()=>document.documentElement.style.setProperty('--rip-overlay-height',box.classList.contains('show')?Math.ceil(box.getBoundingClientRect().height)+18+'px':'0px'))}
  function setMinimized(value){
    minimized=!!value;box.dataset.minimized=String(minimized);list.hidden=minimized;
    toggle.setAttribute('aria-expanded',String(!minimized&&activeCount>0));measure();
    toggle.setAttribute('aria-label',document.getElementById('pipeline-count').textContent+(activeCount?'; '+(minimized?'show':'minimize')+' notification details':''));
  }
  function schedule(){
    if(minimized||!activeCount||pointerInside||box.contains(document.activeElement)){cancelTimer();return}
    if(timer===null)timer=setTimeout(()=>{timer=null;setMinimized(true)},5000);
  }
  function draw(){
    const tasks=[...sources.entries()].flatMap(([source,rows])=>rows.filter(task=>task?.live).map(task=>({...task,_source:source})));
    activeCount=tasks.length;
    const keys=new Set(tasks.map(task=>task._source+':'+(task.job_id||task.drive||task.title)));
    const fresh=[...keys].some(key=>!previousKeys.has(key));previousKeys=keys;
    const parts=[];if(activeCount)parts.push(activeCount+' active');if(waitingCount)parts.push(waitingCount+' action'+(waitingCount===1?'':'s')+' queued');if(queueNote)parts.push(queueNote);
    const text=parts.join(' · '),count=document.getElementById('pipeline-count');if(count.textContent!==text)count.textContent=text;
    box.style.setProperty('--pipeline-columns',Math.max(1,activeCount));
    box.dataset.summaryOnly=String(!activeCount&&waitingCount>0);
    toggle.disabled=!activeCount;
    toggle.setAttribute('aria-label',text+(activeCount?'; '+(minimized?'show':'minimize')+' notification details':''));
    baseRender(tasks);
    if(!activeCount){cancelTimer();setMinimized(true);if(waitingCount){box.className='rip-modal show';document.body.dataset.ripActive='true';measure()}}
    else{if(fresh){cancelTimer();setMinimized(false)}else setMinimized(minimized);schedule()}
  }
  toggle.addEventListener('click',()=>{cancelTimer();setMinimized(!minimized);schedule()});
  box.addEventListener('mouseenter',()=>{pointerInside=true;cancelTimer()});
  box.addEventListener('mouseleave',()=>{pointerInside=false;schedule()});
  box.addEventListener('focusin',cancelTimer);box.addEventListener('focusout',()=>setTimeout(schedule,0));
  window.pcgaPipelineActivity={set(source,tasks){if(!sources.has(source))return;sources.set(source,Array.isArray(tasks)?tasks:[]);draw()}};
  renderRips=function(tasks){window.pcgaPipelineActivity.set('optical',tasks)};
  const running=new Set(['checking','probing','preparing','backing_up','encoding','verifying','publishing']);
  const waiting=new Set(['queued','waiting_nas','waiting_resources']);
  const terminal=new Set(['published','encoded','error','interrupted']);
  const prior=new Map();let initialized=false,lastSuccess=0;
  const duration=value=>{const seconds=Math.max(0,Math.round(Number(value)||0));return seconds>=3600?Math.floor(seconds/3600)+'h '+Math.floor(seconds%3600/60)+'m':seconds>=60?Math.floor(seconds/60)+'m '+seconds%60+'s':seconds+'s'};
  const filename=value=>String(value||'Video').split('/').filter(Boolean).pop()||'Video';
  function accept(data){
    const jobs=Array.isArray(data.jobs)?data.jobs:[],pool=data.pool||data.worker?.pool||{};
    const stale=!!data.worker?.stale,active=jobs.filter(job=>running.has(job.state));
    const queued=jobs.filter(job=>waiting.has(job.state));waitingCount=queued.length;
    const tasks=active.sort((a,b)=>(a.worker_slot||99)-(b.worker_slot||99)).map(job=>{
      const phase=data.activityPhases?.[job.phase]||data.activityNames?.[job.state]||'Processing';
      const measured=!stale&&job.percent!==null&&job.percent!==undefined&&Number.isFinite(Number(job.percent));
      const eta=measured&&job.eta_seconds!==null&&job.eta_seconds!==undefined&&Number.isFinite(Number(job.eta_seconds))?' · ETA '+duration(job.eta_seconds):'';
      return {live:true,job_id:job.id,activity_label:String(job.settings?.codec||'Video').toUpperCase()+' · '+({encoding:'Encoding',verifying:'Verifying',publishing:'Publishing',backing_up:'Backup',checking:'Checking',probing:'Inspecting',preparing:'Preparing'}[job.state]||'Processing'),
        title:filename(job.source),operation:stale?'Worker status unavailable · reconnecting':phase+eta,
        drive:job.worker_slot?'Worker '+Number(job.worker_slot):'Compression',
        percent:measured?Number(job.percent):null,
        elapsed:job.elapsed_seconds?duration(job.elapsed_seconds):''};
    });
    queueNote=stale?'status unavailable':pool.paused?'paused':queued.length&&queued.every(job=>job.state==='waiting_nas')?'waiting for NAS':'';
    const notices=[];
    for(const job of jobs){
      if(initialized&&prior.has(job.id)&&prior.get(job.id)!==job.state&&terminal.has(job.state))notices.push(job);
      prior.set(job.id,job.state);
    }
    for(const id of prior.keys())if(!jobs.some(job=>job.id===id))prior.delete(id);
    if(notices.length){
      const problem=notices.some(job=>job.state==='error'||job.state==='interrupted');
      const title=notices.length>1?'Compression: '+notices.length+' updates':problem?'Compression needs attention':notices[0].state==='encoded'?'Compression ready for review':'Compression complete';
      const body=notices.slice(0,3).map(job=>filename(job.source)+': '+(job.detail||data.activityNames?.[job.state]||job.state)).join('\n');
      showStatus(title,body,problem?'warn':'good',problem?15000:8000);
    }
    initialized=true;lastSuccess=Date.now();window.pcgaPipelineActivity.set('compression',tasks);
  }
  document.addEventListener('pcga:compression-state',event=>accept(event.detail||{}));
  document.addEventListener('pcga:compression-unavailable',()=>{
    if(!lastSuccess||Date.now()-lastSuccess<15000)return;
    queueNote='status unavailable';
    sources.set('compression',(sources.get('compression')||[]).map(task=>({...task,percent:null,operation:'Progress unavailable · reconnecting'})));draw();
  });
  if(window.pcgaCompressionActivitySnapshot)accept(window.pcgaCompressionActivitySnapshot);
  else draw();
})();
