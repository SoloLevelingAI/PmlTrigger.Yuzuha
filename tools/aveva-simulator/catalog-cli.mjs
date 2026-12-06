import { openSync, fstatSync, closeSync, readFileSync } from 'node:fs';
import { demoCatalog, readCatalog } from './catalog.mjs';
const maxSize=1024*1024;
export function startCatalog(args) {
 const help=args.includes('--help');
 if(help){console.log('Usage: node sim.mjs catalog [--file SNAPSHOT.json] [--list | --item ID] [--json] [--strict]');return 0;}
 let list=false,json=false,strict=false,file,item;
 try{
  for(let i=0;i<args.length;i++){
   switch(args[i]){
    case '--list':list=true;break;
    case '--json':json=true;break;
    case '--strict':strict=true;break;
    case '--file':file=args[++i];if(!file||file.startsWith('--'))throw Error('Provide a snapshot path after --file.');break;
    case '--item':item=args[++i];if(!item||item.startsWith('--'))throw Error('Provide an ID after --item.');break;
    default:throw Error('Unknown option: '+args[i]);
   }
  }
  if(list&&item)throw Error('Choose either --list or --item.');
  let data=demoCatalog;
  if(file){
   const fd=openSync(file,'r');
   try {
    const f=fstatSync(fd);
    if(!f.isFile()||f.size>maxSize)throw Error('Choose a regular snapshot file no larger than 1 MiB.');
    data=JSON.parse(readFileSync(fd,{encoding:'utf8'}).replace(/^\uFEFF/,''));
   } finally {closeSync(fd);}
  }
  const view=readCatalog(data,file?'imported':'synthetic');
  if(list||!item){console.log(json?JSON.stringify({project:view.project,origin:view.origin,items:view.ids}):'Offline catalogue | '+view.project+' ['+view.origin+']\n'+view.ids.join('\n'));return 0;}
  const report=view.lookup(item);
  if(json)console.log(JSON.stringify(report));
  else {
   console.log('PmlTwin / CATALOGUE REFERENCES');
   console.log(`Project  ${report.project}   Source  ${report.origin.toUpperCase()} (no live AVEVA session)`);
   console.log(`Item     ${report.item.id}   ${report.item.type}`);
   console.log('');
   const labelWidth=Math.max(10,...report.references.map(r=>r.kind.length));
   for(const row of report.references) console.log((row.status==='resolved'?'FOUND':'MISSING').padEnd(9)+row.kind.padEnd(labelWidth+2)+row.target);
   console.log(`\n${report.references.length} direct reference(s) · ${report.unresolved} unresolved`);
  }
  return strict&&report.unresolved?3:0;
 }catch(error){console.error('pmltwin catalog: '+error.message);return error.code==='item-not-found'?4:2;}
}
