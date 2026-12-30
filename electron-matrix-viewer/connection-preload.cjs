'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('kmadDisplay',Object.freeze({
 displayLanguage:()=>ipcRenderer.invoke('kmad:display-language'),
 onDisplayLanguageChanged(callback){
  if(typeof callback!=='function')throw new TypeError('Callback required');
  const listener=(_event,language)=>callback(language);
  ipcRenderer.on('kmad:display-language-changed',listener);
  return ()=>ipcRenderer.removeListener('kmad:display-language-changed',listener);
 },
}));
const ops=['read','section','diagnostic','resolve','continue','select','environment','note','rename','rotate','revoke','revokeOnly','cleanup','start','stop','save','inspect','remove','secret','copy','copyServe'];
contextBridge.exposeInMainWorld('connectionFlow',Object.freeze(Object.fromEntries([...ops.map(op=>[op,value=>ipcRenderer.invoke('kmad:connection-flow',op,value)]),['onRefresh',callback=>{ipcRenderer.on('kmad:connection-refresh',()=>callback());}]])));
