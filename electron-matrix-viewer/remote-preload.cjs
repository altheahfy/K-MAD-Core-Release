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
contextBridge.exposeInMainWorld('remoteBinding',Object.freeze({
 read:()=>ipcRenderer.invoke('kmad:remote','read'),
 save:value=>ipcRenderer.invoke('kmad:remote','save',value),
 start:()=>ipcRenderer.invoke('kmad:remote','start'),stop:()=>ipcRenderer.invoke('kmad:remote','stop'),
 remove:value=>ipcRenderer.invoke('kmad:remote','remove',value),inspect:bindingId=>ipcRenderer.invoke('kmad:remote','inspect',{bindingId}),
 connection:bindingId=>ipcRenderer.invoke('kmad:remote','connection',{bindingId}),
 copyServe:bindingId=>ipcRenderer.invoke('kmad:remote','copyServe',{bindingId})
}));
