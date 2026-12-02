const {chromium}=require('playwright-core');
const http=require('node:http'),fs=require('node:fs'),path=require('node:path');
const assets=path.resolve(__dirname,'../assets');
const requests=[],logs=[],errors=[];
const elf=Buffer.alloc(0x108);
elf.set([0x7f,0x45,0x4c,0x46,1,1,1]);elf.writeUInt16LE(2,16);elf.writeUInt16LE(8,18);elf.writeUInt32LE(1,20);
elf.writeUInt32LE(0x100000,24);elf.writeUInt32LE(52,28);elf.writeUInt16LE(52,40);elf.writeUInt16LE(32,42);elf.writeUInt16LE(1,44);
elf.writeUInt32LE(1,52);elf.writeUInt32LE(0x100,56);elf.writeUInt32LE(0x100000,60);elf.writeUInt32LE(0x100000,64);
elf.writeUInt32LE(8,68);elf.writeUInt32LE(8,72);elf.writeUInt32LE(5,76);elf.writeUInt32LE(16,80);elf.writeUInt32LE(0x08040000,0x100);
let disc=false;
const iso=Buffer.alloc(2*1024*1024);
function both32(b,p,n){b.writeUInt32LE(n,p);b.writeUInt32BE(n,p+4);}
function both16(b,p,n){b.writeUInt16LE(n,p);b.writeUInt16BE(n,p+2);}
function record(name,sector,size,dir=false){const bytes=typeof name==='number'?Buffer.from([name]):Buffer.from(name);const out=Buffer.alloc(33+bytes.length+(bytes.length%2===0?1:0));out[0]=out.length;both32(out,2,sector);both32(out,10,size);out[18]=126;out[19]=12;out[20]=1;out[25]=dir?2:0;both16(out,28,1);out[32]=bytes.length;out.set(bytes,33);return out;}
const pvd=iso.subarray(16*2048,17*2048);pvd[0]=1;pvd.write('CD001',1);pvd[6]=1;pvd.write('PLAYSTATION',8);pvd.write('PCGA_TEST',40);both32(pvd,80,1024);both16(pvd,120,1);both16(pvd,124,1);both16(pvd,128,2048);pvd.set(record(0,20,2048,true),156);pvd[881]=1;
iso[17*2048]=255;iso.write('CD001',17*2048+1);iso[17*2048+6]=1;
both32(pvd,132,10);pvd.writeUInt32LE(18,140);iso[18*2048]=1;iso.writeUInt32LE(20,18*2048+2);iso.writeUInt16LE(1,18*2048+6);
const cnf=Buffer.from('BOOT2 = cdrom0:\\MAIN.ELF;1\r\nVER = 1.00\r\nVMODE = NTSC\r\n');
let pos=20*2048;for(const r of [record(0,20,2048,true),record(1,20,2048,true),record('SYSTEM.CNF;1',21,cnf.length),record('MAIN.ELF;1',22,elf.length)]){iso.set(r,pos);pos+=r.length;}
iso.set(cnf,21*2048);iso.set(elf,22*2048);
const server=http.createServer((req,res)=>{
  res.setHeader('Cross-Origin-Opener-Policy','same-origin');res.setHeader('Cross-Origin-Embedder-Policy','require-corp');
  res.setHeader('Cross-Origin-Resource-Policy','same-origin');
  res.setHeader('Content-Security-Policy',"default-src 'self' blob: data:; script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; worker-src 'self' blob:; connect-src 'self' blob:; style-src 'self' 'unsafe-inline'");
  if(req.url==='/favicon.ico'){res.statusCode=204;res.end();return;}
  if(req.url==='/api/games/rom/42'){res.setHeader('Content-Type','application/json');res.end(JSON.stringify({id:42,name:'PCGA test homebrew',platform:'PS2',platform_slug:'ps2',engine:'playjs',playable:true,fs_name:disc?'test.iso':'test.elf',content_url:'/content'}));return;}
  if(req.url==='/content'){
    requests.push({range:req.headers.range||null,disc});
    if(!disc){res.end(elf);return;}
    const [,a,b]=/bytes=(\d+)-(\d+)/.exec(req.headers.range);const start=Number(a),end=Math.min(Number(b),2*1024*1024-1);
    res.statusCode=206;res.setHeader('Content-Range',`bytes ${start}-${end}/${2*1024*1024}`);res.end(iso.subarray(start,end+1));return;
  }
  if(req.url==='/api/control/game-activity'){res.end('{}');return;}
  const name=req.url==='/games/ps2/42'?'player.html':req.url.split('/').pop();
  if(!['player.html','Play.js','Play.wasm','romm-disc.mjs','player.mjs'].includes(name)){res.statusCode=404;res.end();return;}
  res.setHeader('Content-Type',name.endsWith('wasm')?'application/wasm':name.endsWith('html')?'text/html':'text/javascript');res.end(fs.readFileSync(path.join(assets,name)));
});
(async()=>{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const browser=await chromium.launch({executablePath:process.env.PLAYJS_BROWSER || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true,args:['--enable-unsafe-swiftshader'],timeout:30000});
 try {
  const page=await browser.newPage();page.on('console',m=>logs.push(m.type()+': '+m.text()));page.on('pageerror',e=>errors.push(e.message));
  await page.goto(`http://127.0.0.1:${server.address().port}/games/ps2/42`);
  await page.waitForFunction(()=>!document.querySelector('#start').disabled,{},{timeout:45000});
  const prepared=await page.locator('#status').innerText();await page.locator('#start').click();
  await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('Boot requested'),{},{timeout:10000});
  await page.waitForTimeout(2500);
  const status=await page.locator('#status').innerText();
  await page.screenshot({path:path.join(__dirname,'playjs-browser.png')});
  const download=page.waitForEvent('download');await page.locator('summary').click();await page.locator('#export').click();const file=await download;await file.saveAs(path.join(__dirname,'test-saves.json'));
  disc=true;await page.reload();await page.waitForFunction(()=>!document.querySelector('#start').disabled,{},{timeout:45000});
  await page.locator('#start').click();await page.waitForTimeout(2500);
  const result={prepared,status,discStatus:await page.locator('#status').innerText(),requests,logs,errors};
  fs.writeFileSync(path.join(__dirname,'browser-result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));
  if(errors.length || !result.discStatus.includes('Play! running') || requests.filter(r=>r.disc).length<2)throw Error('Browser runtime check failed');
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);server.close();process.exitCode=1});
