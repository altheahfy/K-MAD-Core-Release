'use strict';
const path=require('node:path'),{pathToFileURL}=require('node:url');
// Collect a candidate only. This renderer has no publication/confirmation API.
async function collect(parent,snapshot){
 const {BrowserWindow,ipcMain}=require('electron');
 const file=path.join(__dirname,'../renderer/participants.html'),url=pathToFileURL(file).href;
 const window=new BrowserWindow({parent,modal:true,width:920,height:740,show:false,
  webPreferences:{preload:path.join(__dirname,'../participants-preload.cjs'),contextIsolation:true,sandbox:true,nodeIntegration:false,webSecurity:true,partition:'participants-'+require('node:crypto').randomUUID()}});
 require('./display-language.cjs').registerLanguageWindow(window,url);
 window.setMenu?.(null);const wc=window.webContents;
 wc.setWindowOpenHandler(()=>({action:'deny'}));wc.on('will-navigate',e=>e.preventDefault());wc.on('will-attach-webview',e=>e.preventDefault());
 wc.session.setPermissionRequestHandler((_w,_p,cb)=>cb(false));wc.session.setPermissionCheckHandler(()=>false);
 wc.session.on('will-download',e=>e.preventDefault());
 return new Promise((resolve,reject)=>{
  let result=null;
  const handle=(event,op,value)=>{
   if(event.sender!==wc||event.senderFrame!==wc.mainFrame||wc.getURL()!==url)throw Error('READ_DENIED');
   if(op==='read'&&value===undefined)return snapshot;
   if(op==='candidate'&&value&&typeof value==='object'&&!Array.isArray(value)&&
    Object.keys(value).sort().join(',')==='connection,name,nonContribution,sourceRefs'&&
    ['name','connection','nonContribution'].every(k=>typeof value[k]==='string'&&value[k].length<=4000)&&
    value.name.trim()&&value.connection.trim()&&Array.isArray(value.sourceRefs)&&value.sourceRefs.length<=128&&
    value.sourceRefs.every(x=>typeof x==='string'&&x.length<=4000)&&
    (snapshot.intent!=='metadata'||(value.name===snapshot.candidate.name&&value.connection===snapshot.candidate.connection))){result=value;window.close();return true;}
   throw Error('READ_DENIED');
  };
  ipcMain.handle('kmad:participants-candidate',handle);
  window.on('closed',()=>{ipcMain.removeHandler('kmad:participants-candidate');resolve(result);});
  window.loadFile(file).then(()=>window.show(),e=>{window.destroy();reject(e);});
 });
}
module.exports={collect};
