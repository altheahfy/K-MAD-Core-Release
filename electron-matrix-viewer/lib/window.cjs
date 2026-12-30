'use strict';
const {app,BrowserWindow,session,ipcMain,dialog,Menu}=require('electron');
const fs=require('node:fs/promises'),path=require('node:path'),crypto=require('node:crypto');
const transport=require('./transport.cjs');
const {DraftSession}=require('./draft.cjs');
const {ProjectSession}=require('./project.cjs');
const {displayLanguage,registerLanguageWindow}=require('./display-language.cjs');
const DOCUMENT='kmad-app://viewer/index.html';
const CSP="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'none'; font-src 'none'; connect-src 'none'; object-src 'none'; frame-src 'none'; worker-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";
const windows=new Map();let installed=false,preferencesNoticeShown=false;
function frameValid(event,window){try{const f=event.senderFrame,m=window.webContents.mainFrame;return !window.isDestroyed()&&event.sender===window.webContents&&f&&m&&!f.isDestroyed()&&!m.isDestroyed()&&f.processId===m.processId&&f.routingId===m.routingId&&f.url===DOCUMENT&&window.webContents.getURL()===DOCUMENT;}catch{return false;}}
function installIPC(){if(installed)return;installed=true;
 ipcMain.handle('kmad:project',async(event,op,args,...extra)=>{
  const state=windows.get(event.sender.id);
  if(!state||extra.length||!frameValid(event,state.window))throw 'READ_DENIED';
  if(!args||typeof args!=='object'||Array.isArray(args))throw 'READ_DENIED';
  const evidenceFields={'evidence-history':['cursor','expected'],'evidence-page':['expected','readPage','reference'],'progress-history':['authorization','cursor','expected','stage'],'progress-detail':['authorization','expected','readPage','reference','stage'],'currentness-check':['expected']};
  if(op==='work-list')evidenceFields[op]=['operation','query'];
  if(op==='outcome-lifecycle')evidenceFields[op]=['action','outcomeRef'];
  if(op==='work-read'){
   evidenceFields[op]=['ref',...(Object.hasOwn(args,'readPage')?['readPage']:[]),...(Object.hasOwn(args,'view')?['view']:[])].sort();
   if(Object.hasOwn(args,'view')&&args.view!=='snapshot')throw 'READ_DENIED';
  }
  if(op==='work-eligibility')evidenceFields[op]=['authorization','expected','subjectRef'];
  if(op==='work-decision'){
   const contextual=!state.review&&(Object.hasOwn(args,'expected')||Object.hasOwn(args,'authorization'));
   evidenceFields[op]=contextual?['authorization','expected','operatorResults','subjectRef']:['operatorResults','subjectRef'];
  }
  if(op==='preview-recovery')evidenceFields[op]=['checks','expected','subjectRef'];
  if(['progress-history','progress-detail'].includes(op)&&['implementation','completion'].includes(args.stage))evidenceFields[op]=[...evidenceFields[op],'roundId'].sort();
  if(op==='completion')evidenceFields[op]=['bcheckRef','evaluationRef','previewDigest','roundId'];
  if(op==='implementation')evidenceFields[op]=['claimRef','evaluationRef','previewDigest','roundId'];
  if(op==='implementation-round')evidenceFields[op]=['expected','roundId'];
  const fields=evidenceFields[op];
  if(fields){
   if(Object.keys(args).length!==fields.length||!fields.every(key=>Object.hasOwn(args,key)))throw 'READ_DENIED';
  }else if(['assessment','outcome','plan','design'].includes(op)?Object.keys(args).join(',')!=='proposalRef':Object.keys(args).length)throw 'READ_DENIED';
  if(op==='mode')return Boolean(state.project||state.review);
  if(state.review){
   if(op==='view')return state.review;
   const c=state.reviewContext,g=state.generation,frame=event.senderFrame;
   if(!c?.valid()||!['work-read','work-decision','preview-recovery'].includes(op))throw 'READ_DENIED';
   const result=await (op==='work-read'?c.read(args):op==='preview-recovery'?c.preserve(args):c.submit(args));
   if(!c.valid()||g!==state.generation||!frameValid(event,state.window)||frame!==state.window.webContents.mainFrame)throw 'READ_DENIED';return result;
  }
  if(!state.project||!['view','open','save','info','assessment','outcome','plan','design','implementation','completion','implementation-round','reaffirm','cancel-outcome','evidence-history','evidence-page','progress-history','progress-detail','currentness-check','work-read','work-list','work-eligibility','work-decision','outcome-lifecycle','preview-recovery'].includes(op))throw 'READ_DENIED';
  const generation=state.generation,frame=event.senderFrame,ids=[frame.processId,frame.routingId];
  const result=await state.project.action(op,args);
  if(generation!==state.generation||!frameValid(event,state.window)||ids[0]!==state.window.webContents.mainFrame.processId||ids[1]!==state.window.webContents.mainFrame.routingId)throw 'READ_DENIED';
  return result;
 });
 ipcMain.handle('kmad:draft',async(event,op,args,...extra)=>{
  const state=windows.get(event.sender.id);
  if(!state||extra.length||!frameValid(event,state.window))throw 'READ_DENIED';
  if(op==='mode'){if(!args||typeof args!=='object'||Array.isArray(args)||Object.keys(args).length)throw 'READ_DENIED';return Boolean(state.draft);}
  if(!state.draft)throw 'READ_DENIED';
  const generation=state.generation,frame=event.senderFrame,ids=[frame.processId,frame.routingId];
  try{
   const value=await state.draft.action(op,args);
   if(generation!==state.generation||!frameValid(event,state.window)||ids[0]!==state.window.webContents.mainFrame.processId||ids[1]!==state.window.webContents.mainFrame.routingId)throw 'READ_DENIED';
   return {ok:true,value};
  }catch(e){
   if(generation!==state.generation||!frameValid(event,state.window))throw 'READ_DENIED';
   return {ok:false,error:{code:e.code||'DRAFT_FAILED',message:e.message||'DRAFT_FAILED'}};
  }
 });
 ipcMain.handle('kmad:read',async(event,...args)=>{
 const state=windows.get(event.sender.id);if(!state||args.length||!frameValid(event,state.window))throw 'READ_DENIED';
 if(state.project||state.review||state.draft)throw 'READ_DENIED';
 const {window,connection}=state,id=++state.sequence,generation=state.generation,frame=event.senderFrame;const frameId=[frame.processId,frame.routingId];
 const base={requestId:id,observedAt:null,httpStatus:null,body:null,diagnostic:null};
 const metadata={expectedIdentity:connection.config?.expectedIdentity??null,fixtureBanner:state.banner};
 if(connection.state==='UNCONFIGURED')return {...base,kind:'unconfigured',...metadata};
 if(connection.state==='CONFIG_ERROR')return {...base,kind:'failure',diagnostic:'CONFIG_ERROR',...metadata};
 if(state.controller)return {...base,kind:'failure',diagnostic:'BUSY',...metadata};
 const controller=new AbortController();state.controller=controller;
 try{const result=await transport.read(connection.config,controller.signal);if(generation!==state.generation||!frameValid(event,window)||frameId[0]!==window.webContents.mainFrame.processId||frameId[1]!==window.webContents.mainFrame.routingId)throw 'READ_DENIED';return {...base,...result,observedAt:new Date().toISOString(),...metadata};}
 finally{if(state.controller===controller)state.controller=null;}
 });}
