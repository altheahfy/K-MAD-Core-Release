'use strict';
// Main-only Draft transport/session. No shell, HTTP, canonical config or discovery.
const fs=require('node:fs/promises'),path=require('node:path'),{spawn}=require('node:child_process');
const ROOT=path.resolve(__dirname,'../..'),BRIDGE=path.join(ROOT,'kmad_core/draft_bridge.py');
const LIMIT=4*1024*1024;
function fault(code,message=code){return Object.assign(new Error(message),{code});}
function exact(v,keys){if(!v||typeof v!=='object'||Array.isArray(v)||Object.keys(v).sort().join()!==[...keys].sort().join())throw fault('INVALID_INPUT');}
function expected(s,project=false){const p=s.selected;return {workspaceId:s.workspaceId,workspaceRevision:s.workspaceRevision,selectionEpoch:s.selectionEpoch,projectId:project?p?.projectId??null:null,projectRevision:project?p?.workingRevision??null:null};}
function bridge(python,root,operation,args,write=false){
 return new Promise((resolve,reject)=>{
  const input=JSON.stringify({operation,arguments:args});
  if(Buffer.byteLength(input)>LIMIT)return reject(fault('SIZE_LIMIT'));
  const child=spawn(python,['-I',BRIDGE,'--draft-workspace',root,...(write?['--allow-draft-writes']:[])],{shell:false,windowsHide:true,stdio:['pipe','pipe','pipe'],cwd:ROOT});
  let chunks=[],size=0,errSize=0,done=false;
  const fail=code=>{if(done)return;done=true;clearTimeout(timer);child.kill();reject(fault(write?'COMMIT_UNKNOWN':code));};
  const timer=setTimeout(()=>fail('BRIDGE_TIMEOUT'),10000);
  child.on('error',()=>fail('BRIDGE_START_FAILED'));
  child.stdin.on('error',()=>fail('BRIDGE_INPUT_FAILED'));
  child.stdout.on('data',b=>{size+=b.length;if(size>LIMIT)return fail('SIZE_LIMIT');chunks.push(b);});
  child.stderr.on('data',b=>{errSize+=b.length;if(errSize>8192)fail('SIZE_LIMIT');});
  child.on('close',code=>{
   if(done)return;done=true;clearTimeout(timer);
   let v;
   try{
    if(code!==0)throw fault(write?'COMMIT_UNKNOWN':'BRIDGE_FAILED');
    v=JSON.parse(Buffer.concat(chunks).toString('utf8'));
    exact(v,['protocolVersion','result']);
    if(v.protocolVersion!==1||typeof v.result?.ok!=='boolean')throw fault('BRIDGE_PROTOCOL');
    if(!v.result.ok&&(typeof v.result.error?.code!=='string'||typeof v.result.error?.message!=='string'))throw fault('BRIDGE_PROTOCOL');
   }catch(e){reject(fault(write?'COMMIT_UNKNOWN':e.code||'BRIDGE_PROTOCOL'));return;}
   if(!v.result.ok){reject(fault(v.result.error.code,v.result.error.message));return;}
   resolve(v.result);
  });
  child.stdin.end(input);
 });
}
class DraftSession{
 constructor(connection,choose,runner=bridge){
  this.python=connection.python;this.root=connection.root??null;this.identity=null;
  this.choose=choose;this.run=runner;this.generation=0;this.busy=false;this.candidate=null;
  this.cache=null;this.stamp=null;this.checked=0;this.pending=false;this.alive=true;
 }
 invalidate(){this.generation++;this.candidate=null;this.cache=null;this.stamp=null;}
 close(){this.alive=false;this.invalidate();}
 async stampNow(){try{const s=await fs.stat(path.join(this.root,'workspace.json'));return `${s.size}:${s.mtimeMs}`;}catch{return null;}}
 async call(op,args,root=this.root,write=false){return this.run(this.python,root,op,args,write);}
 view(){return {mode:this.root?'DRAFT':'ENTRY',root:this.root,generation:this.generation,
  candidate:this.candidate?{kind:this.candidate.kind,generation:this.generation,root:this.candidate.root,projects:this.candidate.list.projects}:null,
  snapshot:this.cache,pending:this.pending,observedAt:this.checked?new Date(this.checked).toISOString():null};}
 async snapshot(force){
  const generation=this.generation;
  if(!this.root)return this.view();
  const before=await this.stampNow();
  if(!force&&!this.pending&&this.cache&&before!==null&&before===this.stamp&&Date.now()-this.checked<30000)return this.view();
  const s=await this.call('snapshot',{workspaceId:this.identity});
  if(!this.alive||generation!==this.generation)throw fault('STALE');
  if(this.identity!==null&&s.workspaceId!==this.identity)throw fault('WORKSPACE_MISMATCH');
  if(s.workspaceId!==null)this.identity=s.workspaceId;
  const after=await this.stampNow();
  if(!this.alive||generation!==this.generation)throw fault('STALE');
  this.stamp=before===after?after:null;
  this.cache=s;this.checked=Date.now();this.pending=false;
  return this.view();
 }
 async action(op,args){
  if(this.busy)throw fault('BUSY');
  this.busy=true;const generation=this.generation;
  try{
   let result;
   if(op==='snapshot'){exact(args,['force']);if(typeof args.force!=='boolean')throw fault('INVALID_INPUT');result=await this.snapshot(args.force);}
   else if(op==='choose'){
    exact(args,['kind']);if(!['new','open'].includes(args.kind))throw fault('INVALID_INPUT');
    this.candidate=null;const selected=await this.choose();
    if(!this.alive||generation!==this.generation)throw fault('STALE');
    if(!selected)return this.view();
    const list=await this.call('list',{},selected);
    if(!this.alive||generation!==this.generation)throw fault('STALE');
    if(args.kind==='new'&&list.workspaceId!==null)throw fault('INVALID_INPUT','既存原稿を上書きしません。空folderを選んでください。');
    if(args.kind==='open'&&list.workspaceId===null)throw fault('NOT_FOUND','保存済みworkspaceを選んでください。');
    this.candidate={root:selected,kind:args.kind,list};result=this.view();
   }else if(op==='cancel'){
    exact(args,['generation']);if(args.generation!==this.generation)throw fault('STALE');
    this.candidate=null;result=this.view();
   }else if(op==='confirm'){
    if(!this.candidate||args?.generation!==this.generation)throw fault('STALE');
    const c=this.candidate;exact(args,c.kind==='new'?['generation','name']:['generation','projectId']);
    try{
     const request=c.kind==='new'?{expected:expected(c.list),name:args.name}:{expected:expected(c.list),projectId:args.projectId};
     await this.call(c.kind,request,c.root,true);
    }catch(e){
     if(e.code==='COMMIT_UNKNOWN'){this.root=c.root;this.identity=c.list.workspaceId;this.cache=null;this.pending=true;this.candidate=null;}
     throw e;
    }
    this.root=c.root;this.identity=c.list.workspaceId;this.cache=null;this.candidate=null;this.stamp=null;
    result=await this.snapshot(true);
   }else if(['new','open','save'].includes(op)){
    if(!this.root||!this.cache||this.pending)throw fault('NOT_SELECTED');
    exact(args,op==='new'?['expected','name']:op==='open'?['expected','projectId']:['expected']);
    try{await this.call(op,args,this.root,true);}
    catch(e){if(e.code==='COMMIT_UNKNOWN'){this.cache=null;this.pending=true;}throw e;}
    result=await this.snapshot(true);
   }else if(op==='info'){
    exact(args,[]);if(!this.root)throw fault('NOT_SELECTED');
    const a=['-I',BRIDGE,'--mcp-stdio','--draft-workspace',this.root];
    result={workspaceId:this.identity,root:this.root,readOnly:{command:this.python,args:a},editable:{command:this.python,args:[...a,'--allow-draft-writes']}};
   }else throw fault('INVALID_INPUT');
   if(!this.alive||generation!==this.generation)throw fault('STALE');
   if(['choose','cancel','confirm','new','open'].includes(op)){
    this.generation++;if(result?.mode)result=this.view();
   }
   return result;
  }catch(e){
   if(!this.alive||generation!==this.generation){this.candidate=null;this.cache=null;this.stamp=null;}
   if(op==='snapshot'){this.cache=null;this.stamp=null;}
   throw e;
  }finally{this.busy=false;}
 }
}
module.exports={DraftSession,bridge,expected,ROOT};
