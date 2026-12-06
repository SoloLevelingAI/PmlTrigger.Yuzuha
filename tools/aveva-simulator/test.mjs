import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync, writeFileSync, mkdtempSync, mkdirSync, cpSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
const here=fileURLToPath(new URL('.',import.meta.url));
const script=join(here,'sim.mjs');
function run(args,from=script,input) {
  const p=spawnSync(process.execPath,[from,...args],{encoding:'utf8',input});
  assert.equal(p.status,0,p.stderr);
  return p.stdout;
}
function check(args,expected,from=script) {
  const rows=run(['--json',...args],from).trim().split(/\r?\n/).map(JSON.parse);
  assert.deepEqual(rows.map(x=>x.result),expected);
  for(const x of rows){assert.equal(x.runtimeVerified,false);assert.equal(x.origin,'offline-simulator');}
  return rows;
}
const tests= [
  ()=>check(['--scenario','observed','status','license','login','host','dynamic'],['evidence-rejected','unverified','unverified','unverified','unverified']),
  ()=>check(['--scenario','happy','preview','apply','readback'],['simulated-preview','simulated-apply','simulated-readback']),
  ()=>check(['readback','apply','preview','apply','reset','readback'],['invalid-transition','invalid-transition','simulated-preview','simulated-apply','reset','invalid-transition']),
  ()=>check(['--scenario','happy','license','login','host','preview','apply','readback','dynamic'],['simulated-granted','simulated-signed-in','simulated-connected','simulated-preview','simulated-apply','simulated-readback','simulated-loaded']),
  ()=>check(['--scenario','license-denied','license','login','host','dynamic'],['simulated-denied','prerequisite-missing','prerequisite-missing','prerequisite-missing']),
  ()=>check(['--scenario','login-rejected','license','login','host'],['simulated-granted','simulated-rejected','prerequisite-missing']),
  ()=>check(['--scenario','host-unavailable','license','login','host','dynamic'],['simulated-granted','simulated-signed-in','simulated-unavailable','prerequisite-missing']),
  ()=>check(['--scenario','happy','login','host','dynamic','reset','host'],['prerequisite-missing','prerequisite-missing','prerequisite-missing','reset','prerequisite-missing']),
  ()=>{const [x]=check(['--scenario','happy','license'],['simulated-granted']);assert.equal(x.evidenceSha256,null);assert.match(x.scenario,/^synthetic:/);},
  ()=>{const p=spawnSync(process.execPath,[script,'--json','not-an-action'],{encoding:'utf8'});assert.equal(p.status,2);assert.equal(p.stdout,'');assert.match(p.stderr,/Unknown action/);},
  ()=>{const p=spawnSync(process.execPath,[script,'--scenario','made-up'],{encoding:'utf8'});assert.equal(p.status,2);},
  ()=>assert.match(run([],script,'9\n0\n'),/9 语言/),
  ()=>assert.doesNotMatch(run([],script,'0\n'),/[\u3400-\u9fff]/),
  ()=>{const tmp=mkdtempSync(join(tmpdir(),'pmlsim-test-'));try{
    mkdirSync(join(tmp,'fixtures'));for(const f of ['sim.mjs','engine.mjs','evidence.mjs','catalog.mjs','catalog-cli.mjs']) cpSync(join(here,f),join(tmp,f));
    writeFileSync(join(tmp,'fixtures','ribbon-31-shadow.json'),'{"fictional":true}');
    writeFileSync(join(tmp,'fixtures','approved.sha256.json'),'{"ribbon31Shadow":{"sha256":"0000","classification":"observed-static-shadow","release":"3.1","source":"Synthetic negative test"}}');
    check(['--scenario','observed','status','preview','apply'],['evidence-rejected','evidence-rejected','evidence-rejected'],join(tmp,'sim.mjs'));
  }finally{rmSync(tmp,{force:true,recursive:true});}}
];
for (const test of tests) test();
console.log(`PASS ${tests.length}/${tests.length} simulator tests on ${process.platform} (${process.version})`);
