'use strict';
const path=require('node:path'),{pathToFileURL}=require('node:url');
function valid(event,w,url){return !w.isDestroyed()&&event.sender===w.webContents&&event.senderFrame===w.webContents.mainFrame&&w.webContents.getURL()===url;}
function candidate(value){return value&&Object.keys(value).sort().join(',')==='autoStart,clientPath,key,revision,tunnelId'&&
 Number.isSafeInteger(value.revision)&&value.revision>=0&&typeof value.autoStart==='boolean'&&
 typeof value.clientPath==='string'&&value.clientPath.length<=32760&&typeof value.tunnelId==='string'&&value.tunnelId.length<=135&&
 typeof value.key==='string'&&value.key.length<=8192;}
async function open(parent,call){
 const {BrowserWindow,ipcMain,dialog}=require('electron');
 const file=path.join(__dirname,'../renderer/tunnel.html'),url=pathToFileURL(file).href;
 const w=new BrowserWindow({parent,modal:true,width:760,height:730,show:false,
  webPreferences:{preload:path.join(__dirname,'../tunnel-preload.cjs'),contextIsolation:true,sandbox:true,nodeIntegration:false,webSecurity:true,partition:'tunnel-'+require('node:crypto').randomUUID()}});
 const wc=w.webContents;let pending=false;
 wc.setWindowOpenHandler(()=>({action:'deny'}));wc.on('will-navigate',e=>e.preventDefault());wc.on('will-attach-webview',e=>e.preventDefault());
 wc.session.setPermissionRequestHandler((_w,_p,cb)=>cb(false));wc.session.setPermissionCheckHandler(()=>false);wc.session.on('will-download',e=>e.preventDefault());
 const {displayLanguage,registerLanguageWindow}=require('./display-language.cjs');
 registerLanguageWindow(w,url);
 ipcMain.handle('kmad:tunnel',async(event,op,value)=>{
  if(!valid(event,w,url)||pending)throw Error('READ_DENIED');
  pending=true;
  try{
   if(op==='choose-client'&&value===undefined){
    const english=displayLanguage().language==='en';
    const r=await dialog.showOpenDialog(w,{title:english?'Select the verified tunnel-client.exe':'検証済みtunnel-client.exeを選択',properties:['openFile'],filters:[{name:'Tunnel client',extensions:['exe']}]});
    return r.canceled?null:r.filePaths[0];
   }
   if(['save','save-start'].includes(op)&&candidate(value)){
    const result=await call('tunnel-save',value);
    if(!result.ok||op==='save')return result;
    return await call('tunnel-start');
   }
   if(op==='autostart'&&value&&Object.keys(value).sort().join(',')==='enabled,revision'&&Number.isSafeInteger(value.revision)&&value.revision>=0&&typeof value.enabled==='boolean')return await call('tunnel-autostart',value);
   if(op==='delete'&&value&&Object.keys(value).join(',')==='revision'&&Number.isSafeInteger(value.revision)&&value.revision>=0){
    const english=displayLanguage().language==='en';
    const r=await dialog.showMessageBox(w,{type:'warning',
     message:english?'Stop the Tunnel and delete the saved key?':'Tunnelを停止し、保存したキーを削除しますか？',
     detail:english?'Automatic startup will also be turned off. Manage provider key and Core participant revocation separately.':'連動起動もOFFにします。provider側のキー失効やCore参加者の失効とは別です。',
     buttons:english?['Delete saved key','Cancel deletion']:['削除','中止'],defaultId:1,cancelId:1});
    return r.response===0?await call('tunnel-delete',value):await call('tunnel-settings');
   }
   if(['status','start','stop'].includes(op)&&value===undefined)return await call(
    op==='status'?'tunnel-settings':'tunnel-'+op,undefined,{background:op==='status',urgent:op==='stop'});
   throw Error('READ_DENIED');
  }finally{pending=false;}
 });
 return new Promise((resolve,reject)=>{
  w.on('closed',()=>{ipcMain.removeHandler('kmad:tunnel');resolve();});
  w.loadFile(file).then(()=>w.show(),e=>{w.destroy();reject(e);});
 });
}
module.exports={open,valid,candidate};
