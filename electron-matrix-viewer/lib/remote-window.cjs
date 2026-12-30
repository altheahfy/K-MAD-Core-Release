'use strict';
const path=require('node:path'),{pathToFileURL}=require('node:url');
const exact=(v,keys)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===[...keys].sort().join(',');
const revision=v=>Number.isSafeInteger(v)&&v>=0;
const id=v=>typeof v==='string'&&/^[a-f0-9-]{36}$/.test(v);
const fail=code=>Object.assign(Error(code),{code});
const check=r=>{if(!r?.ok)throw fail(r?.error?.code||'REMOTE_ERROR');return r;};
function boundCall(s){const host=s.host,child=host.child;return async(op,args,options)=>{const valid=()=>{if(s.host!==host||host.child!==child||host.dead||s.alive===false)throw fail('HOST_CHANGED');};valid();const result=await host.call(op,args,options);valid();return result;};}
const endpoint=b=>'https://'+b.host+b.path;
function valid(event,w,url){return !w.isDestroyed()&&event.sender===w.webContents&&event.senderFrame===w.webContents.mainFrame&&w.webContents.getURL()===url;}
function input(op,v){
 if(['read','start','stop'].includes(op))return v===undefined;
 if(op==='save')return exact(v,['participantId','hostname','header','expectedRevision'])&&id(v.participantId)&&typeof v.hostname==='string'&&v.hostname.length<=253&&v.header==='bearer'&&revision(v.expectedRevision);
 if(op==='remove')return exact(v,['bindingId','expectedRevision'])&&id(v.bindingId)&&revision(v.expectedRevision);
 if(['inspect','connection','copyServe'].includes(op))return exact(v,['bindingId'])&&id(v.bindingId);
 return false;
}
function runtime(r){
 check(r);if(typeof r.running!=='boolean'||typeof r.stopping!=='boolean'||!Number.isSafeInteger(r.activeWorkers)||r.activeWorkers<0)throw fail('REMOTE_STATE_UNAVAILABLE');return r;
}
function state(r){
 runtime(r);if(r.settingsAvailable===false||!Array.isArray(r.bindings)||!revision(r.revision))throw fail('REMOTE_STATE_UNAVAILABLE');return r;
}
const guard=view=>({expectedRemoteRevision:view.remote.revision,expectedRegistryRevision:view.registry.revision,expectedRuntimeRevision:view.remote.runtimeRevision});
function sameView(a,b){if(a.registry.revision!==b.registry.revision||a.registry.installationId!==b.registry.installationId||a.remote.revision!==b.remote.revision||a.remote.runtimeRevision!==b.remote.runtimeRevision)throw fail('STALE');}
function preference(r,language='ja'){
 if(language==='en'){
  if(r?.manualOnly){
   const saved=r.settingsAvailable===false?'Unavailable':r.restoreState?'Restore enabled':r.autoStart?'Auto-start enabled':'Disabled';
   return 'Development Core starts HTTPS manually. Saved startup preference (not applied): '+saved;
  }
  if(r?.settingsAvailable===false)return 'Saved HTTPS preferences are unavailable.';
  if(r?.restoreState)return 'Restore HTTPS state: Enabled (next startup: '+(r.desiredRunning?'running':'stopped')+')';
  return r?.autoStart?'Legacy setting: Start HTTPS every time Core starts':'Restore HTTPS state: Disabled';
 }
 if(r?.manualOnly){
  const saved=r.settingsAvailable===false?'確認不可':r.restoreState?'状態復元が有効':r.autoStart?'自動起動が有効':'無効';
  return '開発版のHTTPSは手動起動のみ。保存設定（起動時は適用しません）：'+saved;
 }
 return r?.settingsAvailable===false?'HTTPSの保存設定を取得できません':r?.restoreState?'HTTPS状態復元：有効（次回は'+(r.desiredRunning?'起動':'停止')+'）':r?.autoStart?'旧設定：Core起動時にHTTPSを毎回起動':'HTTPS状態復元：無効';}
