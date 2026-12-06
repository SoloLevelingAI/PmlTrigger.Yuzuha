/* Run after build-gui.mjs. Uses a test-only Playwright installation. */
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const {resolve}=require('node:path');
const {chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_BIN||'/usr/bin/chromium',headless:true});
 try {
  const page=await browser.newPage({viewport:{width:1280,height:960},acceptDownloads:true});
  const errors=[], network=[];
  page.on('pageerror',e=>errors.push(String(e)));
  page.on('request',r=>{if(!/^(file|blob):/.test(r.url()))network.push(r.url());});
  await page.goto(pathToFileURL(resolve(__dirname,'../PmlTwin-Simulation-Workbench.html')).href);
  const label=async id=>page.locator('#state-'+id).getAttribute('data-result');
  const lines=async()=>JSON.parse('['+(await page.locator('#raw').textContent()).trim().split('\n').join(',')+']');
  const mode=async s=>page.locator('#scenario').selectOption(s);
  const run=async()=>page.locator('#run').click();
  assert.equal(await page.locator('html').getAttribute('lang'),'en');
  assert.doesNotMatch(await page.locator('body').innerText(),/[\u3400-\u9fff]/);
  await page.getByRole('button',{name:'2 · Apply in memory'}).click();
  assert.equal(await label('static'),'invalid-transition');
  await mode('observed');await run();
  assert.equal(await label('static'),'evidence-rejected');
  assert.equal(await label('dynamic'),'unverified');
  assert.equal(await label('license'),'unverified');
  for(const row of await lines()) {assert.equal(row.runtimeVerified,false);assert.equal(row.origin,'offline-simulator');assert.equal(row.scenario,'observed');}
  await mode('happy');
  assert.equal(await label('static'),'');
  await run();
  assert.equal(await label('license'),'simulated-granted');assert.equal(await label('login'),'simulated-signed-in');
  assert.equal(await label('host'),'simulated-connected');assert.equal(await label('dynamic'),'simulated-loaded');
  assert.ok((await lines()).every(r=>r.scenario==='synthetic:happy'&&!r.evidenceSha256&&!r.runtimeVerified));
  const dl=page.waitForEvent('download');
  await page.locator('#export').click();
  assert.equal((await dl).suggestedFilename(),'pmltwin-offline-receipts.jsonl');
  await page.screenshot({path:resolve(__dirname,'gui-1280.png'),fullPage:true});
  for(const [scenario,card,status] of [['license-denied','license','simulated-denied'],['login-rejected','login','simulated-rejected'],['host-unavailable','host','simulated-unavailable']]) {await mode(scenario);await run();assert.equal(await label(card),status);assert.equal(await label('dynamic'),'prerequisite-missing');}
  await page.locator('#language').click();
  assert.equal(await page.locator('html').getAttribute('lang'),'zh-CN');
  await page.locator('#language').click();
  assert.equal(await page.locator('html').getAttribute('lang'),'en');
  await page.locator('#reset').click();
  assert.equal(await label('license'),'');
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
  await page.screenshot({path:resolve(__dirname,'gui-390.png'),fullPage:true});
  assert.deepEqual(errors,[]);assert.deepEqual(network,[]);
  console.log('PASS: desktop/mobile, English/Simplified Chinese, manual refusal, both replay modes, three synthetic failures, reset, JSONL export, zero external requests.');
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
