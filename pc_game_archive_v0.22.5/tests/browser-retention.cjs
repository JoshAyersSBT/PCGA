const {chromium}=require('playwright-core');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const output=path.resolve(__dirname,'../validation'),html=fs.readFileSync(path.join(output,'retention-fixture.html'),'utf8');
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 let settings={enabled:false,include_completed:false},revision=0,mounted=false,saves=0,fail=false;
 const context=await browser.newContext();await context.route('http://pcga.test/**',async route=>{
  const req=route.request();if(req.method()==='GET')return route.fulfill({contentType:'text/html',body:html});
  const data=req.postDataJSON();let result;
  if(data.action==='nas-status')result={ok:true,enabled:true,mounted,mode:'mirror',remote:'//fixture-nas/Originals',mount_point:'/mnt/pcga-nas',disk:mounted?{total:6e12,free:5e12}:{},state:{last_error:'Fixture share not mounted'}};
  else if(data.action==='compression-retention-save'){
   saves++;if(fail)return route.fulfill({status:409,json:{ok:false,error:'Retention settings changed elsewhere. Reload saved settings.'}});
   assert.equal(data.confirm,true);assert.equal(data.revision,revision);settings=data.settings;revision++;
  }
  if(!result)result={ok:true,version:'0.22.5',settings,revision,nas:{available:mounted,detail:'Fixture NAS not mounted',host:'fixture-nas',share:'Originals'},reclaimed_bytes:0,worker:{detail:'Fixture worker; no real media changed'},items:[]};
  await route.fulfill({json:result});
 });
 const page=await context.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 try{
  await page.goto('http://pcga.test/');await page.waitForFunction(()=>document.querySelector('#retention-save-state').textContent==='Saved');
  assert.match(await page.locator('#cc-nas-state').innerText(),/Not connected/);assert.match(await page.locator('#cc-nas-connection-detail').innerText(),/Fixture share not mounted/);
  await page.locator('#retention-enabled').check();await page.locator('#retention-completed').check();await page.locator('#nas-draft-host').fill('unsaved-host');await page.locator('#nas-draft-host').focus();
  mounted=true;await page.waitForFunction(()=>document.querySelector('#cc-nas-state').textContent.includes('Mounted'));
  assert.match(await page.locator('#cc-nas-connection-detail').innerText(),/5.46 TiB total/);assert.equal(await page.locator('#nas-draft-host').inputValue(),'unsaved-host');assert.equal(await page.locator('#nas-draft-host').evaluate(e=>e===document.activeElement),true);assert.equal(await page.locator('#retention-enabled').isChecked(),true);
  await page.reload();await page.waitForFunction(()=>document.querySelector('#retention-save-state').textContent==='Unsaved changes');assert.equal(await page.locator('#retention-enabled').isChecked(),true);
  fail=true;await page.locator('#retention-save').click();await page.locator('#retention-error').waitFor({state:'visible'});assert.equal(await page.locator('#retention-enabled').isChecked(),true);assert.equal(await page.locator('#retention-reload').isVisible(),true);
  fail=false;await page.evaluate(()=>{const f=document.querySelector('#retention-form');f.dispatchEvent(new Event('submit',{cancelable:true}));f.dispatchEvent(new Event('submit',{cancelable:true}));});await page.waitForFunction(()=>document.querySelector('#retention-save-state').textContent==='Saved');assert.equal(saves,2,'one failed request and one successful request; duplicate submit is suppressed');assert.equal(settings.enabled,true);assert.equal(settings.include_completed,true);
  await page.locator('#retention-enabled').uncheck();await page.locator('#retention-cancel').click();await page.waitForFunction(()=>document.querySelector('#retention-save-state').textContent==='Saved');assert.equal(await page.locator('#retention-enabled').isChecked(),true);
  let layouts=0;for(const width of [1440,1024,390,320]){await page.setViewportSize({width,height:1000});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);await page.screenshot({path:path.join(output,'retention-'+width+'.png'),fullPage:true});layouts++;}
  assert.deepEqual(errors,[]);const result={passed:true,layoutChecks:layouts,checks:['NAS disconnected-to-mounted status updates automatically','mount errors remain visible','connection polling preserves drafts and keyboard focus','retention drafts survive reload','save conflicts preserve changes','explicit apply and duplicate-submit protection','cancel reloads saved policy','global settings styles and responsive layout'],actualNasOrMediaModified:false};fs.writeFileSync(path.join(output,'browser-retention.json'),JSON.stringify(result,null,2));console.log(result);
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1});
