const {chromium}=require('playwright-core');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const output=path.resolve(__dirname,'../validation'),html=fs.readFileSync(path.join(output,'portal.html'),'utf8');
const nas={enabled:true,protocol:'smb',host:'fixture',share:'Backup',mode:'offload',min_age_days:14,min_access_age_days:60,base_dir:'PCGA',libraries:['movies'],schedule_enabled:true};
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 const context=await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage(),errors=[];
 let saves=[];let jobs=[{id:'test-copy',kind:'nas-sync',state:'running',phase:'copying',current_file:'movies/A <script>bad</script> movie.mkv',percent:38,bytes_done:12345678,updated_at:Date.now()/1000}],failed=false;
 await context.route('http://pcga.test/**',async route=>{
  const req=route.request(),url=new URL(req.url());let data={ok:true,items:[],jobs:[],tools:[]};
  if(url.pathname==='/')return route.fulfill({contentType:'text/html',body:html});
  if(url.pathname==='/api/status')data={version:'0.22.7',tools:[],process:{active_ingests:[{live:true,phase:'ripping',title:'Optical movie',percent:12}]},queues:{}};
  else if(url.pathname==='/api/control/state')data={config:{nas,ingest:{},review:{},games:{},media:{},photos:{},automation:{},libraries:{}},nas:{...nas,mounted:true},services:{docker:{},systemd:{}}};
  else if(url.pathname==='/api/control/action'){
   const action=req.postDataJSON().action;
   if(action==='storage-activity'){if(failed)return route.fulfill({status:503,json:{ok:false}});data={ok:true,jobs};}
   else if(action==='compression-state')data={ok:true,settings:{workers:2},revision:0,jobs:[],worker:{stale:false,pool:{active:0,slots:[]}},nas:{available:true}};
   else if(action==='compression-retention-state')data={ok:true,settings:{enabled:false,include_completed:false},revision:0,items:[],worker:{},nas:{available:true,host:'fixture',share:'Backup'}};
   else if(action==='nas-configure'){const payload=req.postDataJSON();saves.push(payload);Object.assign(nas,payload.nas);delete nas.password;data={ok:true,config:{nas},detail:'Saved offload policy'};}
   else if(action==='nas-status')data={ok:true,...nas,mounted:true,state:{},disk:{total:1e12,free:8e11}};
   else if(action==='archive-state')data={ok:true,jobs:[],worker:{stale:false}};
   else if(action==='nas-discover-status')data={ok:true,state:'complete',devices:[]};
  }
  await route.fulfill({json:data});
 });
 page.on('pageerror',e=>errors.push(e.message));
 try{
  await page.goto('http://pcga.test/');await page.waitForFunction(()=>document.querySelector('#rip-modal').textContent.includes('NAS backup'));
  assert.equal(await page.locator('#rip-modal .rip-task').count(),2);
  assert.equal(await page.locator('#rip-modal script').count(),0);
  assert.equal(await page.locator('#rip-modal [aria-valuenow="38"]').count(),1);
  await page.waitForTimeout(4500);assert.match(await page.locator('#rip-modal').innerText(),/NAS backup/i);
  await page.evaluate(()=>openSettings('libraries'));await page.waitForFunction(()=>document.querySelector('#cc-nas-host').value==='fixture');
  await page.locator('#cc-nas-access-age').evaluate(el=>{for(let p=el.parentElement;p;p=p.parentElement)if(p.tagName==='DETAILS')p.open=true});
  await page.locator('#cc-nas-age').fill('16');await page.locator('#cc-nas-access-age').fill('90');await page.waitForTimeout(4200);
  assert.equal(await page.locator('#cc-nas-age').inputValue(),'16');assert.equal(await page.locator('#cc-nas-access-age').inputValue(),'90');
  await page.locator('#cc-nas-cancel').click();await page.waitForFunction(()=>document.querySelector('#cc-nas-access-age').value==='60');
  assert.equal(await page.locator('#cc-nas-age').inputValue(),'14');await page.locator('#cc-nas-save').click();await page.waitForFunction(()=>!document.querySelector('#cc-nas-save').disabled);
  assert.equal(saves.length,1);assert.equal(saves[0].nas.min_age_days,14);assert.equal(saves[0].nas.min_access_age_days,60);
  await page.locator('#cc-nas-host').fill('unsaved-draft');await page.locator('#cc-nas-host').focus();
  jobs[0]={...jobs[0],phase:'verifying',percent:null};await page.evaluate(()=>pcgaStorageActivityRefresh());
  assert.match(await page.locator('#rip-modal').innerText(),/Verifying checksum/);
  assert.equal(await page.locator('#rip-modal .rip-task').last().locator('[role="progressbar"]').getAttribute('aria-valuenow'),null);
  assert.equal(await page.locator('#cc-nas-host').inputValue(),'unsaved-draft');
  assert.equal(await page.locator('#cc-nas-host').evaluate(e=>e===document.activeElement),true);
  await page.evaluate(()=>closeSettings());
  jobs.push({id:'parallel',kind:'nas-offload',state:'waiting',phase:'waiting',percent:null});await page.evaluate(()=>pcgaStorageActivityRefresh());
  assert.equal(await page.locator('#rip-modal .rip-task').count(),3);
  for(const width of [1440,1024,390,320]){
   await page.setViewportSize({width,height:900});await page.waitForTimeout(120);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   const bounds=await page.locator('#rip-modal').boundingBox();assert(bounds.x>=0&&bounds.x+bounds.width<=width+1);
   await page.screenshot({path:path.join(output,'storage-'+width+'.png')});
  }
  await page.setViewportSize({width:1440,height:1000});
  const themes=['arcade-crt','blade-deck','classic','couch-grid','cover-shelf','crossline','desk-compact','high-contrast','wii-aero','wii-menu','xmb-wave'];
  for(const theme of themes){
   const colors=await page.evaluate(theme=>{portalSettings.uiTheme=theme;applyPortalSettings();const probe=document.createElement('span');probe.style.background='var(--accent)';document.body.append(probe);const expected=getComputedStyle(probe).backgroundColor;probe.remove();return {actual:getComputedStyle(document.querySelector('#rip-modal .rip-progress>div')).backgroundColor,expected}},theme);
   assert.equal(colors.actual,colors.expected,theme+' progress inherits global accent');
  }
  await page.screenshot({path:path.join(output,'storage-themed.png')});
  jobs=jobs.map(j=>({...j,state:'complete',phase:'complete',percent:100,detail:'Mirror verified complete',finished_at:Date.now()/1000}));await page.evaluate(()=>pcgaStorageActivityRefresh());
  await page.waitForFunction(()=>document.querySelectorAll('#rip-modal .rip-task').length===1);
  assert.equal(await page.locator('#rip-modal .rip-task').count(),1);
  assert.match(await page.locator('#status-title').innerText(),/complete/);
  jobs=[{id:'failed-job',kind:'nas-offload',state:'error',detail:'NAS disconnected; local file retained',finished_at:Date.now()/1000}];await page.evaluate(()=>pcgaStorageActivityRefresh());
  await page.waitForFunction(()=>document.querySelector('#status-body').textContent.includes('local file retained'));
  assert.match(await page.locator('#status-body').innerText(),/local file retained/);
  failed=true;await page.evaluate(()=>pcgaStorageActivityRefresh());assert.match(await page.locator('#cc-nas-job-status').innerText(),/unavailable/);
  assert.deepEqual(errors,[]);
  const result={passed:true,checks:['persistent shared progress overlay','optical and multiple storage jobs coexist','escaped filenames','accurate determinate and unknown progress','14/60-day fields: drafts, cancel and typed save','draft and focus preservation','four responsive layouts','eleven global themes','completion and error notifications','network error state'],actualNasOrMediaModified:false};fs.writeFileSync(path.join(output,'browser-storage.json'),JSON.stringify(result,null,2));console.log(result);
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