const stopped=r=>!r.running&&!r.stopping&&r.activeWorkers===0;
async function selected(call,ctx){
 const p=check(await call('participants')).participants[ctx.participantId];
 if(!p||p.role!==ctx.role||p.status!==ctx.status||p.authorizationRevision!==ctx.authorizationRevision)throw fail('AUTH_STALE');return p;
}
function bound(r,ctx,bindingId){
 const bs=r.bindings.filter(b=>b.participantId===ctx.participantId);
 const b=bs.find(b=>b.bindingId===(bindingId||ctx.bindingId))||(!bindingId&&!ctx.bindingId&&bs.length===1?bs[0]:null);
 if(!b)throw fail('UNKNOWN_BINDING');return b;
}
const roleNames={strategy:'戦略担当',author:'作者担当',reviewer:'レビュー担当'};
const roleNamesEn={strategy:'Strategy',author:'Author',reviewer:'Reviewer'};
const settingStatus={
 matching:['登録情報と一致','Matches the registration'],
 unknown:['対象情報が一致しません','Participant information does not match'],
 revoked:['解除済み担当の設定が残っています','Settings remain for a revoked participant'],
 stale:['役割・資格情報が一致しません','Role or credential does not match'],
};
const clean=v=>String(v??'').replace(/[\x00-\x1f\x7f]/g,' ');
const settingsNote='この一覧は保存された設定です。現在使っている接続方式や、AIとの接続成功を示すものではありません。';
function registry(r){
 check(r);if(!revision(r.revision)||!id(r.installationId)||!r.participants||typeof r.participants!=='object'||Array.isArray(r.participants))throw fail('REMOTE_STATE_UNAVAILABLE');
 for(const p of Object.values(r.participants))if(!p||!roleNames[p.role]||!['active','revoked'].includes(p.status)||!revision(p.credentialRevision)||typeof p.name!=='string')throw fail('REMOTE_STATE_UNAVAILABLE');
 return r;
}
function suffix(value,values){let n=8;while(n<value.length&&values.some(x=>x!==value&&x.slice(-n)===value.slice(-n)))n++;return value.slice(-n);}
function settingsSummary(reg,r,language='ja'){
 registry(reg);state(r);const ps=reg.participants,ids=[...new Set(r.bindings.map(b=>b.participantId))];
 const english=language==='en';
 const rows=r.bindings.map(b=>{
  const p=ps[b.participantId];let kind='matching';
  if(!p||b.installationId!==reg.installationId)kind='unknown';
  else if(p.status==='revoked')kind='revoked';
  else if(p.role!==b.expectedRole||p.credentialRevision!==b.credentialRevision)kind='stale';
  const role=p?.role||b.expectedRole;
  const name=clean(p?.name||(english?'Unknown participant':'担当情報不明'));
  const shortId=suffix(b.participantId,ids);
  const multiple=r.bindings.filter(x=>x.participantId===b.participantId).length>1;
  const label=(english?name+' ('+(roleNamesEn[role]||'Unknown role')+', '+shortId+')':
   name+'（'+(roleNames[role]||'役割不明')+'・'+shortId+'）')+
   (multiple?(english?' / Binding ':' / 設定 ')+suffix(b.bindingId,r.bindings.map(x=>x.bindingId)):'');
  return {participantId:b.participantId,bindingId:b.bindingId,name,kind,status:settingStatus[kind][english?1:0],label};
 });
 return {rows,known:rows.every(x=>x.kind!=='unknown'),text:rows.map(x=>x.label+' — '+x.status).join('\n')||
  (english?'There are no saved HTTPS endpoints.':'保存されたHTTPS接続先はありません。')};
}
async function snapshot(call,expectedRevision,drainProgress){
 const first=registry(await call('participants')),r=state(await call('remote-settings'));
 const last=registry(await call('participants')),now=state(await call('remote-settings'));
 if(first.revision!==last.revision||first.installationId!==last.installationId||r.revision!==now.revision||(drainProgress?!drainProgress(r,now):r.runtimeRevision!==now.runtimeRevision)||
  (expectedRevision!==undefined&&r.revision!==expectedRevision))throw fail('STALE');
 return {registry:last,remote:now,summary:settingsSummary(last,now)};
}
async function affected(call,r){
 const view=await snapshot(call,r.revision);if(!view.summary.known)throw fail('REMOTE_STATE_UNAVAILABLE');return view.summary.text;
}
async function consent(parent,message,detail,button,language,cancelLabel=language==='en'?'Cancel':'キャンセル'){
 const a=await require('electron').dialog.showMessageBox(parent,{type:'question',message,detail,buttons:[button,cancelLabel],defaultId:1,cancelId:1});return a.response===0;
}
async function stop(parent,call,{forChange=false}={}){
 const observe=(op,args)=>call(op,args,{readOnly:true,urgent:!forChange});
 let r,names='保存設定の一覧を確認できません。';
 try{r=runtime(await observe('remote-settings'));names=await affected(observe,state(r));}catch(e){if(forChange)throw e;}
 if(forChange&&stopped(r))return r;
 const rev=r?.revision;
 if(!forChange||!r.stopping){
  if(!await consent(parent,forChange?'この設定を変更するため共有HTTPSを一時停止しますか？':'共有HTTPSを停止しますか？',
   'HTTPS接続先の保存設定：\n'+names+'\nこのCoreの共有HTTPS受付を停止します。ローカル・Tunnelは停止しません。未完了の処理には取消を要求します。成立済みの変更は元に戻りません。'+
   (r?.manualOnly?'\n開発版は手動起動のみです。保存済みの復元設定は変更しません。':forChange?'\n次回起動時の復元設定は保持します。':'\n状態復元が有効な場合、次回も停止を保ちます。'),'共有通信を停止する'))return {ok:true,cancelled:true};
  if(forChange){const now=state(await call('remote-settings'));if(now.revision!==rev)throw fail('STALE');await affected(call,now);}
  r=runtime(await call('remote-stop',forChange?{preserveIntent:true}:undefined,{urgent:!forChange}));
 }
 const intent={intentSaved:r.intentSaved,intentError:r.intentError};
 if(intent.intentSaved===false)await require('electron').dialog.showMessageBox(parent,{type:'warning',message:'受付の停止を要求しましたが、次回の停止状態は保存できませんでした',detail:'現在の停止完了は別に確認します。HTTPSの保存設定を確認してください。',buttons:['閉じる']});
 const until=Date.now()+40000;
 while(!stopped(r)&&Date.now()<until){await new Promise(resolve=>setTimeout(resolve,200));r=runtime(await observe('remote-settings'));}
 if(!stopped(r))throw fail('REMOTE_STOP_PENDING');return {...r,...intent};
}
async function shared(parent,call,op,language='ja'){
 if(op==='stop')return stop(parent,call);
 const view=await snapshot(call),r=view.remote;
 if(!view.summary.known)throw fail('REMOTE_STATE_UNAVAILABLE');
 if(op==='start'){
  if(!r.bindings.length)throw fail('SETUP_REQUIRED');if(r.stopping||r.activeWorkers&&!r.running)throw fail('REMOTE_STOP_PENDING');
  const english=language==='en';
  const detail=english?'Start shared HTTPS with these saved settings:\n'+settingsSummary(view.registry,r,language).text+
   '\nVerify the connection in each AI client after starting the service.':
   '以下の保存設定で起動します。\n'+view.summary.text+'\n起動は各AIとの接続成功を意味しません。';
  // Windows localizes the standard Cancel button to the system language.
  if(!await consent(parent,english?'Start shared HTTPS?':'共有HTTPSを起動しますか？',detail,
   english?'Start shared HTTPS':'共有通信を起動する',language,english?'Cancel start':undefined))return {ok:true,cancelled:true};
  sameView(view,await snapshot(call));return check(await call('remote-start',guard(view)));
 }
 if(op==='autostart'){
  if(r.manualOnly){
   if(!r.restoreState&&!r.autoStart)return {ok:true,cancelled:true};
   if(!await consent(parent,'保存済みのHTTPS自動設定を無効にしますか？',
    preference(r)+'\n現在の通信は変わりません。','無効にする'))return {ok:true,cancelled:true};
   sameView(view,await snapshot(call));
   return check(await call('remote-autostart-set',{expectedRevision:r.revision,expectedRegistryRevision:view.registry.revision,expectedRuntimeRevision:r.runtimeRevision,restoreState:false}));
  }
  const answer=await require('electron').dialog.showMessageBox(parent,{type:'question',message:'Core起動時にHTTPSの状態を復元する',
   detail:preference(r)+'\n有効にすると、起動した状態は次回も起動し、明示的に止めた状態は停止を保ちます。現在の通信は変更しません。'+(r.autoStart?'\n保存すると旧設定を置き換えます。':''),
   buttons:['有効にする','無効にする','キャンセル'],defaultId:2,cancelId:2});
  if(answer.response!==0&&answer.response!==1)return {ok:true,cancelled:true};
  sameView(view,await snapshot(call));
  return check(await call('remote-autostart-set',{expectedRevision:r.revision,expectedRegistryRevision:view.registry.revision,expectedRuntimeRevision:r.runtimeRevision,restoreState:answer.response===0}));
 }
 throw fail('READ_DENIED');
}
async function inspectConnection(call,ctx,{unique=false}={}){
 const p=await selected(call,ctx),reg=check(await call('participants'));const r=state(await call('remote-settings')),b=bound(r,ctx);
 if(unique&&r.bindings.filter(row=>row.participantId===ctx.participantId).length!==1)throw fail('MULTIPLE_BINDINGS');
 if(p.status!=='active'||p.credentialMode!=='code'||b.installationId!==reg.installationId||b.expectedRole!==p.role||b.credentialRevision!==p.credentialRevision)throw fail('BINDING_STALE');
 const inspect=check(await call('remote-serve-inspect',{bindingId:b.bindingId}));
 const fresh=await selected(call,ctx);
 if(fresh.credentialRevision!==p.credentialRevision)throw fail('AUTH_STALE');
 const now=state(await call('remote-settings'));if(now.revision!==r.revision)throw fail('STALE');
 return {p,b,inspect,revision:r.revision};
}
function serveCandidate(inspect){
 return inspect?.state==='absent'&&typeof inspect.command==='string'&&!!inspect.command&&!/[\r\n]/.test(inspect.command);
}
async function copyServe(call,ctx,prior){
 const fresh=await inspectConnection(call,ctx,{unique:true});
 if(!serveCandidate(prior?.inspect)||!serveCandidate(fresh.inspect)||prior.revision!==fresh.revision||
    prior.b.bindingId!==fresh.b.bindingId||prior.inspect.snapshotDigest!==fresh.inspect.snapshotDigest||
    prior.inspect.unrelatedDigest!==fresh.inspect.unrelatedDigest||prior.inspect.command!==fresh.inspect.command)throw fail('SERVE_ROUTE_UNVERIFIED');
 require('electron').clipboard.writeText(fresh.inspect.command);
 return {ok:true,copied:true};
}
async function copyConnection(parent,call,ctx,guide){
 const {b,inspect,revision}=await inspectConnection(call,ctx);
 const reader=require('./connection-guide.cjs').readConnectionGuide;
 const english=guide?.sectionId==='en/https';
 const section=english?'en/https':'https',verification=english?'en/verification':'verification';
 guide=check(await reader({section,...(guide?{expectedContentDigest:guide.contentDigest}:{})}));
 const verify=check(await reader({section:verification,expectedContentDigest:guide.contentDigest}));
 await selected(call,ctx);if(state(await call('remote-settings')).revision!==revision)throw fail('STALE');
 if(english){
  const instruction=inspect.state==='same'?'If needed, copy the credential separately and paste it into the provider secret field.':'Verify the host and backend first. Then provide the credential in the provider secret field if needed.';
  require('electron').clipboard.writeText('HTTPS endpoint for the selected AI (no credential)\n'+endpoint(b)+'\nRole: '+b.participantId+' / '+b.expectedRole+
   '\nAuthentication: '+(b.header==='bearer'?'Bearer':'X-KMAD-Key')+' / '+instruction+'\nServe observation: '+inspect.state+(inspect.command?'\n'+inspect.command:'')+
   '\nSaved settings do not establish a live connection. Reuse valid settings and verify the role and project in the real client response. Core does not modify Serve, other routes, ACLs, or Funnel.\n'+
   guide.text+'\n'+guide.children.map(c=>c.title+' ['+c.id+']: '+c.summary).join('\n')+'\nsection: '+section+'\n'+verify.text+'\nsection: '+verification+'\ncontentDigest: '+guide.contentDigest);
  return {ok:true,copied:true};
 }
 const secretStep=inspect.state==='same'
  ?'必要時だけ同じ個別設定画面で「接続資格をコピー（秘密欄用）」を選び、本人がコネクターの秘密欄に入力'
  :'ホストと転送先の一致を確認してから、必要時に本人が秘密欄に供給';
 require('electron').clipboard.writeText('対象AIのHTTPS接続先（接続資格は含まれません）\n'+endpoint(b)+'\n担当：'+b.participantId+' / '+b.expectedRole+
  '\n認証：'+(b.header==='bearer'?'Bearer':'X-KMAD-Key')+'（'+secretStep+'）\nServe観測：'+inspect.state+(inspect.command?'\n'+inspect.command:'')+
  '\n保存設定と実接続は別です。正常な設定は再利用し、役割とProjectを実応答で確認してください。CoreはServeを書き換えません。他用途route・ACL・Funnelは変更しません。\n'+guide.text+'\n'+guide.children.map(c=>c.title+' ['+c.id+']：'+c.summary).join('\n')+'\nsection: https\n'+verify.text+'\nsection: verification\ncontentDigest: '+guide.contentDigest);
 return {ok:true,copied:true};
}
async function remove(parent,call,ctx,expectedRevision){
 const p=await selected(call,ctx);let r=state(await call('remote-settings'));const b=bound(r,ctx);
 if(expectedRevision!==undefined&&r.revision!==expectedRevision)throw fail('STALE');
 const baseline=r.revision;
 await affected(call,r);
 if(!stopped(r)){r=await stop(parent,call,{forChange:true});if(r.cancelled)return r;}
 if(r.revision!==baseline)throw fail('STALE');
 if(!await consent(parent,p.name+'のHTTPS接続先設定を削除しますか？',endpoint(b)+'\nこの接続先の設定だけを削除します。担当登録・接続資格の状態は変更しません。この接続先では利用できなくなります。Tailscale側の公開経路設定は残ります。共有通信は停止中です。変更後に他の有効担当のために同じ画面の共有HTTPS起動から再開できます。','この接続先の設定を削除する'))return {ok:true,cancelled:true};
 await selected(call,ctx);r=state(await call('remote-settings'));bound(r,ctx);if(!stopped(r)||r.revision!==baseline)throw fail('STALE');await affected(call,r);
 return check(await call('remote-binding-remove',{bindingId:b.bindingId,expectedRevision:r.revision}));
}
async function open(parent,call,context){
 // This context is supplied by the native menu, never selected by the renderer.
 if(!context||!id(context.participantId))throw fail('READ_DENIED');const ctx=Object.freeze({...context});await selected(call,ctx);
 const {BrowserWindow,ipcMain}=require('electron');
 const file=path.join(__dirname,'../renderer/remote.html'),url=pathToFileURL(file).href;
 const w=new BrowserWindow({parent,modal:true,width:850,height:820,show:false,
  webPreferences:{preload:path.join(__dirname,'../remote-preload.cjs'),contextIsolation:true,sandbox:true,nodeIntegration:false,webSecurity:true,partition:'remote-'+require('node:crypto').randomUUID()}});
 require('./display-language.cjs').registerLanguageWindow(w,url);
 w.setMenu?.(null);const wc=w.webContents;let pending=false,serve;const routeBaselines=new Map();
 wc.setWindowOpenHandler(()=>({action:'deny'}));wc.on('will-navigate',e=>e.preventDefault());wc.on('will-attach-webview',e=>e.preventDefault());
 wc.session.setPermissionRequestHandler((_w,_p,cb)=>cb(false));wc.session.setPermissionCheckHandler(()=>false);wc.session.on('will-download',e=>e.preventDefault());
 const read=async()=>{
  const display=(op,args)=>call(op,args,{background:true});
  let view;try{view=await snapshot(display);}catch(e){
   // Clear prior state on display failure; standalone stop remains in the common menu.
   return {unavailable:true,message:'確認できません。更新してください。'};
  }
  const r=view.remote,ps=view.registry.participants,p=ps[ctx.participantId];
  if(!p||p.role!==ctx.role||p.status!==ctx.status||p.authorizationRevision!==ctx.authorizationRevision)throw fail('AUTH_STALE');
  const own=r.bindings.filter(b=>b.participantId===ctx.participantId),b=ctx.bindingId?bound(r,ctx):own.length===1?own[0]:null;
  let observation;try{observation=check(await display('connection-status')).participants.find(x=>x.participantId===ctx.participantId);}catch{observation={state:'接続記録取得不能'};}
  const invalid=view.summary.rows.filter(x=>x.kind!=='matching');
  return {...r,bindings:own,binding:b,participant:p,participantId:ctx.participantId,mode:ctx.mode,observation,
   sharedNames:view.summary.text,settingsNote,settingsKnown:view.summary.known,defaultHostname:b?.host||r.bindings[0]?.host||'',
   hostnameSource:b?'saved':r.bindings.length?'other':'empty',invalid};
 };
 ipcMain.handle('kmad:remote',async(event,op,value)=>{
  if(!valid(event,w,url)||pending||!input(op,value))throw fail('READ_DENIED');pending=true;
  try{
   if(op==='read')return await read();
   const p=await selected(call,ctx);
   if(op==='stop')return await stop(w,call,{forChange:true});
   if(op==='start')return await shared(w,call,'start');
   let r=state(await call('remote-settings'));
   if(op==='save'){
    if(ctx.mode!=='edit'||value.participantId!==ctx.participantId||p.status!=='active'||p.credentialMode!=='code')throw fail('READ_DENIED');
    const own=r.bindings.filter(b=>b.participantId===ctx.participantId);if(own.length>1)throw fail('MULTIPLE_BINDINGS');
    if(!stopped(r))throw fail('STOP_REMOTE_FIRST');if(r.revision!==value.expectedRevision)throw fail('STALE');
    await affected(call,r);
    const before=own[0];
    if(!await consent(w,p.name+'の接続先を保存しますか？',value.hostname+'\n'+(before?'同じ担当の接続設定を更新します。同じホスト名ならURLは変わりません。資格や役割が変わった場合は新しい資格をAIへ渡してください。':'新しい接続先URLになります。公開経路（Serve）の確認・公式手順での追加と、AIサービス側のコネクターURL・秘密欄の設定が必要です。')+'\n保存後、公開経路を確認し、共有通信を再開して実応答を確認してください。','接続先を保存する'))return {ok:true,cancelled:true};
    await selected(call,ctx);r=state(await call('remote-settings'));if(!stopped(r)||r.revision!==value.expectedRevision)throw fail('STALE');await affected(call,r);
    return check(await call('remote-binding-save',value));
   }
   const b=bound(r,ctx,value.bindingId);
   if(ctx.bindingId&&b.bindingId!==ctx.bindingId)throw fail('READ_DENIED');
   if(op==='remove')return await remove(w,call,{...ctx,bindingId:b.bindingId},value.expectedRevision);
   if(op==='connection')return await copyConnection(w,call,{...ctx,bindingId:b.bindingId});
   if(op==='copyServe')return copyServe(call,{...ctx,bindingId:b.bindingId},serve);
   if(op==='inspect'){
    const own=r.bindings.filter(row=>row.participantId===ctx.participantId);
    const inspect=check(await call('remote-serve-inspect',{bindingId:b.bindingId}));
    const prior=routeBaselines.get(b.bindingId);
    if(!prior&&inspect.unrelatedDigest)routeBaselines.set(b.bindingId,inspect.unrelatedDigest);
    const changed=prior&&prior!==inspect.unrelatedDigest;
    const canCopyServe=own.length===1&&!changed&&serveCandidate(inspect);
    serve=canCopyServe?{b,inspect,revision:r.revision}:null;
    return {...inspect,canCopyServe};
   }
   throw fail('READ_DENIED');
  }finally{pending=false;}
 });
 return new Promise((resolve,reject)=>{w.on('closed',()=>{ipcMain.removeHandler('kmad:remote');resolve();});w.loadFile(file).then(()=>w.show(),e=>{w.destroy();reject(e);});});
}
module.exports={boundCall,open,input,valid,shared,stop,remove,copyConnection,inspectConnection,copyServe,serveCandidate,selected,state,runtime,preference,stopped,settingsSummary,snapshot,settingsNote,consent,endpoint};
