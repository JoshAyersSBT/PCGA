const {chromium}=require('playwright-core');
const http=require('node:http'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),component=n=>fs.readFileSync(path.join(root,'components',n),'utf8');
const original=fs.readFileSync(path.join(root,'validation/portal.html'),'utf8');
const styles=[...original.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/gi)].map(x=>x[1]).join('\n');
const html='<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'+styles+'\nbody{overflow:auto!important;position:static!important;background:#160f0b;color:#fff4e6}.qa-shell{max-width:1100px;margin:24px auto;padding:16px}.qa-shell .settings-card{display:block}.qa-shell select,.qa-shell input{font-family:inherit}</style></head><body><main class="qa-shell">'+component('compression-panel.html')+'<section id="compression-activity" hidden></section></main><script>function openSettings(){}</script><script>'+component('settings-behavior.js')+'</script><script>'+component('compression-panel.js')+'</script></body></html>';
let settings={enabled:false,backup_raw:false,codec:'hevc',quality:'balanced',min_savings:10,publish:false,min_gib:0,library:'all',source_codec:'all',min_height:0,name:'',recompress:false};
let revision=0,plan=null,queueCalls=0,saveCalls=0;
const errors=[],requests=[];
const jobs=[{id:'abc',source:'movies/Example feature.mkv',settings:{codec:'hevc'},state:'encoding',percent:42.5,origin:'ingest',detail:'Encoding video; original remains intact.'},{id:'def',source:'tv/Waiting episode.mkv',settings:{codec:'av1'},state:'waiting_nas',percent:0,origin:'bulk',detail:'NAS is not mounted.'}];
const server=http.createServer((req,res)=>{
 if(req.url==='/api/control/action'){
  let data='';req.on('data',c=>data+=c);req.on('end',()=>{
   const payload=JSON.parse(data);requests.push(payload.action);res.setHeader('Content-Type','application/json');
   if(payload.action==='compression-state')return res.end(JSON.stringify({ok:true,settings,revision,jobs,worker:{stale:false},nas:{available:false,detail:'NAS is not mounted.'},plan:plan?{...plan,rows:plan.rows.slice(Number(payload.offset)||0,(Number(payload.offset)||0)+50)}:null}));
   if(payload.action==='compression-save'){saveCalls++;if(payload.revision!==revision){res.statusCode=400;return res.end(JSON.stringify({ok:false,error:'Settings changed elsewhere. Reload saved settings before saving.'}));}settings=payload.settings;revision++;return res.end(JSON.stringify({ok:true,settings,revision}));}
   if(payload.action==='compression-preview'){plan={id:'plan1',state:'ready',settings:payload.settings,count:60,skipped:2,source_bytes:600*1024**3,estimated_saved:200*1024**3,rows:Array.from({length:60},(_,i)=>({source:`movies/Film ${i+1}.mkv`,bytes:10*1024**3,codec:'h264',height:1080,estimated_saved:3*1024**3}))};return res.end('{"ok":true,"plan_id":"plan1"}');}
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
  const name=page.locator('[data-compression=name]');await name.fill('Unsaved title');
  await page.waitForTimeout(5200);assert.equal(await name.inputValue(),'Unsaved title');
  assert.equal(await page.locator('#compression-save').isEnabled(),true);
  await page.reload();await page.waitForFunction(()=>document.querySelector('#compression-save-state').textContent==='Unsaved changes');assert.equal(await name.inputValue(),'Unsaved title');
  await page.locator('#compression-cancel').click();await page.waitForFunction(()=>document.querySelector('#compression-save-state').textContent==='Saved');assert.equal(await name.inputValue(),'');assert.equal(saveCalls,0);
  await page.locator('[data-compression=enabled]').check();await page.locator('#compression-save').click();
  await page.waitForFunction(()=>document.querySelector('#compression-save-state').textContent==='Saved');assert.equal(settings.enabled,true);assert.equal(saveCalls,1);
  await page.locator('[data-compression=min_gib]').fill('4');await page.locator('#compression-preview').click();
  await page.waitForFunction(()=>!document.querySelector('#compression-review').hidden,{},{timeout:10000});assert.equal(queueCalls,0);
  assert.match(await page.locator('#compression-estimate').innerText(),/Rough estimate/);assert.equal(await page.locator('.compression-file').count(),50);
  await page.locator('#compression-next').click();
  try{await page.waitForFunction(()=>document.querySelector('#compression-page').textContent.includes('51–60'),{},{timeout:10000});}
  catch(e){console.log('Pagination diagnostics',await page.locator('#compression-page').innerText(),await page.locator('#compression-preview-status').innerText(),requests,errors);throw e;}
  assert.equal(await page.locator('.compression-file').count(),10);
  await page.screenshot({path:path.join(root,'validation/settings-desktop.png'),fullPage:true});
  await page.locator('#compression-queue').click();await page.waitForFunction(()=>document.querySelector('#compression-review').hidden);assert.equal(queueCalls,1);
  await page.locator('[data-compression=backup_raw]').check();revision++; // another browser saved in the meantime
  await page.locator('#compression-save').click();await page.waitForFunction(()=>!document.querySelector('#compression-error').hidden);assert.match(await page.locator('#compression-error').innerText(),/changed elsewhere/);
  assert.equal(await page.locator('[data-compression=backup_raw]').isChecked(),true);assert.equal(await page.locator('#compression-save').isEnabled(),true);
  assert.equal(await page.locator('progress').first().getAttribute('value'),'42.5');
  const cancel=page.locator('[data-compression-job=def]');await cancel.focus();await page.waitForTimeout(5200);assert.equal(await cancel.evaluate(e=>document.activeElement===e),true);
  await page.setViewportSize({width:390,height:844});await page.screenshot({path:path.join(root,'validation/settings-mobile.png'),fullPage:true});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
  assert.deepEqual(errors,[]);
  const result={passed:true,browser:'Edge',checks:['draft survives polling and reload','cancel has no server writes','explicit save','preview has no queue writes','bulk pagination','single queue submission','optimistic conflict preserves draft','per-file progress','keyboard focus survives polling','mobile has no horizontal overflow'],saveCalls,queueCalls,pageErrors:errors};
  fs.writeFileSync(path.join(root,'validation/browser-settings.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);server.close();process.exitCode=1;});
