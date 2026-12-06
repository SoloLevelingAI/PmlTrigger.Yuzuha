const words={
catalogTab:['Catalogue','目录库'],simulatorTab:['Simulation','仿真'],
catalogTitle:['Trace a catalogue item','查看目录件引用'],
catalogIntro:['Inspect direct references and find missing data before handoff. No live engineering project is connected.','交接前找出直接引用和缺项，不连接真实工程。'],
catalogInputs:['Source and item','数据来源与目录件'],importCatalog:['Import snapshot JSON','导入 JSON 快照'],
selectItem:['Catalogue item','目录件'],inspectCatalog:['Read references','读取引用'],restoreDemo:['Use demo data','恢复演示数据'],
directReferences:['Direct references','直接引用'],exportCatalog:['Export receipt','导出回执'],
catalogEmpty:['Select an item and read its references.','选择目录件并读取引用。'],
demoSource:['Synthetic demo snapshot','人工演示快照'],localSource:['Imported snapshot · not live-verified','已导入快照，未经实机核验'],
resolved:['Found','已找到'],unresolved:['Missing','缺失'],importFailed:['Import rejected. The previous snapshot is still open.','导入被拒，原快照仍保留。'],
imported:['Snapshot loaded. Select an item to inspect.','快照已载入，选择目录件后查看引用。'],
catalogReady:['Reference report ready.','引用报告已生成。'],badSize:['Choose a JSON file no larger than 1 MiB.','请选择不超过 1 MiB 的 JSON 文件。'],

eyebrow:['E3D 3.1  /  OFFLINE LAB','E3D 3.1  /  离线实验台'],
title:['PmlTwin Workbench','PmlTwin 仿真工作台'],
intro:['Inspect engineering snapshots or rehearse launch workflows, entirely offline.','不用启动 AVEVA，即可演练许可、登录、Host 和 Ribbon。'],
scenario:['Scenario','场景'],run:['Run scenario','运行场景'],reset:['Reset','重置'],
license:['License','许可'],login:['Project sign-in','工程登录'],host:['Host session','Host 会话'],dynamic:['Live Ribbon','动态 Ribbon'],
licenseTip:['Check the scenario outcome; no seats are consumed.','检查场景结果，不占用真实席位。'],
loginTip:['Simulate project access without credentials.','无须账号密码，模拟工程访问。'],
hostTip:['Check the selected scenario’s session.','检查当前场景的会话。'],
dynamicTip:['The replay never proves native loading.','回放不会把动态加载标为已验证。'],
checkLicense:['Check license','检查许可'],checkLogin:['Check sign-in','检查登录'],checkHost:['Check Host','检查 Host'],checkDynamic:['Check live Ribbon','检查动态 Ribbon'],
static:['Static Ribbon','静态 Ribbon'],staticTip:['Preview, apply in memory, then read back. No files are changed.','先预览，再在内存应用并回读，不修改文件。'],
preview:['1 · Preview','1 · 预览'],apply:['2 · Apply in memory','2 · 内存应用'],readback:['3 · Read back','3 · 回读'],
receipt:['Run receipts','运行回执'],export:['Export JSONL','导出 JSONL'],raw:['Show raw receipts','查看原始回执'],
observed:['Recorded static replay','已记录的静态回放'],happy:['Synthetic: complete workflow','人工场景：完整流程'],
'license-denied':['Synthetic: license denied','人工场景：许可被拒绝'],'login-rejected':['Synthetic: sign-in rejected','人工场景：登录被拒绝'],
'host-unavailable':['Synthetic: Host unavailable','人工场景：Host 不可用'],
unavailable:['Evidence unavailable','缺少可核验的证据'],missingEvidence:['This checkout includes no recorded AVEVA files. Select a synthetic scenario to rehearse the workflow.','此仓库不含 AVEVA 观察记录。可选人工场景进行演练。'],
recorded:['Evidence-backed replay','证据回放'],synthetic:['Synthetic test','人工测试'],
observedNotice:['Uses the historical E3D 3.1 shadow-copy static test. License, sign-in, Host and live Ribbon remain unverified.','回放已完成的 E3D 3.1 影子副本静态测试。许可、登录、Host 和动态 Ribbon 仍未验证。'],
syntheticNotice:['All outcomes here are invented test cases, not observations of AVEVA.','这里的结果均为人工测试，不是 AVEVA 实测。'],
untested:['Not run','尚未运行'],
unverified:['Unverified','未验证'],passed:['Simulated success','模拟成功'],failed:['Simulated failure','模拟失败'],recording:['Replayed','已回放'],blocked:['Blocked','已拦截'],
empty:['Run a frame to see results here.','执行操作后可在这里查看结果。']
};
const byId=id=>document.getElementById(id);
let zh=false;try {zh=localStorage.getItem('pmltwin-sim.language')==='zh';}catch{}
let sim,history=[];
const l=k=>words[k][zh?1:0];
const select=byId('scenario');
for(const v of scenarios){const option=document.createElement('option');option.value=v;select.add(option);}
const actions=['license','login','host','preview','apply','readback','dynamic'];
select.value=EVIDENCE_DIGEST?'observed':'happy';
function start(){
  sim=makeSimulator(select.value, EVIDENCE_DIGEST);
  history=[]; byId('announcement').textContent='';
}
const matching={license:['license'],login:['login'],host:['host'],dynamic:['dynamic'],static:['preview','apply','readback']};
function localized(r){
  return messages[r.result][zh?1:0];
}
function badge(r) {
  if(!r)return ['untested',''];
  if(r.result==='unverified')return ['unverified','warn'];
  if(r.result.startsWith('replayed-'))return ['recording','pass'];
  if(/^simulated-(granted|signed-in|connected|loaded|preview|apply|readback)$/.test(r.result))return ['passed','pass'];
  if(/^simulated-(denied|rejected|unavailable)$/.test(r.result))return ['failed','warn'];
  return ['blocked','warn'];
}
function render(){
  document.documentElement.lang=zh?'zh-CN':'en';
  document.querySelectorAll('[data-t]').forEach(x=>x.textContent=l(x.dataset.t));
  const btn=byId('language');btn.textContent=zh?'English':'Chinese (Simplified)';
  for(const option of select.options)option.textContent=l(option.value);
  const observed=select.value==='observed';
  byId('source').textContent=l(observed?(EVIDENCE_DIGEST?'recorded':'unavailable'):'synthetic');
  byId('source-description').textContent=l(observed?(EVIDENCE_DIGEST?'observedNotice':'missingEvidence'):'syntheticNotice');
  byId('source').dataset.tone=observed?'':'warn';
  for(const [key,set] of Object.entries(matching)){
    const row=history.findLast ? history.findLast(x=>set.includes(x.action)) : [...history].reverse().find(x=>set.includes(x.action));
    const [label,tone]=badge(row); const element=byId('state-'+key);
    element.textContent=l(label);element.dataset.tone=tone;element.dataset.result=row?.result??'';
  }
  byId('receipts').replaceChildren(...history.map(r=>{
    const el=document.createElement('li');
    el.textContent=localized(r);return el;
  }));
  byId('raw').textContent=history.map(x=>JSON.stringify({...x,message:localized(x)})).join('\n')||l('empty');
  byId('export').disabled=history.length===0;
  renderCatalog();
}
function execute(action){history.push(sim(action,zh));if(history.length>100)history.shift();}
function showLatest(){render();byId('announcement').textContent=history.length?localized(history.at(-1)):l('empty');}
select.addEventListener('change',()=>{start();showLatest();});
byId('reset').addEventListener('click',()=>{start();showLatest();});
byId('run').addEventListener('click',()=>{start();for(const action of actions)execute(action);showLatest();});
for(const button of document.querySelectorAll('[data-action]'))button.addEventListener('click',()=>{execute(button.dataset.action);showLatest();});
byId('language').addEventListener('click',()=>{
  zh=!zh;try{localStorage.setItem('pmltwin-sim.language',zh?'zh':'en');}catch{}showLatest();
});
byId('export').addEventListener('click',()=>{
  const data=history.map(x=>JSON.stringify({...x,message:localized(x)})).join('\n')+'\n';
  const url=URL.createObjectURL(new Blob([data],{type:'application/x-ndjson'}));
  const link=document.createElement('a');link.href=url;link.download='pmltwin-offline-receipts.jsonl';link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
});
let catalog=readCatalog(demoCatalog,'synthetic'), report=catalog.lookup(demoCatalog.items[0].id), catalogNotice='';
function renderCatalog(){
 const s=byId('catalog-item'),selection=s.value||report?.item.id||'';
 s.replaceChildren(...catalog.ids.map(id=>{const o=document.createElement('option');o.value=id;o.textContent=id;return o;}));
 if(catalog.ids.includes(selection))s.value=selection;
 byId('catalog-source').textContent=l(catalog.origin==='synthetic'?'demoSource':'localSource')+'  /  '+catalog.project;
 byId('catalog-summary').textContent=report?report.item.id+'  ·  '+(zh?report.references.length+' 条直接引用，'+report.unresolved+' 条缺失':report.references.length+' direct references · '+report.unresolved+' missing'):l('catalogEmpty');
 byId('catalog-refs').replaceChildren(...(report?.references??[]).map(r=>{
    const line=document.createElement('li'),tag=document.createElement('span'),kind=document.createElement('span'),target=document.createElement('code');
    tag.className='tag';tag.dataset.tone=r.status==='resolved'?'pass':'warn';tag.textContent=l(r.status);
    kind.textContent=r.kind;target.textContent=r.target;line.append(tag,kind,target);return line;
 }));
 byId('catalog-export').disabled=!report;
 byId('catalog-read').disabled=catalog.ids.length===0;
 byId('catalog-status').textContent=catalogNotice?l(catalogNotice):'';
}
function page(which){
 const isCatalog=which==='catalog';
 byId('catalog-page').hidden=!isCatalog;byId('simulator-page').hidden=isCatalog;
 byId('tab-catalog').setAttribute('aria-pressed',String(isCatalog));
 byId('tab-simulator').setAttribute('aria-pressed',String(!isCatalog));
}
byId('catalog-import').onclick=()=>{const input=byId('catalog-file');input.value='';input.click();};
byId('tab-catalog').onclick=()=>page('catalog');
byId('tab-simulator').onclick=()=>page('simulator');
byId('catalog-item').onchange=()=>{report=null;catalogNotice='';renderCatalog();};
byId('catalog-read').onclick=()=>{report=catalog.lookup(byId('catalog-item').value);catalogNotice='catalogReady';renderCatalog();};
byId('catalog-demo').onclick=()=>{catalog=readCatalog(demoCatalog,'synthetic');report=catalog.lookup(demoCatalog.items[0].id);catalogNotice='';byId('catalog-file').value='';byId('catalog-item').value=report.item.id;renderCatalog();};
let importEpoch=0;
byId('catalog-demo').addEventListener('click',()=>importEpoch++);
byId('catalog-file').onchange=async e=>{
 const f=e.target.files[0], epoch=++importEpoch;if(!f)return;
 if(f.size>1048576){catalogNotice='badSize';renderCatalog();return;}
 try{
  const next=readCatalog(JSON.parse((await f.text()).replace(/^\uFEFF/,'')),'imported');
  if(epoch!==importEpoch)return;
  catalog=next;report=null;catalogNotice='imported';
 }catch{if(epoch!==importEpoch)return;catalogNotice='importFailed';}
 renderCatalog();
};
byId('catalog-export').onclick=()=>{
 if(!report)return;
 const href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)+'\n'],{type:'application/json'}));
 const link=document.createElement('a');link.href=href;link.download='pmltwin-catalog-receipt.json';link.click();setTimeout(()=>URL.revokeObjectURL(href),1000);
};
start();showLatest();
