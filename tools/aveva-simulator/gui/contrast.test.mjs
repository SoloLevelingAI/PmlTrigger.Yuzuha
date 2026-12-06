import assert from 'node:assert/strict';
function lum(hex) {
 const [r,g,b]=hex.match(/../g).map(s=>parseInt(s,16)/255).map(v=>v<=0.04045?v/12.92:((v+0.055)/1.055)**2.4);
 return 0.2126*r+0.7152*g+0.0722*b;
}
for(const [name,fg,bg] of [
 ['body','192a35','f7f8f3'],['muted','4d6573','ffffff'],['primary','ffffff','29576f'],
 ['normal badge','29576f','e7f0f4'],['missing badge','84501c','faecd7'],['found badge','29614f','e6f1e7']
]){
 const [a,b]=[lum(fg),lum(bg)].sort((a,b)=>b-a);
 const ratio=(a+0.05)/(b+0.05);
 assert(ratio>=4.5,name+' below 4.5:1');
 console.log(name.padEnd(16)+ratio.toFixed(2)+':1');
}
