const {chromium}=require('playwright-core');
const http=require('node:http'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),component=n=>fs.readFileSync(path.join(root,'components',n),'utf8');
const original=fs.readFileSync(path.join(root,'validation/portal.html'),'utf8');
const styles=[...original.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/gi)].map(x=>x[1]).join('\n');
const declarations=['const PORTAL_SCHEMES=','const PORTAL_THEMES=','const PORTAL_FONTS=','const PORTAL_DEFAULTS=','function validHex(','function hexRgb(','function mixHex(','function setVar(','function resolvedAppearanceMode(','function activeDeviceLayout(','function applyDeviceLayout(','function applyPortalSettings('].map(prefix=>{const found=original.split('\n').find(line=>line.startsWith(prefix));if(!found)throw Error('Theme engine missing: '+prefix);return found;}).join('\n');
const themeBoot=declarations+`;let portalSettings={...PORTAL_DEFAULTS};const preferredDark={matches:true};const parallaxCurrent={x:0,y:0};function parallaxEnabled(){return false}function resetParallax(){}function writeParallax(){}function updateClock(){}function applyBackgroundVideo(){}function applyPhotoBackground(){}function syncSettingsControls(){}function closeHomeMediaSurface(){}function renderHomeMediaSurface(){}function detectDeviceLayout(){return 'desktop'}window.qaTheme=(options)=>{portalSettings={...PORTAL_DEFAULTS,layoutMode:'desktop',...options};applyPortalSettings()};window.qaThemeNames=Object.keys(PORTAL_THEMES);qaTheme({});`;
const reference='<section class="settings-card" id="theme-reference"><span class="settings-control"><select id="reference-select"><option>Global select</option></select><input id="reference-number" type="number" value="10"><input id="reference-text" type="text" value="Global text"><input id="reference-checkbox" type="checkbox"></span><button id="reference-button" class="control-button primary">Global primary</button></section>';
const html='<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'+styles+'\nbody{overflow:auto!important;position:static!important}.qa-shell{max-width:1100px;margin:24px auto;padding:16px}.qa-shell .settings-card{display:block}</style></head><body><main class="qa-shell">'+component('compression-panel.html')+'<section id="compression-activity" class="settings-card" hidden></section>'+reference+'</main><script>function openSettings(){}</script><script>'+themeBoot+'</script><script>'+component('settings-behavior.js')+'</script><script>'+component('compression-panel.js')+'</script></body></html>';
let settings={workers:2,enabled:false,backup_raw:false,codec:'hevc',quality:'balanced',min_savings:10,publish:false,min_gib:0,library:'all',source_codec:'all',min_height:0,name:'',recompress:false};
let revision=0,plan=null,queueCalls=0,saveCalls=0,previewDelay=0,previewCount=0;
const errors=[],requests=[];
const jobs=[{id:'prep',source:'movies/Preparing feature.mkv',settings:{codec:'av1'},worker_slot:2,state:'preparing',phase:'reading_original',percent:25,bytes_done:1073741824,bytes_total:4294967296,speed_bytes_per_sec:104857600,eta_seconds:30,origin:'bulk'},{id:'abc',source:'movies/Example feature.mkv',settings:{codec:'hevc'},worker_slot:1,phase:'encoding',speed_x:1.2,eta_seconds:92,state:'encoding',percent:42.5,origin:'ingest',detail:'Encoding video; original remains intact.'},{id:'def',source:'tv/Waiting episode.mkv',settings:{codec:'av1'},state:'waiting_nas',percent:0,origin:'bulk',detail:'NAS is not mounted.'}];
const server=http.createServer((req,res)=>{
 if(req.url==='/api/control/action'){
  let data='';req.on('data',c=>data+=c);req.on('end',()=>{
   const payload=JSON.parse(data);requests.push(payload.action);res.setHeader('Content-Type','application/json');
   if(payload.action==='compression-state')return res.end(JSON.stringify({ok:true,settings,revision,jobs,worker:{stale:false,pool:{configured:2,effective:2,active:2,max_workers:4,slots:[{slot:1,cpu_ids:[0,2],threads:2,job_id:'abc'},{slot:2,cpu_ids:[1,3],threads:2,job_id:'prep'}]}},nas:{available:false,detail:'NAS is not mounted.'},plan:plan?{...plan,rows:plan.rows.slice(Number(payload.offset)||0,(Number(payload.offset)||0)+50)}:null}));
   if(payload.action==='compression-save'){saveCalls++;if(payload.revision!==revision){res.statusCode=400;return res.end(JSON.stringify({ok:false,error:'Settings changed elsewhere. Reload saved settings before saving.'}));}settings=payload.settings;revision++;return res.end(JSON.stringify({ok:true,settings,revision}));}
   if(payload.action==='compression-preview'){const id='plan'+(++previewCount);plan={id,state:'ready',settings:payload.settings,count:60,skipped:2,source_bytes:600*1024**3,estimated_saved:200*1024**3,rows:Array.from({length:60},(_,i)=>({source:`movies/Film ${i+1}.mkv`,bytes:10*1024**3,codec:'h264',height:1080,estimated_saved:3*1024**3}))};const body=JSON.stringify({ok:true,plan_id:id});if(previewDelay)setTimeout(()=>res.end(body),previewDelay);else res.end(body);return;}
   if(payload.action==='compression-queue'){queueCalls++;assert.equal(payload.confirm,true);return res.end('{"ok":true,"queued":60}');}
   if(payload.action==='compression-cancel'||payload.action==='compression-retry')return res.end('{"ok":true}');
   res.statusCode=400;res.end('{"ok":false}');
  });return;
 }
 res.setHeader('Content-Type','text/html; charset=utf-8');res.end(html);
});
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.PLAYJS_BROWSER||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}});page.on('pageerror',e=>errors.push(e.message));
  const url=`http://127.0.0.1:${server.address().port}`;await page.goto(url);
  await page.waitForFunction(()=>document.querySelector('#compression-save-state').textContent==='Saved');
  assert.equal(await page.locator('#compression-queue').isVisible(),true);assert.equal(await page.locator('#compression-queue').isDisabled(),true);
  const themeResults=await page.evaluate(()=>{
    const rows=[];
    const pairs=[['[data-compression=codec]','#reference-select'],['[data-compression=min_gib]','#reference-number'],['[data-compression=name]','#reference-text']];
    for(const theme of qaThemeNames)for(const appearanceMode of ['light','dark'])for(const surfaceStyle of ['theme','solid','frosted','crystal']){
      qaTheme({uiTheme:theme,appearanceMode,surfaceStyle,scheme:appearanceMode==='light'?'forest':'midnight',fontStyle:'mono',radius:4});
      for(const [target,reference] of pairs){
        const a=getComputedStyle(document.querySelector(target)),b=getComputedStyle(document.querySelector(reference));
        for(const property of ['color','backgroundColor','backgroundImage','borderColor','borderRadius','fontFamily','fontSize'])if(a[property]!==b[property])throw Error(`${theme}/${appearanceMode}/${surfaceStyle}: ${target} ${property}: ${a[property]} != ${b[property]}`);
      }
      const accent=getComputedStyle(document.querySelector('[data-compression=publish]')).accentColor;
      if(accent!==getComputedStyle(document.querySelector('#reference-checkbox')).accentColor)throw Error('Checkbox ignores global accent');
      const activity=getComputedStyle(document.querySelector('#compression-activity')),reference=getComputedStyle(document.querySelector('#theme-reference'));
      for(const p of ['backgroundColor','backgroundImage','borderColor','borderRadius'])if(activity[p]!==reference[p])throw Error('Home compression indicator ignores '+p);
      rows.push({theme,appearanceMode,surfaceStyle});
    }
    qaTheme({uiTheme:'classic',appearanceMode:'dark',radius:4,fontStyle:'mono'});
    const small=getComputedStyle(document.querySelector('fieldset')).borderRadius;
    qaTheme({uiTheme:'classic',appearanceMode:'dark',radius:32,fontStyle:'serif'});
    const large=getComputedStyle(document.querySelector('fieldset')).borderRadius;
    if(small===large)throw Error('Fieldset radius ignores global setting');
    if(getComputedStyle(document.querySelector('[data-compression=codec]')).fontFamily!==getComputedStyle(document.body).fontFamily)throw Error('Global font not inherited');
    qaTheme({layoutMode:'tv',tvTextScale:150,appearanceMode:'dark'});
    if(parseFloat(getComputedStyle(document.querySelector('[data-compression=codec]')).minHeight)<50)throw Error('TV input sizing ignored');
    qaTheme({uiTheme:'classic',appearanceMode:'dark',fontStyle:'theme',radius:26});
    return rows;
  });
  const name=page.locator('[data-compression=name]');await name.fill('Unsaved title');
  await page.waitForTimeout(5200);assert.equal(await name.inputValue(),'Unsaved title');
  assert.equal(await page.locator('#compression-save').isEnabled(),true);
  await page.reload();await page.waitForFunction(()=>document.querySelector('#compression-save-state').textContent==='Unsaved changes');assert.equal(await name.inputValue(),'Unsaved title');
  await page.locator('#compression-cancel').click();await page.waitForFunction(()=>document.querySelector('#compression-save-state').textContent==='Saved');assert.equal(await name.inputValue(),'');assert.equal(saveCalls,0);
  await page.locator('[data-compression=enabled]').check();await page.locator('#compression-save').click();
  await page.waitForFunction(()=>document.querySelector('#compression-save-state').textContent==='Saved');assert.equal(settings.enabled,true);assert.equal(saveCalls,1);
  previewDelay=500;await page.locator('#compression-preview').click();await name.fill('Changed during preview');await page.waitForTimeout(800);
  assert.equal(await page.locator('#compression-queue').isDisabled(),true);assert.equal(await page.locator('#compression-review').isHidden(),true);
  await name.fill('');previewDelay=0;
  await page.locator('[data-compression=min_gib]').fill('4');await page.locator('#compression-preview').click();
  await page.waitForFunction(()=>!document.querySelector('#compression-review').hidden,{},{timeout:10000});assert.equal(queueCalls,0);assert.equal(await page.locator('#compression-queue').isEnabled(),true);assert.match(await page.locator('#compression-queue').innerText(),/Apply & start encoding/);
  assert.match(await page.locator('#compression-estimate').innerText(),/Rough estimate/);assert.equal(await page.locator('.compression-file').count(),50);
  await page.locator('#compression-next').click();
  try{await page.waitForFunction(()=>document.querySelector('#compression-page').textContent.includes('51–60'),{},{timeout:10000});}
  catch(e){console.log('Pagination diagnostics',await page.locator('#compression-page').innerText(),await page.locator('#compression-preview-status').innerText(),requests,errors);throw e;}
  assert.equal(await page.locator('.compression-file').count(),10);
  await page.screenshot({path:path.join(root,'validation/settings-desktop.png'),fullPage:true});
  await page.evaluate(()=>qaTheme({uiTheme:'wii-aero',appearanceMode:'light',surfaceStyle:'crystal',scheme:'ocean',fontStyle:'readable',radius:14}));
  await page.screenshot({path:path.join(root,'validation/settings-light.png'),fullPage:true});
  await page.evaluate(()=>{const button=document.querySelector('#compression-queue');button.click();button.click();});await page.waitForFunction(()=>document.querySelector('#compression-review').hidden);assert.equal(queueCalls,1);
  await page.locator('[data-compression=backup_raw]').check();revision++; // another browser saved in the meantime
  await page.locator('#compression-save').click();await page.waitForFunction(()=>!document.querySelector('#compression-error').hidden);assert.match(await page.locator('#compression-error').innerText(),/changed elsewhere/);
  assert.equal(await page.locator('[data-compression=backup_raw]').isChecked(),true);assert.equal(await page.locator('#compression-save').isEnabled(),true);
  assert.equal(await page.locator('progress[value="42.5"]').count()>0,true);assert.equal(await page.locator('progress[value="25"]').count()>0,true);assert.match(await page.locator('#compression-jobs').innerText(),/Reading original/);assert.equal(await page.locator('#compression-worker-slots').isVisible(),true);assert.equal(await page.locator('[data-compression=workers]').inputValue(),'2');
  const cancel=page.locator('[data-compression-job=def]');await cancel.focus();await page.waitForTimeout(5200);assert.equal(await cancel.evaluate(e=>document.activeElement===e),true);
  await page.setViewportSize({width:390,height:844});await page.evaluate(()=>qaTheme({uiTheme:'wii-aero',appearanceMode:'light',surfaceStyle:'solid',layoutMode:'mobile',scheme:'ocean',fontStyle:'readable',radius:14}));await page.screenshot({path:path.join(root,'validation/settings-mobile.png'),fullPage:true});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
  assert.deepEqual(errors,[]);
  const result={passed:true,browser:'Edge',themeCombinations:themeResults.length,checks:['actual global theme function across all interface themes, light/dark and surface modes','palette, font, radius and TV scale inheritance','Apply visible before preview and enabled after matching preview','draft survives polling and reload','cancel has no server writes','explicit save','preview has no queue writes','bulk pagination','single queue submission','optimistic conflict preserves draft','per-file progress','keyboard focus survives polling','mobile has no horizontal overflow'],saveCalls,queueCalls,pageErrors:errors};
  fs.writeFileSync(path.join(root,'validation/browser-settings.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);server.close();process.exitCode=1;});
