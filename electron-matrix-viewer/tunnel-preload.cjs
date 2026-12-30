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
contextBridge.exposeInMainWorld('tunnel',{
 status:()=>ipcRenderer.invoke('kmad:tunnel','status'),
 chooseClient:()=>ipcRenderer.invoke('kmad:tunnel','choose-client'),
 save:(value,start)=>ipcRenderer.invoke('kmad:tunnel',start?'save-start':'save',value),
 autostart:(revision,enabled)=>ipcRenderer.invoke('kmad:tunnel','autostart',{revision,enabled}),
 start:()=>ipcRenderer.invoke('kmad:tunnel','start'),stop:()=>ipcRenderer.invoke('kmad:tunnel','stop'),
 delete:revision=>ipcRenderer.invoke('kmad:tunnel','delete',{revision})
});
