import { startCatalog } from './catalog-cli.mjs';
import { createInterface } from 'node:readline';
import { makeSimulator, scenarios, keyboard } from './engine.mjs';
import { observedDigest } from './evidence.mjs';

const args=process.argv.slice(2);
if(args[0]==='catalog')process.exit(startCatalog(args.slice(1)));
let scenario='happy', zh=false, json=false;
const actions=[];
for(let i=0;i<args.length;i++){
  const a=args[i];
  if(a==='--version'){console.log('pmltwin offline workbench 0.2.0');process.exit(0);}
  if(a==='--help'){
    console.log('Usage: node sim.mjs [--zh] [--json] [--scenario observed|happy|license-denied|login-rejected|host-unavailable] [action ...]');
    console.log('Actions: status, '+keyboard.join(', '));
    console.log('Read an offline catalogue snapshot: node sim.mjs catalog --help');
    process.exit(0);
  }
  if(a==='--zh')zh=true;
  else if(a==='--json')json=true;
  else if(a==='--scenario')scenario=args[++i];
  else if(a.startsWith('--')){console.error('Unknown option: '+a);process.exit(2);}
  else actions.push(a);
}
if(!scenarios.has(scenario)){console.error('Unknown scenario. Use --help.');process.exit(2);}
const invalid=actions.find(action=>action!=='status'&&!keyboard.includes(action));
if(invalid){console.error('Unknown action: '+JSON.stringify(invalid)+'. Use --help.');process.exit(2);}
const simulator=makeSimulator(scenario, scenario==='observed'?observedDigest():null);
const emit=(action)=>{
  const x=simulator(action,zh);
  console.log(json?JSON.stringify(x):'['+x.result+'] '+x.message);
};
if(actions.length||json){
  for(const action of actions.length?actions:['status'])emit(action);
}else{
  emit('status');
  const rl=createInterface({input:process.stdin,output:process.stdout,terminal:!!(process.stdin.isTTY&&process.stdout.isTTY)});
  const menu=()=>console.log(zh?'1 许可 | 2 登录 | 3 Host | 4 静态预览 | 5 模拟应用 | 6 复读 | 7 动态 Ribbon | 8 重置 | 9 语言 | 0 退出'
     :'1 License | 2 Login | 3 Host | 4 Static preview | 5 Apply (replay) | 6 Readback | 7 Live Ribbon | 8 Reset | 9 Language | 0 Exit');
  menu();
  for await (const line of rl) {
    const key=line.trim();
    if(key==='0')break;
    if(key==='9')zh=!zh;
    else if(/^[1-8]$/.test(key))emit(keyboard[Number(key)-1]);
    else console.log(zh?'选择菜单中的数字。':'Choose a number from the menu.');
    menu();
  }
}
