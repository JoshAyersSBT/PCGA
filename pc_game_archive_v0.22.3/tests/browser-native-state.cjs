// Real deployed EmulatorJS, generated NES code, local-only state fixture.
// Never starts a library ROM or writes a state to the appliance.
const {chromium}=require('playwright-core');
const http=require('node:http'),https=require('node:https'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),cache=path.join(root,'validation/emulator-cache');fs.mkdirSync(cache,{recursive:true});
const ca=fs.readFileSync(path.join(root,'../ssh-maintenance/live-public-ca.crt'));
const rom=Buffer.alloc(16+16384+8192);rom.set([0x4e,0x45,0x53,0x1a,1,1,2]);
// Initialize battery RAM to 0x11. A controller press writes 0x42,0x77;
// restoring a state must reproduce that progress in a fresh session.
rom.set([0x78,0xd8,0xa2,0xff,0x9a,0xa9,0x11,0x8d,0x00,0x60,
 0xa9,0x01,0x8d,0x16,0x40,0xa9,0x00,0x8d,0x16,0x40,0xad,0x16,0x40,0x29,0x01,0xf0,0xef,
 0xa9,0x42,0x8d,0x00,0x60,0xa9,0x77,0x8d,0x01,0x60,0x4c,0x0a,0x80],16);
for(const offset of [0x3ffa,0x3ffc,0x3ffe])rom.writeUInt16LE(0x8000,16+offset);
let stateBytes=null,downloads=0;const errors=[],logs=[];
const state=()=>({id:7,rom_id:42,name:'Generated NES resume test.state',emulator:'fceumm',core:'fceumm',size_bytes:stateBytes.length,updated_at:'2026-12-02T12:00:00Z',can_resume:true,resume_url:'/games/play/42?state=7'});
const server=http.createServer((req,res)=>{
 res.setHeader('Cross-Origin-Opener-Policy','same-origin');res.setHeader('Cross-Origin-Embedder-Policy','require-corp');res.setHeader('Cross-Origin-Resource-Policy','same-origin');
 const url=new URL(req.url,'http://localhost');res.setHeader('Content-Type','application/json');
 if(url.pathname==='/api/games/rom/42')return res.end(JSON.stringify({id:42,name:'Generated NES state test',platform:'NES',platform_slug:'nes',engine:'emulatorjs',playable:true,cores:['fceumm'],default_core:'fceumm',content_url:'/fixture.nes'}));
 if(url.pathname==='/api/games/rom/42/states')return res.end(JSON.stringify({available:true,items:stateBytes?[state()]:[]}));
 if(url.pathname==='/api/games/rom/42/states/7/content'){downloads++;res.setHeader('Content-Type','application/octet-stream');return res.end(stateBytes)}
 if(url.pathname==='/api/games/health')return res.end('{"available":true}');
 if(url.pathname==='/api/control/game-activity')return res.end('{}');
 if(url.pathname==='/fixture.nes'){res.setHeader('Content-Type','application/octet-stream');return res.end(rom)}
 if(url.pathname.startsWith('/api/games/ejs/')){
  const file=path.join(cache,Buffer.from(url.pathname+url.search).toString('hex'));if(fs.existsSync(file+'.json')){const meta=JSON.parse(fs.readFileSync(file+'.json'));res.statusCode=meta.status;res.setHeader('Content-Type',meta.type);return res.end(fs.readFileSync(file))}
  const upstream=https.get('https://192.168.4.45:8443'+url.pathname+url.search,{ca,timeout:30000},response=>{let chunks=[];response.on('data',chunk=>chunks.push(chunk));response.on('end',()=>{const bytes=Buffer.concat(chunks),meta={status:response.statusCode,type:response.headers['content-type']||'application/octet-stream'};if(meta.status===200){fs.writeFileSync(file,bytes);fs.writeFileSync(file+'.json',JSON.stringify(meta))}else logs.push(url.pathname+' '+meta.status);res.statusCode=meta.status;res.setHeader('Content-Type',meta.type);res.end(bytes)})});upstream.on('error',e=>{res.statusCode=502;res.end(e.message)});return;
 }
 res.setHeader('Content-Type','text/html; charset=utf-8');res.end(fs.readFileSync(path.join(root,'validation/player.html')));
});
(async()=>{await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true,args:['--enable-unsafe-swiftshader']});try{
 const origin='http://127.0.0.1:'+server.address().port,context=await browser.newContext(),page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')logs.push(m.text())});
 await page.goto(origin+'/games/play/42?setup=1');await page.waitForFunction(()=>!document.querySelector('#start').disabled);await page.locator('#start').click();await page.waitForFunction(()=>document.body.classList.contains('playing'),null,{timeout:90000});await page.waitForTimeout(1000);
 const initial=await page.evaluate(()=>{const g=window.EJS_emulator.gameManager,before=[...g.getSaveFile()].slice(0,4);for(let key=0;key<16;key++)g.simulateInput(0,key,1);return before});
 await page.waitForFunction(()=>window.EJS_emulator.gameManager.getSaveFile()[0]===0x42,null,{timeout:10000});
 const prepared=await page.evaluate(()=>{const e=window.EJS_emulator,g=e.gameManager;for(let key=0;key<16;key++)g.simulateInput(0,key,0);e.pause();return {after:[...g.getSaveFile()].slice(0,4),supportsStates:g.supportsStates(),state:[...g.getState()]}});prepared.before=initial;
 assert.equal(prepared.before[0],0x11);assert.deepEqual(prepared.after.slice(0,2),[0x42,0x77]);assert.equal(prepared.supportsStates,true);stateBytes=Buffer.from(prepared.state);assert.ok(stateBytes.length>100);
 await context.close();const fresh=await browser.newContext(),resume=await fresh.newPage();resume.on('pageerror',e=>errors.push(e.message));resume.on('console',m=>{if(m.type()==='error')logs.push(m.text())});
 await resume.goto(origin+'/games/play/42?state=7');await resume.waitForFunction(()=>!document.querySelector('#start').disabled);await resume.locator('#start').click();await resume.waitForFunction(()=>document.body.classList.contains('playing'),null,{timeout:90000});
 const restored=await resume.evaluate(()=>{const e=window.EJS_emulator;e.pause();return [...e.gameManager.getSaveFile()].slice(0,4)});assert.deepEqual(restored.slice(0,2),[0x42,0x77]);assert.equal(downloads,1);assert.deepEqual(errors,[]);
 await resume.screenshot({path:path.join(root,'validation/native-state.png')});const result={passed:true,core:'fceumm',actualDeployedRuntime:true,generatedTestRom:true,stateBytes:stateBytes.length,initialMemory:prepared.before,serializedMemory:prepared.after,restoredMemory:restored,freshBrowserContext:true,downloads,pageErrors:errors,consoleErrors:logs};fs.writeFileSync(path.join(root,'validation/native-state.json'),JSON.stringify(result,null,2));console.log(result);await fresh.close();
 }finally{await browser.close();server.close()}})().catch(e=>{console.error(e);fs.writeFileSync(path.join(root,'validation/native-state-failure.json'),JSON.stringify({error:e.message,errors,logs},null,2));server.close();process.exitCode=1});
