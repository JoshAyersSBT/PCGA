const {chromium}=require('playwright-core'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const out=path.resolve(__dirname,'../validation');let html=fs.readFileSync(path.join(out,'portal-before.html'),'utf8'),version='0.22.7';
const settings={workers:2,enabled:false,backup_raw:false,codec:'hevc',quality:'balanced',min_savings:10,publish:false,min_gib:0,library:'all',source_codec:'all',min_height:0,name:'',recompress:false};
const nas={enabled:true,protocol:'smb',host:'fixture',share:'Backup',mode:'offload',base_dir:'PCGA',libraries:['movies'],min_age_days:14,min_access_age_days:60};
const makeJob=(id,slot,codec='hevc')=>({id,worker_slot:slot,settings:{codec},source:'movies/'+id+' - Full long file title.mkv',state:'encoding',phase:'encoding',percent:42.5,elapsed_seconds:61,eta_seconds:240});
const queued=Array.from({length:4},(_,i)=>({...makeJob('waiting-'+i,0),state:'waiting_resources',phase:'waiting_resources',percent:null}));
let compressionJobs=[...queued,makeJob('active-one',1),{...makeJob('active-two',2,'av1'),state:'verifying',phase:'verifying_output',percent:null}],stale=false,failed=false,paused=false;
const storage=[{id:'nas-job',kind:'nas-sync',state:'running',phase:'copying',current_file:'movies/NAS movie.mkv',percent:38}];
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 const context=await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage(),errors=[];
 await context.route('http://pcga.test/**',async route=>{
  const req=route.request(),url=new URL(req.url());let data={ok:true,items:[],jobs:[],tools:[]};
  if(url.pathname==='/')return route.fulfill({contentType:'text/html',body:html});
  if(url.pathname==='/api/status')data={version,tools:[],process:{active_ingests:[{live:true,phase:'ripping',title:'Disc movie',percent:12}]},queues:{}};
  else if(url.pathname==='/api/control/state')data={config:{nas,ingest:{},review:{},games:{},media:{},photos:{},automation:{},libraries:{}},nas:{...nas,mounted:true},services:{docker:{},systemd:{}}};
  else if(url.pathname==='/api/control/action'){
   const action=req.postDataJSON().action;
   if(action==='compression-state'){
    if(failed)return route.fulfill({status:503,json:{ok:false,error:'Fixture offline'}});
    data={ok:true,settings,revision:0,jobs:compressionJobs,worker:{stale,pool:{active:compressionJobs.filter(j=>j.state==='encoding').length,effective:2,paused,slots:[]}},nas:{available:true,detail:'Fixture NAS'}};
   }else if(action==='storage-activity')data={ok:true,jobs:storage};
   else if(action==='nas-status')data={ok:true,...nas,mounted:true,state:{},disk:{total:1e12,free:8e11}};
   else if(action==='compression-retention-state')data={ok:true,settings:{enabled:false,include_completed:false},revision:0,items:[],worker:{},nas:{available:true}};
   else if(action==='archive-state')data={ok:true,jobs:[],worker:{stale:false}};
   else if(action==='nas-discover-status')data={ok:true,state:'complete',devices:[]};
  }
  await route.fulfill({json:data});
 });
 page.on('pageerror',error=>errors.push(error.message));
 try{
  await page.goto('http://pcga.test/');await page.locator('#compression-activity').waitFor({state:'visible'});await page.waitForFunction(()=>document.querySelectorAll('#rip-modal .rip-task').length===2);
  const before=await page.locator('#rip-modal').boundingBox();
  html=fs.readFileSync(path.join(out,'portal.html'),'utf8');version='0.22.8';await page.reload();
  await page.waitForFunction(()=>document.querySelectorAll('#rip-modal .rip-task').length===4);
  assert.equal(await page.locator('#compression-activity').count(),0);
  const text=await page.locator('#rip-modal').innerText();assert.match(text,/HEVC compression/i);assert.match(text,/AV1 compression/i);assert.match(text,/Worker 1/);assert.match(text,/Worker 2/);assert.doesNotMatch(text,/waiting-0/);
  assert.equal(await page.locator('#rip-modal [aria-valuenow="42.5"]').count(),1);
  const av1=page.locator('#rip-modal .rip-task').filter({hasText:'active-two'});assert.equal(await av1.locator('[role=progressbar]').getAttribute('aria-valuenow'),null);assert.doesNotMatch(await av1.innerText(),/ETA/);
  const button=page.locator('#pipeline-compression-queue');assert.match(await button.innerText(),/4/);
  await button.focus();await page.evaluate(()=>window.queueButtonReference=document.getElementById('pipeline-compression-queue'));await page.waitForTimeout(4200);
  assert.equal(await button.evaluate(e=>e===window.queueButtonReference&&e===document.activeElement),true);
  await button.click();await page.locator('#settings-modal.show').waitFor();
  assert.match(await page.locator('#compression-jobs').innerText(),/waiting-0/);
  const enabled=page.locator('[data-compression=enabled]');await enabled.check();await enabled.focus();await page.waitForTimeout(3100);
  assert.equal(await enabled.isChecked(),true);assert.equal(await enabled.evaluate(e=>e===document.activeElement),true);
  await page.locator('#compression-cancel').click();await page.evaluate(()=>closeSettings());
  stale=true;await page.waitForFunction(()=>document.querySelector('#rip-modal').textContent.includes('Worker status unavailable'));
  assert.equal(await page.locator('#rip-modal [aria-valuenow="42.5"]').count(),0);stale=false;
  compressionJobs=[...queued,...Array.from({length:4},(_,i)=>makeJob('parallel-'+i,i+1))];
  await page.waitForFunction(()=>document.querySelectorAll('#rip-modal .rip-task').length===6);
  const sizes=[];
  for(const width of [1440,1024,390,320]){
   await page.setViewportSize({width,height:900});await page.waitForTimeout(100);
   const bounds=await page.locator('#rip-modal').boundingBox();assert(bounds.width<=345);assert(bounds.height<=252);assert(bounds.x>=0&&bounds.x+bounds.width<=width+1);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   await page.screenshot({path:path.join(out,'pipeline-'+width+'.png')});sizes.push({width,panel:bounds});
  }
  const scroll=page.locator('[data-pipeline-tasks]');await scroll.focus();await scroll.evaluate(e=>e.scrollTop=30);await page.waitForTimeout(3100);
  assert.equal(await scroll.evaluate(e=>e===document.activeElement&&e.scrollTop>=25&&e.scrollHeight>e.clientHeight),true);
  await page.setViewportSize({width:1440,height:1000});
  const themes=['arcade-crt','blade-deck','classic','couch-grid','cover-shelf','crossline','desk-compact','high-contrast','wii-aero','wii-menu','xmb-wave'];
  for(const theme of themes){
   const color=await page.evaluate(theme=>{portalSettings.uiTheme=theme;applyPortalSettings();const probe=document.createElement('span');probe.style.background='var(--accent)';document.body.append(probe);const expected=getComputedStyle(probe).backgroundColor;probe.remove();return {expected,actual:getComputedStyle(document.querySelector('#rip-modal .rip-progress>div')).backgroundColor}},theme);assert.equal(color.actual,color.expected,theme);
  }
  compressionJobs=[...queued,{...makeJob('parallel-0',1),state:'error',detail:'Source retained; encode failed'},...compressionJobs.filter(j=>j.id.startsWith('parallel-')&&j.id!=='parallel-0')];
  await page.waitForFunction(()=>document.querySelector('#status-title').textContent==='Compression needs attention');
  assert.match(await page.locator('#status-body').innerText(),/Source retained/);
  compressionJobs=[...queued,...compressionJobs.filter(j=>j.id.startsWith('parallel-')).map(j=>({...j,state:'published',detail:'Verified copy published'}))];paused=true;
  await page.waitForFunction(()=>document.querySelector('#rip-modal').textContent.includes('Queue paused'));assert.equal(await page.locator('#rip-modal .rip-task').count(),3);
  failed=true;await page.evaluate(()=>{const now=Date.now;Date.now=()=>now()+20000});
  await page.waitForFunction(()=>document.querySelector('#rip-modal').textContent.includes('Progress unavailable'));
  failed=false;compressionJobs=[];
  await page.waitForFunction(()=>document.querySelectorAll('#rip-modal .rip-task').length===2);assert.equal(await button.isVisible(),false);
  assert.match(await page.locator('#rip-modal').innerText(),/Disc movie/);assert.match(await page.locator('#rip-modal').innerText(),/NAS movie/);
  assert.deepEqual(errors,[]);
  const result={passed:true,beforePanel:before,compactPanels:sizes,themes:themes.length,checks:['compression uses shared disc/NAS notification','active workers shown ahead of queued files','no duplicate home card','queue access and focus survive polling','compression drafts preserved','unknown and stale percentages stay indeterminate','six concurrent jobs in compact scroll region','four screen sizes','eleven global themes','completion, failure, paused queue and offline states','other pipelines remain visible'],actualNasOrMediaModified:false};fs.writeFileSync(path.join(out,'browser-pipeline.json'),JSON.stringify(result,null,2));console.log(result);
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
