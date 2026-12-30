'use strict';
const fs=require('node:fs'),path=require('node:path');const {decode,exact,str,need}=require('./wire.cjs');
function parseArgs(args){if(args.length===0)return null;need(args.length===2&&args[0]==='--config'&&path.isAbsolute(args[1]),'CONFIG_ERROR');return args[1];}
function validate(v){exact(v,['schemaVersion','port','expectedIdentity']);need(v.schemaVersion===1n&&typeof v.port==='bigint'&&v.port>0n&&v.port<=65535n,'CONFIG_ERROR');const e=v.expectedIdentity;exact(e,['instanceId','definitionSource','components']);need(typeof e.instanceId==='string'&&/^[a-z0-9]+(?:-[a-z0-9]+)*$/.exec(e.instanceId)?.[0]===e.instanceId);str(e.definitionSource,true);exact(e.components,['definitionAdapter','panelValidator']);Object.values(e.components).forEach(x=>str(x,true));return Object.freeze({port:Number(v.port),expectedIdentity:Object.freeze({...e,components:Object.freeze({...e.components})})});}
function load(args){try{
 if(args.length===0)return {state:'ENTRY',python:path.resolve(__dirname,'../../.venv/Scripts/python.exe')};
 if(args[0]==='--entry'||args[0]==='--draft-workspace'){
  const entry=args[0]==='--entry',offset=entry?1:2;
  need(args.length===offset+2&&args[offset]==='--draft-python'&&path.isAbsolute(args[offset+1]),'CONFIG_ERROR');
  if(!entry)need(path.isAbsolute(args[1]),'CONFIG_ERROR');
  return {state:entry?'ENTRY':'DRAFT',python:args[offset+1],...(entry?{}:{root:args[1]})};
 }
 const p=parseArgs(args);const fd=fs.openSync(p,'r');try{const b=Buffer.alloc(65537);const n=fs.readSync(fd,b);need(n<=65536,'CONFIG_ERROR');return {state:'CONFIGURED',config:validate(decode(b.subarray(0,n)))};}finally{fs.closeSync(fd);}}catch{return {state:'CONFIG_ERROR'};}}
module.exports={parseArgs,validate,load};
