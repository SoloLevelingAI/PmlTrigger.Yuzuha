import { readFileSync, writeFileSync } from 'node:fs';
import { observedDigest } from './evidence.mjs';
const read=(p)=>readFileSync(new URL(p,import.meta.url),'utf8');
const engine=read('./engine.mjs').replace(/^export \{[^\n]+\};\n?$/m,'');
const controller=read('./gui/controller.js');
const digest=observedDigest();
const html=read('./gui/template.html').replace('/*@@ENGINE@@*/',()=>engine)
  .replace('/*@@CONTROLLER@@*/',()=>('const EVIDENCE_DIGEST='+JSON.stringify(digest)+';\n'+controller));
writeFileSync(new URL('./PmlTwin-Simulation-Workbench.html',import.meta.url),html);
