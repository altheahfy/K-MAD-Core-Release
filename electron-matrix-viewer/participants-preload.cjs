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
contextBridge.exposeInMainWorld('participants',Object.freeze({
 read:()=>ipcRenderer.invoke('kmad:participants-candidate','read'),
 candidate:changes=>ipcRenderer.invoke('kmad:participants-candidate','candidate',changes)
}));
