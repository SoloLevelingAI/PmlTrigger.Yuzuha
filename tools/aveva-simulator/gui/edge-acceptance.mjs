/* Standalone Chromium CDP integration test for the offline artifact; no external dependencies. */
import { spawn, execFileSync } from 'node:child_process';
import { mkdir, readFile, writeFile, readdir } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';

const [browser, outArg, htmlArg]=process.argv.slice(2);
if(!browser||!outArg||!htmlArg) throw Error('Usage: node gui/edge-acceptance.mjs CHROMIUM_EXE RESULTS_DIR APP.html');
const out=resolve(outArg);await mkdir(out,{recursive:true});
const app=resolve(htmlArg), profile=join(out,'browser-profile');
const cli=join(out,'terminal.html');
const entry=fileURLToPath(new URL('../sim.mjs',import.meta.url));
const terminalOutput=execFileSync(process.execPath,[entry,'catalog','--item','/DEMO/PIPE-ELBOW-080'],{encoding:'utf8'});
const escape=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
await writeFile(cli,'<!doctype html><meta charset=utf-8><title>CLI output</title><style>body{margin:0;background:#121b21;color:#f3f6f7;padding:36px;font:18px/1.65 Consolas,monospace}p{color:#9bdddc;margin:0 0 20px}pre{font:inherit}</style><p>CLI output · captured from a real process</p><div>&gt; node sim.mjs catalog --item /DEMO/PIPE-ELBOW-080</div><pre>'+escape(terminalOutput)+'</pre>');
const proc=spawn(browser,['--headless=new','--disable-background-networking','--no-first-run','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{windowsHide:true,stdio:'ignore'});
const pause=(ms)=>new Promise(r=>setTimeout(r,ms));
let ws;
try{
 let port;
 for(let i=0;i<75;i++){try{port=(await readFile(join(profile,'DevToolsActivePort'),'utf8')).trim().split(/\r?\n/)[0];break;}catch{await pause(200);}}
 assert(port,'Browser private test port did not appear.');
 const target=(await (await fetch('http://127.0.0.1:'+port+'/json/list')).json()).find(x=>x.type==='page');
 ws=new WebSocket(target.webSocketDebuggerUrl);
 await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true});});
 const pending=new Map(), requests=[], pageErrors=[];
 let seq=0;
 ws.addEventListener('message',e=>{
   const m=JSON.parse(e.data);
   if(m.method==='Network.requestWillBeSent')requests.push(m.params.request.url);
   if(m.method==='Runtime.exceptionThrown')pageErrors.push(m.params.exceptionDetails.text);
   if(!pending.has(m.id))return;
   const [resolve,reject]=pending.get(m.id);pending.delete(m.id);
   m.error?reject(Error(m.error.message)):resolve(m.result);
 });
 function call(method,params={}){return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,[resolve,reject]);ws.send(JSON.stringify({id,method,params}));});}
 async function evalPage(expression){
   const resp=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
   if(resp.exceptionDetails)throw Error(resp.exceptionDetails.exception?.description??resp.exceptionDetails.text);
   return resp.result.value;
 }
 await call('Network.enable');await call('Runtime.enable');
 await call('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:out});
 async function open(path,width,height){
   await call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
   const uri=pathToFileURL(path).href+'?w='+width;
   await call('Page.navigate',{url:uri});
   for(let i=0;i<60;i++){
     if(await evalPage('location.href==='+JSON.stringify(uri)+'&&document.readyState==="complete"'))return;
     await pause(100);
   }
   throw Error('Page did not load at '+width);
 }
 async function shot(name){
   const {data}=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
   await writeFile(join(out,name),Buffer.from(data,'base64'));
 }
 await open(app,1280,900);
 assert(await evalPage('document.querySelector("#catalog-summary").innerText.includes("3 direct references · 1 missing")'));
 assert(await evalPage('document.querySelector("#catalog-file").hidden&&document.querySelector("#catalog-import").innerText==="Import snapshot JSON"'));
 await call('Input.dispatchKeyEvent',{type:'keyDown',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});
 await call('Input.dispatchKeyEvent',{type:'keyUp',key:'Tab',code:'Tab',windowsVirtualKeyCode:9});
 assert(await evalPage('document.activeElement.tagName==="BUTTON"&&document.activeElement.matches(":focus-visible")'));
 await evalPage('document.activeElement.blur()');
 await shot('PmlTwin-GUI-Catalog.png');
 const inject=async contents=>evalPage(`(()=>{const dt=new DataTransfer();dt.items.add(new File([${JSON.stringify(contents)}],'snapshot.json',{type:'application/json'}));const input=document.querySelector('#catalog-file');input.files=dt.files;input.dispatchEvent(new Event('change'));})()`);
 await inject('{');
 for(let i=0;i<30&&!(await evalPage('document.querySelector("#catalog-status").innerText.includes("Import rejected")'));i++)await pause(100);
 assert(await evalPage('document.querySelector("#catalog-status").innerText.includes("Import rejected")&&document.querySelector("#catalog-summary").innerText.includes("1 missing")'));
 await inject(JSON.stringify({schema:'pmltwin.catalog/1',project:'TEST',items:[{id:'/TEST/A',type:'Part',refs:[{kind:'Material',target:'/TEST/B'}]},{id:'/TEST/B',type:'Material',refs:[]}]}));
 for(let i=0;i<30&&!(await evalPage('document.querySelector("#catalog-status").innerText.includes("Snapshot loaded")'));i++)await pause(100);
 assert(await evalPage('document.querySelector("#catalog-status").innerText.includes("Snapshot loaded")'));
 await evalPage(`document.querySelector('#catalog-read').click();document.querySelector('#catalog-export').click();`);
 let download;
 for(let i=0;i<25&&!download;i++){
   if((await readdir(out)).includes('pmltwin-catalog-receipt.json'))download=JSON.parse(await readFile(join(out,'pmltwin-catalog-receipt.json'),'utf8'));
   else await pause(100);
 }
 assert.equal(download?.item?.id,'/TEST/A');assert.equal(download.unresolved,0);assert.equal(download.runtimeVerified,false);
 await evalPage(`document.querySelector('#tab-simulator').click();const sel=document.querySelector('#scenario');sel.value='host-unavailable';sel.dispatchEvent(new Event('change'));document.querySelector('#run').click();`);
 assert(await evalPage(`document.querySelector('#state-host').dataset.result==='simulated-unavailable'&&document.querySelector('#state-dynamic').dataset.result==='prerequisite-missing'`));
 await shot('PmlTwin-GUI-Fault-Recovery.png');
 await evalPage(`document.querySelector('#language').click();`);
 assert.equal(await evalPage('document.documentElement.lang'),'zh-CN');
 await evalPage(`document.querySelector('#language').click();`);
 assert.equal(await evalPage('document.documentElement.lang'),'en');
 await open(app,390,850);
 assert(await evalPage('document.documentElement.scrollWidth<=390'));
 await shot('PmlTwin-GUI-Narrow.png');
 await open(cli,1060,460);
 assert(await evalPage('document.querySelector("pre").textContent.includes("1 unresolved")'));
 await shot('PmlTwin-CLI-Output.png');
 assert.deepEqual(pageErrors,[]);
 assert(requests.every(s=>/^(file|blob|about):/.test(s)));
 console.log('PASS: keyboard focus, wide and narrow UI, import rejection and recovery, export, simulated Host failure, language, and no external requests. Screenshots captured.');
 // Close the browser explicitly in a separate request; it may close before acknowledging.
 ws.send(JSON.stringify({id:++seq,method:'Browser.close'}));
} finally { ws?.close();try{proc.kill();}catch{} }
