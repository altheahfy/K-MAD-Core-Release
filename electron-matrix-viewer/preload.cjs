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
contextBridge.exposeInMainWorld('kmad',Object.freeze({read:(...args)=>{if(args.length)return Promise.reject(new Error('READ_DENIED'));return ipcRenderer.invoke('kmad:read');}}));
const draft=(op,args)=>ipcRenderer.invoke('kmad:draft',op,args);
const project=op=>ipcRenderer.invoke('kmad:project',op,{});
contextBridge.exposeInMainWorld('kmadProject',Object.freeze({
 workList:(operation,query={})=>ipcRenderer.invoke('kmad:project','work-list',{operation,query}),
 outcomeLifecycle:(action,outcomeRef)=>ipcRenderer.invoke('kmad:project','outcome-lifecycle',{action,outcomeRef}),
 workRead:(ref,readPage,view)=>ipcRenderer.invoke('kmad:project','work-read',{ref,...(readPage?{readPage}:{}),...(view===undefined?{}:{view})}),
 workEligibility:(expected,authorization,subjectRef)=>ipcRenderer.invoke('kmad:project','work-eligibility',{expected,authorization,subjectRef}),
 onDecisionProgress:callback=>{if(typeof callback==='function')ipcRenderer.on('kmad:decision-progress',(_event,phase)=>callback(phase));},
 workDecision:(subjectRef,operatorResults=[],view)=>ipcRenderer.invoke('kmad:project','work-decision',
  {subjectRef,operatorResults,...(view?.expected&&view?.authorization?{expected:view.expected,authorization:view.authorization}:{})}),
 preservePreviewChecks:(expected,subjectRef,checks)=>ipcRenderer.invoke('kmad:project','preview-recovery',{expected,subjectRef,checks}),
 currentnessCheck:args=>ipcRenderer.invoke('kmad:project','currentness-check',args),
 progressHistory:args=>ipcRenderer.invoke('kmad:project','progress-history',args),
 progressDetail:args=>ipcRenderer.invoke('kmad:project','progress-detail',args),
 evidenceHistory:args=>ipcRenderer.invoke('kmad:project','evidence-history',args),
 evidencePage:args=>ipcRenderer.invoke('kmad:project','evidence-page',args),
 design:proposalRef=>ipcRenderer.invoke('kmad:project','design',{proposalRef}),
 completion:args=>ipcRenderer.invoke('kmad:project','completion',args),
 implementation:args=>ipcRenderer.invoke('kmad:project','implementation',args),
 implementationRound:args=>ipcRenderer.invoke('kmad:project','implementation-round',args),
 plan:proposalRef=>ipcRenderer.invoke('kmad:project','plan',{proposalRef}),
 assessment:proposalRef=>ipcRenderer.invoke('kmad:project','assessment',{proposalRef}),outcome:proposalRef=>ipcRenderer.invoke('kmad:project','outcome',{proposalRef}),reaffirm:()=>project('reaffirm'),cancelOutcome:()=>project('cancel-outcome'),
 mode:()=>project('mode'),view:()=>project('view'),open:()=>project('open'),save:()=>project('save'),info:()=>project('info'),
 onChanged:callback=>{if(typeof callback==='function')ipcRenderer.on('kmad:project-changed',(_event,notice)=>callback(notice));}
}));
contextBridge.exposeInMainWorld('kmadDraft',Object.freeze({
 mode:()=>draft('mode',{}),snapshot:force=>draft('snapshot',{force}),
 chooseWorkspace:kind=>draft('choose',{kind}),confirmWorkspace:args=>draft('confirm',args),
 cancelWorkspace:generation=>draft('cancel',{generation}),
 newProject:args=>draft('new',args),openProject:args=>draft('open',args),save:args=>draft('save',args),
 connectionInfo:()=>draft('info',{})
}));
