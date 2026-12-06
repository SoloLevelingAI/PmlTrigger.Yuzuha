const scenarios = new Set(['observed','happy','license-denied','login-rejected','host-unavailable']);
const keyboard = ['license','login','host','preview','apply','readback','dynamic','reset'];
const messages = {
  ready:['Offline simulation only. No AVEVA, license server, VM or engineering project is used.','仅离线仿真，不使用 AVEVA、许可服务器、虚拟机或工程。'],
  reset:['Scenario reset.','场景已重置。'],
  unverified:['There is no approved runtime evidence for this action.','此操作没有已核实的运行证据。'],
  'evidence-rejected':['The approved static shadow receipt is missing or invalid.','静态影子验收凭据缺失或校验失败。'],
  'replayed-preview':['Recorded isolated preview replayed. No files were written.','已回放隔离预览，未写入文件。'],
  'replayed-apply':['Recorded static update replayed in memory. No XML was changed.','已在内存回放静态更新，未修改 XML。'],
  'replayed-readback':['Recorded static readback replayed. Live loading remains unverified.','已回放静态复读，动态加载仍未验证。'],
  'invalid-transition':['Run Preview, Apply and Readback in order.','请依次预览、应用、复读。'],
  'synthetic-ready':['Synthetic inputs are active. Outcomes are not AVEVA observations.','当前使用人工输入，结果不是 AVEVA 实测。'],
  'simulated-granted':['Synthetic license granted. No keys or seats were used.','模拟许可通过，未使用真实密钥或席位。'],
  'simulated-denied':['Synthetic license denied.','模拟许可被拒绝。'],
  'simulated-signed-in':['Signed in to the synthetic DEMO project. No password was used.','模拟登录到 DEMO 工程，未使用真实密码。'],
  'simulated-rejected':['Synthetic sign-in rejected.','模拟登录被拒绝。'],
  'simulated-connected':['Connected to the in-memory DEMO session only.','仅连接到内存中的 DEMO 模拟会话。'],
  'simulated-unavailable':['Synthetic Host unavailable.','模拟 Host 不可用。'],
  'simulated-preview':['Synthetic Ribbon preview staged.','模拟 Ribbon 预览完成。'],
  'simulated-apply':['Synthetic Ribbon selected in memory.','模拟 Ribbon 已写入内存。'],
  'simulated-readback':['Synthetic Ribbon registration read back from memory.','已从内存回读模拟 Ribbon 注册。'],
  'simulated-loaded':['Synthetic Ribbon loaded. Real AVEVA was not used.','模拟 Ribbon 已加载，未调用真实 AVEVA。'],
  'prerequisite-missing':['A required previous step has not succeeded.','前置步骤尚未成功。'],
  unsupported:['Unknown simulator action.','未知模拟器操作。']
};
function makeSimulator(scenario, evidenceDigest = null) {
  const synthetic=scenario!=='observed';
  const digest=synthetic?null:evidenceDigest;
  let stage=0, license=false, signedIn=false, host=false;
  function staticRibbon(action) {
    if(!synthetic&&!digest) return 'evidence-rejected';
    const prefix=synthetic?'simulated':'replayed';
    if(action==='preview'&&stage===0){stage=1;return prefix+'-preview';}
    if(action==='apply'&&stage===1){stage=2;return prefix+'-apply';}
    if(action==='readback'&&stage===2)return prefix+'-readback';
    return 'invalid-transition';
  }
  function act(action) {
    if(action==='status')return synthetic?'synthetic-ready':digest?'ready':'evidence-rejected';
    if(action==='reset'){stage=0;license=signedIn=host=false;return 'reset';}
    if(['preview','apply','readback'].includes(action))return staticRibbon(action);
    if(!['license','login','host','dynamic'].includes(action))return 'unsupported';
    if(!synthetic)return 'unverified';
    if(action==='license'){license=scenario!=='license-denied';return license?'simulated-granted':'simulated-denied';}
    if(action==='login'){if(!license)return 'prerequisite-missing';signedIn=scenario!=='login-rejected';return signedIn?'simulated-signed-in':'simulated-rejected';}
    if(action==='host'){if(!signedIn)return 'prerequisite-missing';host=scenario!=='host-unavailable';return host?'simulated-connected':'simulated-unavailable';}
    return host&&stage===2?'simulated-loaded':'prerequisite-missing';
  }
  return (action,zh)=>{
    const result=act(action);
    return {release:'3.1',scenario:synthetic?'synthetic:'+scenario:scenario,action,result,stage,
      message:messages[result][zh?1:0],evidenceSha256:digest,origin:'offline-simulator',runtimeVerified:false,
      ...(synthetic?{project:'DEMO',license,signedIn,host}:{})};
  };
}

export { makeSimulator, scenarios, keyboard };
