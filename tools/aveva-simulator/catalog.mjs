/* Neutral read-only exchange format. This is not an AVEVA export format. */
const maxItems=2000,maxRefs=120,maxId=96;
const issue=(code,detail='')=>Object.assign(new Error(code+(detail?': '+detail:'')),{code});
const clean=(s,max=160)=>typeof s==='string'&&s.length>0&&s.length<=max&&!/[\p{Cc}]/u.test(s);
const idOK=s=>clean(s,maxId)&&s.trim()===s&&s.startsWith('/');
export const demoCatalog = {
 schema:'pmltwin.catalog/1', project:'DEMO', items:[
  {id:'/DEMO/PIPE-ELBOW-080',type:'Catalogue item',refs:[
    {kind:'Geometry',target:'/DEMO/ELBOW-GEOMETRY-080'},
    {kind:'Dimensions',target:'/DEMO/ELBOW-DIMENSIONS-080'},
    {kind:'Material',target:'/DEMO/CS-MATERIAL'}]},
  {id:'/DEMO/ELBOW-GEOMETRY-080',type:'Geometry set',refs:[]},
  {id:'/DEMO/ELBOW-DIMENSIONS-080',type:'Dimension set',refs:[]}
 ]
};
export function readCatalog(data, origin='imported') {
 if(!data||data.schema!=='pmltwin.catalog/1'||!clean(data.project)||!Array.isArray(data.items)||data.items.length>maxItems)throw issue('invalid-catalog');
 const byId=new Map();
 for(const item of data.items){
  if(!idOK(item?.id)||!clean(item.type)||!Array.isArray(item.refs)||item.refs.length>maxRefs)throw issue('invalid-item');
  if(byId.has(item.id))throw issue('duplicate-item',item.id);
  const seen=new Set();
  const refs=item.refs.map(ref=>{
   if(!clean(ref?.kind,64)||!idOK(ref.target)) throw issue('invalid-reference',item.id);
   const key=JSON.stringify([ref.kind,ref.target]);
   if(seen.has(key))throw issue('duplicate-reference',item.id);
   seen.add(key);
   return {kind:ref.kind,target:ref.target};
  });
  byId.set(item.id,{id:item.id,type:item.type,refs});
 }
 function lookup(id){
  const item=byId.get(id);
  if(!item)throw issue('item-not-found',String(id).slice(0,maxId));
  const references=item.refs.map(r=>({...r,status:byId.has(r.target)?'resolved':'unresolved',type:byId.get(r.target)?.type??null}));
  return {schema:'pmltwin.catalog-receipt/1',origin,runtimeVerified:false,project:data.project,
   item:{id:item.id,type:item.type},references,unresolved:references.filter(r=>r.status==='unresolved').length};
 }
 return {project:data.project,origin,ids:[...byId.keys()].sort(),lookup};
}
