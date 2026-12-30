'use strict';
class WireError extends Error { constructor(code='INVALID_RESPONSE'){super(code);this.code=code;} }
const need=(ok,code)=>{if(!ok)throw new WireError(code);};
function decode(raw){
 let s;try{s=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(raw);}catch{throw new WireError();}
 need(!s.startsWith('\ufeff'));let i=0,nodes=0;
 const ws=()=>{while(/[\x20\t\r\n]/.test(s[i]||'!'))i++;};
 function string(){const start=i++;while(i<s.length){const c=s[i++];if(c==='"'){try{return JSON.parse(s.slice(start,i));}catch{throw new WireError();}}if(c==='\\')i++;}throw new WireError();}
 function value(depth){need(depth<=256&&++nodes<=500000,'RESPONSE_LIMIT');ws();const c=s[i];
  if(c==='"')return string();
  if(c==='{'||c==='['){i++;ws();const obj=c==='{'?Object.create(null):[];const end=c==='{'?'}':']';if(s[i]===end){i++;return obj;}
   for(;;){ws();if(c==='{'){need(s[i]==='"');const k=string();need(!Object.hasOwn(obj,k));ws();need(s[i++]===':');obj[k]=value(depth+1);}else obj.push(value(depth+1));ws();const sep=s[i++];if(sep===end)return obj;need(sep===',');}
  }
  for(const [token,v] of [['true',true],['false',false],['null',null]])if(s.startsWith(token,i)){i+=token.length;return v;}
  const m=/^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?/.exec(s.slice(i));need(m);i+=m[0].length;
  if(!/[.eE]/.test(m[0]))return BigInt(m[0]);const num=Number(m[0]);need(Number.isFinite(num));return num;
 }
 const result=value(0);ws();need(i===s.length);return result;
}
function exact(v,keys){need(v!==null&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join('|')===[...keys].sort().join('|'),'UNSUPPORTED_RESPONSE');}
const str=(v,nonempty=false)=>need(typeof v==='string'&&(!nonempty||v.length>0));
const integer=v=>need(typeof v==='bigint'&&v>=0n);
function timestamp(v){str(v);const m=/^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.[0-9]{1,6})?(?:Z|[+-]00:00)$/.exec(v);need(m&&m[0]===v,'UNSUPPORTED_TIMESTAMP');const [y,mo,d,h,mi,se]=m.slice(1).map(Number);const days=[31,y%4===0&&(y%100!==0||y%400===0)?29:28,31,30,31,30,31,31,30,31,30,31];need(y>0&&mo>=1&&mo<=12&&d>=1&&d<=days[mo-1]&&h<24&&mi<60&&se<60,'UNSUPPORTED_TIMESTAMP');}
function content(v,depth=0){need(depth<=64,'RESPONSE_LIMIT');need(v&&typeof v==='object');const k=v.kind;
 if(k==='null'){exact(v,['kind']);return;}
 if(['bool','int','float','string'].includes(k)){exact(v,['kind','value']);if(k==='bool')need(typeof v.value==='boolean');if(k==='string')str(v.value);if(k==='int')need(typeof v.value==='string'&&/^-?(?:0|[1-9][0-9]*)$/.exec(v.value)?.[0]===v.value);if(k==='float')need(typeof v.value==='number'&&Number.isFinite(v.value));return;}
 if(k==='list'||k==='tuple'){exact(v,['kind','items']);need(Array.isArray(v.items));v.items.forEach(x=>content(x,depth+1));return;}
 need(k==='dict'||k==='dataclass');exact(v,k==='dict'?['kind','entries']:['kind','type','fields']);if(k==='dataclass')str(v.type,true);const a=k==='dict'?v.entries:v.fields;need(Array.isArray(a));const seen=new Set();for(const pair of a){need(Array.isArray(pair)&&pair.length===2);str(pair[0]);need(!seen.has(pair[0]));seen.add(pair[0]);content(pair[1],depth+1);}
}
function identity(v,expected){exact(v,['schemaVersion','instanceId','definitionSource','components','establishedAt','actor']);need(v.schemaVersion===1n);need(typeof v.instanceId==='string'&&/^[a-z0-9]+(?:-[a-z0-9]+)*$/.exec(v.instanceId)?.[0]===v.instanceId);str(v.definitionSource,true);str(v.actor,true);timestamp(v.establishedAt);exact(v.components,['definitionAdapter','panelValidator']);for(const k of Object.keys(v.components))str(v.components[k],true);need(v.instanceId===expected.instanceId&&v.definitionSource===expected.definitionSource&&Object.keys(v.components).every(k=>v.components[k]===expected.components[k]),'INSTANCE_MISMATCH');}
function record(v){exact(v,['status','gap','reason','revision','actor','updatedAt']);need(['achieved','gap','unassessed'].includes(v.status));str(v.gap,v.status==='gap');str(v.reason,v.status!=='unassessed');integer(v.revision);str(v.actor,true);timestamp(v.updatedAt);}
function validate(v,status,expected){
 exact(v,['schemaVersion','currentness','identity','definition','assessment','binding','error']);need(v.schemaVersion===1n,'UNSUPPORTED_RESPONSE');
 if(status===500||status===503){need(v.currentness==='ERROR'&&['identity','definition','assessment','binding'].every(k=>v[k]===null));exact(v.error,['code','message']);str(v.error.message);need((status===500?['INTERNAL_ERROR']:['INSTANCE_INVALID','UNSUPPORTED_SCHEMA','INPUT_UNAVAILABLE','INVALID_STATE','INVALID_DEFINITION','UNSUPPORTED_CONTENT','UNSTABLE_INPUT']).includes(v.error.code));return project(v);}
 need(status===200||status===409);identity(v.identity,expected);const d=v.definition,a=v.assessment,b=v.binding;
 exact(d,['definitionDigest','elements','processes','cells']);str(d.definitionDigest,true);
 function axis(items){need(Array.isArray(items)&&items.length>0);const ids=new Set();for(const x of items){exact(x,['id','name']);str(x.id,true);str(x.name);need(!ids.has(x.id));ids.add(x.id);}return ids;}
 const es=axis(d.elements),ps=axis(d.processes);need(es.size<=200&&ps.size<=200&&es.size*ps.size<=40000,'DISPLAY_LIMIT');need(Array.isArray(d.cells)&&d.cells.length>0);need(d.cells.length<=10000,'DISPLAY_LIMIT');const keys=new Set();
 for(const c of d.cells){exact(c,['key','elementId','processId','title','content']);need(es.has(c.elementId)&&ps.has(c.processId)&&c.key===c.elementId+'×'+c.processId&&!keys.has(c.key));keys.add(c.key);str(c.title);content(c.content);}
 exact(a,['schemaVersion','boundDefinitionDigest','bindingRevision','lastDefinitionReview','cells']);need(a.schemaVersion===1n);str(a.boundDefinitionDigest,true);integer(a.bindingRevision);need(a.cells!==null&&typeof a.cells==='object'&&!Array.isArray(a.cells));for(const [key,r] of Object.entries(a.cells)){str(key,true);record(r);}
 if(a.bindingRevision===0n)need(a.lastDefinitionReview===null);else{const r=a.lastDefinitionReview;exact(r,['fromDigest','toDigest','actor','updatedAt','reason']);for(const k of ['fromDigest','toDigest','actor','reason'])str(r[k],true);timestamp(r.updatedAt);need(r.toDigest===a.boundDefinitionDigest);}
 exact(b,['mismatch','definitionDigest','boundDefinitionDigest','bindingRevision']);need(b.definitionDigest===d.definitionDigest&&b.boundDefinitionDigest===a.boundDefinitionDigest&&b.bindingRevision===a.bindingRevision);
 const same=keys.size===Object.keys(a.cells).length&&[...keys].every(k=>Object.hasOwn(a.cells,k));const digestSame=d.definitionDigest===a.boundDefinitionDigest;
 const mismatch=!same?'DEFINITION_SHAPE_MIGRATION_REQUIRED':!digestSame?'DEFINITION_REVIEW_REQUIRED':null;
 if(mismatch===null)need(status===200&&v.currentness==='CURRENT'&&b.mismatch==='none'&&v.error===null);else{need(status===409&&v.currentness==='NON_CURRENT'&&b.mismatch===mismatch);exact(v.error,['code','message']);need(v.error.code===mismatch);str(v.error.message);}
 return project(v);
}
function project(v){if(typeof v==='bigint')return {integerDecimal:v.toString()};if(Array.isArray(v))return v.map(project);if(v&&typeof v==='object'){const out=Object.create(null);for(const [k,x] of Object.entries(v))out[k]=project(x);return out;}return v;}
module.exports={decode,validate,exact,str,timestamp,content,need,WireError};
