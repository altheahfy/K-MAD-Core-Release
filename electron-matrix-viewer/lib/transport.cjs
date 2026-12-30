'use strict';
const http=require('node:http');const {decode,validate,WireError}=require('./wire.cjs');
function read(config,signal){return new Promise((resolve)=>{
 let done=false,req,res,timer;const finish=(body,code,status=null)=>{if(done)return;done=true;clearTimeout(timer);signal?.removeEventListener('abort',abort);req?.destroy();resolve(code?{kind:'failure',httpStatus:status,body:null,diagnostic:code}:{kind:'cognition',httpStatus:status,body,diagnostic:null});};
 const abort=()=>finish(null,'CANCELLED');if(signal?.aborted){abort();return;}signal?.addEventListener('abort',abort,{once:true});timer=setTimeout(()=>finish(null,'TIMEOUT'),10000);
 req=http.request({host:'127.0.0.1',port:config.port,path:'/v1/cognition',method:'GET',agent:false,maxHeaderSize:16384,headers:{Host:`127.0.0.1:${config.port}`,Accept:'application/json','Accept-Encoding':'identity'}},r=>{
  res=r;const status=r.statusCode;if(status>=300&&status<400&&status!==409){finish(null,'REDIRECT_REFUSED',status);return;}if(![200,409,500,503].includes(status)){finish(null,'HTTP_ERROR',status);return;}
  const headers=Object.create(null);for(let i=0;i<r.rawHeaders.length;i+=2){const k=r.rawHeaders[i].toLowerCase();(headers[k]??=[]).push(r.rawHeaders[i+1]);}
  if(headers['content-type']?.length!==1||!/^application\/json(?:\s*;\s*charset\s*=\s*(?:utf-8|"utf-8"))?\s*$/i.test(headers['content-type'][0])||headers['content-length']?.length>1||(headers['content-length']&&!/^[0-9]+$/.test(headers['content-length'][0]))||(headers['content-encoding']&&(headers['content-encoding'].length!==1||headers['content-encoding'][0].toLowerCase()!=='identity'))){finish(null,'INVALID_RESPONSE',status);return;}
  const chunks=[];let size=0;r.on('data',chunk=>{size+=chunk.length;if(size>16*1024*1024)finish(null,'RESPONSE_LIMIT',status);else chunks.push(chunk);});
  r.on('aborted',()=>finish(null,'INVALID_RESPONSE',status));r.on('error',()=>finish(null,'INVALID_RESPONSE',status));r.on('end',()=>{if(done)return;if(!r.complete||(headers['content-length']&&BigInt(headers['content-length'][0])!==BigInt(size))){finish(null,'INVALID_RESPONSE',status);return;}try{finish(validate(decode(Buffer.concat(chunks)),status,config.expectedIdentity),null,status);}catch(e){finish(null,e instanceof WireError?e.code:'INVALID_RESPONSE',status);}});
 });req.setTimeout(5000,()=>finish(null,'TIMEOUT'));req.on('error',error=>finish(null,error.code?.startsWith('HPE_')?'INVALID_RESPONSE':'UNREACHABLE'));req.end();
 });}
module.exports={read};
