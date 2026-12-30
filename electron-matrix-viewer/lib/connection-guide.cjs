'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),crypto=require('node:crypto');
const GUIDE_ROOT=process.resourcesPath&&require('electron').app?.isPackaged
 ?path.join(process.resourcesPath,'core'):path.resolve(__dirname,'../..');
const GUIDE_PATH=path.join(GUIDE_ROOT,'CONNECT_AI.md');
const ENGLISH_GUIDE_PATH=path.join(GUIDE_ROOT,'CONNECT_AI.en.md');
const RAW_LIMIT=128*1024,TEXT_LIMIT=64*1024,UTF8_LIMIT=80*1024;
const SECTIONS=['capability','connection-summary','local','tunnel','https','verification','recovery','source-setup','assisting'];
const PARENTS=Object.fromEntries([...SECTIONS,'roles','handoff'].map(id=>[id,'index']));
Object.assign(PARENTS,{index:null,'local/registration':'local','https/serve':'https','https/credentials':'https','recovery/stale':'recovery','recovery/transport':'recovery','handoff/new-chat':'handoff'});
function invalid(){throw Object.assign(new Error('Invalid arguments'),{code:'INVALID_INPUT'});}
function sections(text){
 const start='<!-- kmad-index-data:start -->',end='<!-- kmad-index-data:end -->';
 if(text.split(start).length!==2||text.split(end).length!==2)throw Error('index');
 const raw=text.split(start)[1].split(end)[0].trim(),rows=JSON.parse(raw);
 if(!Array.isArray(rows)||rows.length!==Object.keys(PARENTS).length||JSON.stringify(rows)!==raw)throw Error('index');
 const result=new Map(),spans=new Map();
 for(const r of rows){
  if(!r||Object.keys(r).sort().join(',')!=='id,parentId,summary,title'||!Object.hasOwn(PARENTS,r.id)||result.has(r.id)||r.parentId!==PARENTS[r.id]||['title','summary'].some(k=>typeof r[k]!=='string'||!r[k].length||r[k].length>300))throw Error('index');
  const left='<!-- kmad-'+r.id+':start -->',right='<!-- kmad-'+r.id+':end -->';
  if(text.split(left).length!==2||text.split(right).length!==2)throw Error('section');
  const a=text.indexOf(left),b=text.indexOf(right);if(b<=a)throw Error('section');
  result.set(r.id,{...r,text:text.slice(a+left.length,b).trim()});spans.set(r.id,[a,b+right.length]);
 }
 for(const [id,parent] of Object.entries(PARENTS))if(parent&&parent!=='index'){
  const [a,b]=spans.get(id),[pa,pb]=spans.get(parent);if(!(pa<a&&a<b&&b<pb))throw Error('nesting');
  const row=result.get(parent);row.text=row.text.replace(text.slice(a,b),'').trim();
 }
 for(const [id,row] of result){if(!row.text)throw Error('empty');row.children=rows.filter(r=>r.parentId===id).map(({id,title,summary})=>({id,title,summary}));}
 return result;
}
async function readConnectionGuide(args={}){
 if(!args||typeof args!=='object'||Array.isArray(args)||Object.keys(args).some(k=>!['section','expectedContentDigest'].includes(k)))invalid();
 if(Object.keys(args).length&&(typeof args.section!=='string'||!args.section.length||args.section.length>80))invalid();
 if(Object.hasOwn(args,'expectedContentDigest')&&(typeof args.expectedContentDigest!=='string'||!(/^[a-f0-9]{64}$/).test(args.expectedContentDigest)))invalid();
 const prefix=args.section?.startsWith('en/')?'en/':'';
 const topic=args.section?.slice(prefix.length);
 let handle;
 try{
  handle=await fs.open(prefix?ENGLISH_GUIDE_PATH:GUIDE_PATH,'r');
  const buffer=Buffer.alloc(RAW_LIMIT+1);let length=0;
  while(length<buffer.length){const r=await handle.read(buffer,length,buffer.length-length,null);if(!r.bytesRead)break;length+=r.bytesRead;}
  if(length>RAW_LIMIT)throw Error('size');
  const text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(buffer.subarray(0,length)).replace(/^\uFEFF/,'').replace(/\r\n/g,'\n');
  if([...text].length>TEXT_LIMIT||Buffer.byteLength(text,'utf8')>UTF8_LIMIT)throw Error('size');
  let previous=-1;
  for(const name of SECTIONS){
   const start='<!-- kmad-'+name+':start -->',end='<!-- kmad-'+name+':end -->';
   if(text.split(start).length!==2||text.split(end).length!==2)throw Error('section');
   const left=text.indexOf(start),right=text.indexOf(end);
   if(left<=previous||right<=left||!text.slice(left+start.length,right).trim())throw Error('section');
   previous=right+end.length;
  }
  const rows=sections(text),contentDigest=crypto.createHash('sha256').update(text,'utf8').digest('hex');
  if(args.section){
   if(!rows.has(topic))return {ok:false,guideVersion:2,error:{code:'INVALID_INPUT',message:'Unknown connection guide section.'}};
   if(args.expectedContentDigest&&args.expectedContentDigest!==contentDigest)return {ok:false,guideVersion:2,error:{code:'STALE',message:'Connection guide changed; read index again.'},contentDigest,nextSection:prefix+'index'};
   const {id,parentId,title,summary,text,children}=rows.get(topic);
   return {ok:true,guideVersion:2,edition:'core-connection-guide-v2',source:prefix?'CONNECT_AI.en.md':'CONNECT_AI.md',currentness:'installed-file-read',contentDigest,sectionId:prefix+id,parentId:parentId===null?null:prefix+parentId,title,summary,text,children:children.map(child=>({...child,id:prefix+child.id}))};
  }
  return {ok:true,guideVersion:1,edition:'core-connection-guide-v1',source:'CONNECT_AI.md',currentness:'installed-file-read',contentDigest,text};
 }catch{
  throw Object.assign(new Error('Connection guide unavailable; check the installed Core files.'),{code:'CONNECTION_GUIDE_UNAVAILABLE'});
 }finally{if(handle)await handle.close().catch(()=>{});}
}
function selectedSection(language,section){
 return language==='en'?'en/'+section:section;
}
module.exports={readConnectionGuide,selectedSection};
