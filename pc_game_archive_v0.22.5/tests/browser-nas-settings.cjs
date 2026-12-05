const {chromium}=require('playwright-core');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const output=path.resolve(__dirname,'../validation'),old=fs.readFileSync(path.join(output,'portal-current.html'),'utf8'),updated=fs.readFileSync(path.join(output,'portal.html'),'utf8');
const defaults={enabled:false,protocol:'smb',host:'192.168.4.43',share:'nas',username:'',domain:'',base_dir:'PCGA',mode:'mirror',libraries:['movies','tv'],local_reserve_gib:100,min_age_days:30,schedule_enabled:false};
async function fixture(browser,html,version){
 const context=await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage(),errors=[];
 let nas=structuredClone(defaults),saveCalls=0,fail=false,serverVersion=version,stateDelay=0;
 const compression={workers:2,enabled:false,backup_raw:false,codec:'hevc',quality:'balanced',min_savings:10,publish:false,min_gib:0,library:'all',source_codec:'all',min_height:0,name:'',recompress:false};
 await context.route('http://pcga.test/**',async route=>{
  const req=route.request(),url=new URL(req.url());let data={ok:true,available:true,items:[],jobs:[],tools:[]};
  if(url.pathname==='/')return route.fulfill({contentType:'text/html',body:html});
  if(url.pathname==='/api/status')data={version:serverVersion,overall:'idle',tools:[],process:{active_ingests:[]},queues:{}};
  else if(url.pathname==='/api/control/state'){data={config:{schema:1,nas:structuredClone(nas),ingest:{},review:{},games:{},media:{},photos:{},automation:{},libraries:{}},nas:{...nas,mounted:false,state:{},disk:{}},services:{docker:{},systemd:{}}};if(stateDelay)await new Promise(r=>setTimeout(r,stateDelay));}
  else if(url.pathname==='/api/control/action'){
   const payload=req.postDataJSON();
   if(payload.action==='compression-state')data={ok:true,settings:compression,revision:0,jobs:[],worker:{stale:false,pool:{active:0,effective:2,slots:[]}},nas:{available:false,detail:'Fixture NAS'}};
   else if(payload.action==='compression-retention-state')data={ok:true,version:'0.22.5',settings:{enabled:false,include_completed:false},revision:0,items:[],worker:{},nas:{available:false,detail:'Fixture NAS'}};
   else if(payload.action==='archive-state')data={ok:true,jobs:[],worker:{stale:false,version:'0.22.4'}};
   else if(payload.action==='nas-status')data={ok:true,...nas,mounted:false,state:{last_error:'Fixture disconnected'},disk:{},remote:'//fixture/NAS'};
   else if(payload.action==='nas-discover-status')data={ok:true,state:'complete',devices:[],networks:[]};
   else if(payload.action==='nas-configure'){
    saveCalls++;
    if(fail)return route.fulfill({status:500,json:{ok:false,detail:'Fixture connection failure'}});
    if(payload.expected_nas&&JSON.stringify(payload.expected_nas)!==JSON.stringify(nas))return route.fulfill({status:409,json:{ok:false,detail:'NAS settings changed elsewhere. Reload saved settings before connecting.'}});
    nas={...payload.nas};delete nas.password;data={ok:true,config:{nas},detail:'Fixture NAS connected'};
   }
  }
  await route.fulfill({json:data});
 });
 page.on('pageerror',error=>errors.push(error.message));await page.goto('http://pcga.test/');
 await page.evaluate(()=>openSettings('libraries'));await page.waitForFunction(()=>document.querySelector('#cc-nas-host').value==='192.168.4.43');
 return {page,context,errors,get calls(){return saveCalls},set fail(v){fail=v},set version(v){serverVersion=v},set nas(v){nas=v},set stateDelay(v){stateDelay=v}};
}
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 try{
  const before=await fixture(browser,old,'0.22.4');
  await before.page.locator('#cc-nas-enabled').check();await before.page.locator('#cc-nas-host').fill('draft-before-fix');await before.page.waitForTimeout(4900);
  assert.equal(await before.page.locator('#cc-nas-enabled').isChecked(),false);assert.equal(await before.page.locator('#cc-nas-host').inputValue(),'192.168.4.43');await before.context.close();
  const f=await fixture(browser,updated,'0.22.5'),p=f.page;
  await p.locator('#cc-nas-enabled').check();await p.locator('#cc-nas-host').fill('draft-nas');await p.locator('#cc-nas-share').fill('Originals');await p.locator('#cc-nas-username').fill('backup-user');await p.locator('#cc-nas-password').fill('fixture-secret-only');await p.locator('#cc-nas-password').focus();
  await p.waitForTimeout(8800);
  assert.equal(await p.locator('#cc-nas-enabled').isChecked(),true);assert.equal(await p.locator('#cc-nas-host').inputValue(),'draft-nas');assert.equal(await p.locator('#cc-nas-share').inputValue(),'Originals');assert.equal(await p.locator('#cc-nas-password').inputValue(),'fixture-secret-only');assert.equal(await p.locator('#cc-nas-password').evaluate(e=>e===document.activeElement),true);assert.equal(await p.locator('#settings-modal').evaluate(e=>e.classList.contains('show')),true);assert.equal(await p.locator('[data-control-section="libraries"]').evaluate(e=>e.classList.contains('active')),true);
  const storage=await p.evaluate(()=>JSON.stringify({...sessionStorage,...localStorage}));assert.doesNotMatch(storage,/fixture-secret-only/);
  await p.evaluate(()=>closeSettings());await p.evaluate(()=>openSettings('libraries'));assert.equal(await p.locator('#cc-nas-host').inputValue(),'draft-nas');
  await p.reload();await p.evaluate(()=>openSettings('libraries'));await p.waitForFunction(()=>document.querySelector('#cc-nas-draft-state').textContent.includes('Unsaved'));assert.equal(await p.locator('#cc-nas-enabled').isChecked(),true);assert.equal(await p.locator('#cc-nas-host').inputValue(),'draft-nas');assert.equal(await p.locator('#cc-nas-password').inputValue(),'');
  f.fail=true;await p.locator('#cc-nas-save').click();await p.locator('#cc-nas-draft-error').waitFor({state:'visible'});assert.equal(await p.locator('#cc-nas-host').inputValue(),'draft-nas');assert.equal(await p.locator('#settings-modal').evaluate(e=>e.classList.contains('show')),true);
  f.fail=false;await p.evaluate(()=>{nasConfigure();nasConfigure();});await p.waitForFunction(()=>document.querySelector('#cc-nas-draft-state').textContent.includes('preferences are saved'));assert.equal(f.calls,2);
  f.stateDelay=1400;await p.evaluate(()=>{window.delayedControlSnapshot=loadControlCenter();});await p.waitForTimeout(100);await p.locator('#cc-nas-share').fill('new-after-delayed-snapshot');await p.locator('#cc-nas-save').click();await p.waitForFunction(()=>document.querySelector('#cc-nas-draft-state').textContent.includes('preferences are saved'));await p.evaluate(()=>window.delayedControlSnapshot);assert.equal(await p.locator('#cc-nas-share').inputValue(),'new-after-delayed-snapshot');f.stateDelay=0;
  await p.locator('#cc-nas-share').fill('keep-on-conflict');f.nas={...defaults,host:'another-client'};await p.evaluate(()=>loadControlCenter());assert.equal(await p.locator('#cc-nas-share').inputValue(),'keep-on-conflict');assert.equal(await p.locator('#cc-nas-save').isDisabled(),true);assert.equal(await p.locator('#cc-nas-reload-saved').isVisible(),true);
  await p.locator('#cc-nas-reload-saved').click();await p.waitForFunction(()=>document.querySelector('#cc-nas-draft-state').textContent.includes('preferences are saved'));assert.equal(await p.locator('#cc-nas-host').inputValue(),'another-client');
  await p.locator('#cc-nas-enabled').check();await p.locator('#cc-nas-share').fill('keep-during-update');f.version='0.22.6';await p.evaluate(()=>refreshStatus());await p.waitForTimeout(4300);assert.equal(await p.locator('#settings-modal').evaluate(e=>e.classList.contains('show')),true);assert.equal(await p.locator('#cc-nas-share').inputValue(),'keep-during-update');
  await p.setViewportSize({width:390,height:844});assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);await p.screenshot({path:path.join(output,'nas-settings-mobile.png'),fullPage:true});
  assert.deepEqual(f.errors,[]);const result={passed:true,baselineResetReproduced:true,statusPollsWhileEditing:2,checks:['draft enabled switch, host, share, username and password survive real polling','conditional fields stay visible and focused','settings modal and selected section remain open','nonsecret drafts survive close/reopen and reload','password excluded from browser storage','failed saves preserve edits','explicit save, duplicate-submit prevention and saved-setting reload','late control snapshots cannot undo a successful save','external-change conflict detection','new application versions defer automatic reload while editing','mobile layout'],realNasOrMediaModified:false};fs.writeFileSync(path.join(output,'browser-nas-settings.json'),JSON.stringify(result,null,2));console.log(result);await f.context.close();
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1});