async function createWindow(connection,{fixtureBanner=''}={}){
 const language=displayLanguage();
 await language.ready;
 const {displayText}=await import('../renderer/display-text.mjs');
 installIPC();const ses=session.fromPartition('matrix-'+crypto.randomUUID(),{cache:false});
 const assets=new Map([['/index.html',['index.html','text/html']],['/app.js',['app.js','text/javascript']],['/model.js',['model.js','text/javascript']],['/execution-phase.js',['execution-phase.js','text/javascript']],['/completion-phase.js',['completion-phase.js','text/javascript']],['/progress-board.js',['progress-board.js','text/javascript']],['/refresh-scheduler.js',['refresh-scheduler.js','text/javascript']],['/draft-ui.js',['draft-ui.js','text/javascript']],['/project-ui.js',['project-ui.js','text/javascript']],['/scan-evidence.js',['scan-evidence.js','text/javascript']],['/project.css',['project.css','text/css']],['/styles.css',['styles.css','text/css']]]);
 assets.set('/display-text.mjs',['display-text.mjs','text/javascript']);
 ses.protocol.handle('kmad-app',async req=>{try{const u=new URL(req.url),asset=assets.get(u.pathname);if(req.method!=='GET'||u.protocol!=='kmad-app:'||u.host!=='viewer'||u.username||u.password||u.search||u.hash||!asset||req.url!=='kmad-app://viewer'+u.pathname)return new Response('',{status:403});return new Response(await fs.readFile(path.join(__dirname,'../renderer',asset[0])),{headers:{'Content-Type':asset[1]+'; charset=utf-8','Content-Security-Policy':CSP,'X-Content-Type-Options':'nosniff'}});}catch{return new Response('',{status:403});}});
 ses.setPermissionCheckHandler(()=>false);ses.setPermissionRequestHandler((_w,_p,callback)=>callback(false));ses.on('will-download',event=>event.preventDefault());
 const window=new BrowserWindow({width:1280,height:820,minWidth:960,minHeight:640,show:false,title:fixtureBanner||'K-MAD Matrix Viewer',icon:path.join(__dirname,'../assets/icon.ico'),webPreferences:{preload:path.join(__dirname,'../preload.cjs'),session:ses,nodeIntegration:false,nodeIntegrationInWorker:false,nodeIntegrationInSubFrames:false,contextIsolation:true,sandbox:true,webSecurity:true,webviewTag:false,allowRunningInsecureContent:false,experimentalFeatures:false}});
 registerLanguageWindow(window,DOCUMENT);
 const state={window,connection,banner:fixtureBanner,generation:0,sequence:0,controller:null};windows.set(window.webContents.id,state);
 if(connection.state==='PROJECT_REVIEW'){state.review=connection.view;state.reviewContext=connection.reviewContext;}
 if(connection.state==='ENTRY'){
  state.project=new ProjectSession(connection,window,notice=>{if(!window.isDestroyed())window.webContents.send('kmad:project-changed',notice);},async (view,reviewContext)=>{
   const review=await createWindow({state:'PROJECT_REVIEW',view,reviewContext});
   if(view.revisionPreview||view.revisionReview){
    review.setMenu(Menu.buildFromTemplate([{label:'改訂確認',submenu:[{label:'確認を中止',click:()=>review.close()}]}]));
    return review;
   }
   return new Promise(resolve=>{
    let answer=false;
    review.setMenu(Menu.buildFromTemplate([{label:'レビュー',submenu:[
     {label:'内容を確認した・採用確認へ進む',click:()=>{answer=true;review.close();}},
     {label:'中止',click:()=>review.close()}]}]));
    review.on('closed',()=>resolve(answer));
   });
  });
  state.project.displayLanguage=language;
  state.project.languageText=key=>displayText(language.language,key);
  try{await state.project.start();}
  catch(e){state.project.close();window.destroy();await dialog.showMessageBox({type:'error',message:e.code==='PROJECT_WINDOW_IN_USE'?'別のProject windowを使用中です。':'Projectを起動できません。',detail:(e.code||'HOST_START_FAILED')+(['UNSUPPORTED_LAUNCH_CONTEXT','SETUP_REQUIRED'].includes(e.code)?'\nCoreを通常のWindowsショートカットから起動してください。AIのterminal・アプリ内から起動しないでください。分岐した保存先と過去の復旧証拠は変更していません。':'')});throw e;}
  window.on('close',event=>{if(!state.project.allowClose){event.preventDefault();state.project.revisionAbort?.abort();state.project.decisionAbort?.abort();state.project.native('quit');}});
 }
 if(connection.state==='DRAFT')state.draft=new DraftSession(connection,async()=>{
  const r=await dialog.showOpenDialog(window,{title:'Draftの保存場所を選択',properties:['openDirectory','createDirectory'],defaultPath:app.getPath('documents')});
  return r.canceled?null:r.filePaths[0];
 });
 const invalidate=()=>{state.reviewContext?.abort();state.generation++;state.controller?.abort();state.controller=null;state.draft?.invalidate();state.project?.invalidate();};
 const wc=window.webContents;wc.setWindowOpenHandler(()=>({action:'deny'}));wc.on('will-attach-webview',event=>event.preventDefault());wc.on('will-navigate',event=>event.preventDefault());wc.on('will-frame-navigate',event=>event.preventDefault());wc.on('will-redirect',event=>event.preventDefault());wc.on('did-start-navigation',invalidate);
 wc.on('render-process-gone',async()=>{invalidate();if(window.isDestroyed())return;const r=await dialog.showMessageBox(window,{type:'error',message:'画面を再読み込みして再接続',buttons:['再読み込み','閉じる'],cancelId:1});if(window.isDestroyed())return;if(r.response===0)wc.loadURL(DOCUMENT);else window.close();});
 const id=wc.id;window.on('closed',()=>{invalidate();state.draft?.close();state.project?.close();windows.delete(id);});
 if(!state.review){
  const updateMenu=()=>{
   if(window.isDestroyed())return;
   if(state.project?.menu){state.project.installMenu();return;}
   window.setMenu(Menu.buildFromTemplate([
    {label:displayText(language.language,'quit'),submenu:[{role:'quit',label:displayText(language.language,'close')}]},
    language.menuItem(),
   ]));
  };
  updateMenu();
  const unsubscribe=language.subscribe(updateMenu);
  window.once('closed',unsubscribe);
 }
 await window.loadURL(DOCUMENT);window.show();
 if(language.loadFailed&&!preferencesNoticeShown){
  preferencesNoticeShown=true;
  void dialog.showMessageBox(window,{type:'warning',
   message:'表示設定を読み取れません / Could not read display settings',
   detail:'初期表示は日本語です。設定ファイルを確認して言語を選び直してください。\nJapanese is used until you can verify the settings file and select a language.'}).catch(()=>{});
 }
 return window;
}
module.exports={createWindow,frameValid,CSP,DOCUMENT};
