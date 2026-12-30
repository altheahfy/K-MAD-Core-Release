'use strict';
// Native menu and target-bound UI only. Registry and transport writers remain in the host.
const path=require('node:path');
const {readConnectionGuide,selectedSection}=require('./connection-guide.cjs');
const remoteUI=require('./remote-window.cjs');
const roles={strategy:'戦略担当',author:'作者担当',reviewer:'レビュー担当'};
const duties={strategy:'方針を考える',author:'成果物を作る',reviewer:'独立して確認する'};
const error=code=>Object.assign(Error(code),{code});
const check=r=>{if(!r?.ok)throw error(r?.error?.code||'CONNECTION_STATE_UNAVAILABLE');return r;};
const plain=v=>String(v??'').replace(/[\x00-\x1f\x7f]/g,' ');
const label=v=>plain(v).replace(/&/g,'&&');
const endpoint=b=>'https://'+b.host+b.path;
const name=(id,p)=>plain(p.name)+'（'+id+'）';
function shortName(id,p,all){let n=8;while(n<id.length&&Object.keys(all).some(x=>x!==id&&x.slice(-n)===id.slice(-n)))n++;return label(p.name)+'（'+id.slice(-n)+'）';}
const disabled=label=>({label,enabled:false});
function observed(o){return o?.checkedAt?'最終実確認 '+plain(o.checkedAt)+' / '+plain(o.project?.projectId||o.project?.name||'Project未確認'):'登録済み・実応答未確認';}
async function refresh(s,options={boundary:true}){
 const result=await Promise.allSettled(['participants','connection-status','remote-settings'].map(op=>s.host.call(op,{},{background:true}).then(check)));
 s.connectionSnapshot={at:new Date().toISOString(),registry:result[0].status==='fulfilled'?result[0].value:null,
  observations:result[1].status==='fulfilled'?result[1].value.participants:null,remote:result[2].status==='fulfilled'?result[2].value:null};
 require('./connection-menu-view.cjs').update(s,options);
 s.connectionChildRefresh?.();
 return s.connectionSnapshot;
}
function build(s){return require('./connection-menu-view.cjs').build(s);}
async function target(s,ctx,{background=false}={}){
 const registry=check(await s.host.call('participants',{},{background,readOnly:true}));
 if(!roles[ctx.role])throw error('INVALID_INPUT');
 if(!ctx.participantId)return {registry,p:null};
 const p=registry.participants[ctx.participantId];
 if(!p||p.role!==ctx.role||p.status!==ctx.status||p.authorizationRevision!==ctx.authorizationRevision)throw error('AUTH_STALE');
 return {registry,p};
}
function httpsImpact(action,ctx,registry,remote){
 const bs=remote.bindings.filter(b=>b.participantId===ctx.participantId);if(!bs.length)return '';
 const urls=bs.map(endpoint).join('\n');
 if(action==='rename')return '';
 const summary=remoteUI.settingsSummary(registry,remote);if(!summary.known)throw error('REMOTE_STATE_UNAVAILABLE');
 const same=['rotate','reassign'].includes(action);
 return '\n\nHTTPS接続先：\n'+urls+'\nHTTPS接続先の保存設定：\n'+summary.text+'\n'+remoteUI.settingsNote+
  '\n共有HTTPSを停止すると、このHTTPS経路を利用中のAIに影響します。ローカル・Tunnel経路はその操作では停止しません。'+
  (same?'\nこの担当のHTTPS接続設定も更新が必要です。更新には共有HTTPSの一時停止が必要です。同じ接続先ならURLは変わりませんが、接続設定の再保存とAIサービスの秘密欄の更新が必要です。':
   '\nこのAIの個別HTTPS設定も続けて整理します。外部サービスの設定は自動削除しません。整理を見送ると、共有HTTPSの次回起動・Core起動時の準備は全担当で保留されます。'+(remote.running?'現在動いている共有HTTPSは、失効操作だけでは止まりません。':'共有HTTPSの現在状態：'+remote.state)+' ローカル・Tunnelはこの保留で停止しません。');
}
function confirmation(intent,ctx,p,c,registry,remote,language){
 if(intent==='enroll'&&language==='en'){
  const role={strategy:'Strategy',author:'Author',reviewer:'Reviewer'}[c.role];
  return {type:'question',message:'Register “'+c.name+'” as '+role+'?',
   detail:'Register this AI and issue a connection credential. Existing AI registrations and credentials are retained.\n'+
    'After registration, copy the connection information and verify the response in the intended AI client.\n'+
    'This registration applies to every project opened in this Core installation.',
   buttons:['Register and issue credential','Cancel registration'],defaultId:1,cancelId:1};
 }
 const old=p?name(ctx.participantId,p):'',to=roles[c.role];let message,detail,button;
 if(intent==='revoke'){
  message=p.name+'の接続を解除しますか？';button='接続を解除する';
  detail='対象：'+p.name+' / '+roles[p.role]+'\n現在の資格では、このCoreへ接続できなくなります。\n過去の作業履歴は残ります。他の担当AIの資格は変更しません。\nすでに受け付けた処理の取消や、完了済みの変更の巻戻しは行いません。'+(remote.unavailable?'\nHTTPS設定の取得ができません。資格失効のみ行い、設定整理は保留します。':'');
 }else if(intent==='replace'){
  message=to+'を「'+old+'」から「'+c.name+'」へ交代しますか？';button='交代する';
  detail='この確認後、旧AIの資格は無効になります。新AIの実接続はまだ確認されていません。新AIを登録します。旧AIは以後このCoreへ接続・操作できなくなります。旧AIの登録・寄与履歴は残ります。他の担当は変更しません。';
 }else if(['enroll','reenroll'].includes(intent)){
  message='「'+c.name+'」を'+to+'として登録しますか？';button='登録して接続資格を発行する';
  detail='新しい担当AIを1名登録し、接続資格を発行します。現在の担当AIは解除・変更しません。\n登録後は、このAIへの接続案内に進めます。登録だけでは接続確認は完了しません。'+(intent==='reenroll'?'\n旧担当の履歴を保持し、新しいIDと資格を作ります。旧資格は復活しません。':'');
 }else if(['rename','metadata'].includes(intent)){
  if(!['code','profile'].includes(p.credentialMode))throw error('CREDENTIAL_MODE_UNKNOWN');
  message=intent==='metadata'?'「'+old+'」の継承記録を更新しますか？':'「'+old+'」を「'+c.name+'」へ変更しますか？';button='変更する';
  detail='役割・接続資格は変わりません。'+(p.credentialMode==='profile'?'現在のAI接続はいったん接続し直す必要があります。接続し直した後に実応答を再確認してください。':'接続先URLは変わりません。変更後にAIの実応答を再確認してください。')+
   '\n説明：'+p.connection+' → '+c.connection+'\n寄与・独立性：'+p.nonContribution+' → '+c.nonContribution+'\n出所：'+p.sourceRefs.join('、')+' → '+c.sourceRefs.join('、');
 }else if(intent==='reassign'){
  message='「'+old+'」を'+roles[p.role]+'から'+to+'へ変更しますか？';button='担当役割を変更する';
  detail='古い資格は使えなくなります。新しい資格と新しい会話へ役割案内を渡し、実応答を確認してください。役割の変更だけでレビューの独立性を認定しません。寄与履歴は保持します。';
 }else{
  message='「'+old+'」の接続資格を再発行しますか？';button='接続資格を再発行する';
  detail='対象：'+old+' / '+roles[p.role]+'\n現在の接続資格は無効になります。情報漏洩などにより、古い接続資格を使えなくしたい場合に行ってください。担当する役割や過去の作業履歴は変更されません。';
 }
 return {type:'question',message,detail:detail+'\nこのCoreで開くすべてのProjectに適用されます。'+httpsImpact(c.action==='rename'?'rename':intent,ctx,registry,remote),buttons:[button,'キャンセル'],defaultId:1,cancelId:1};
}
function notice(s,text){s.connectionNotice=text;s.notify('connection');}
async function edit(s,ctx,supplied,options={}){
 const {dialog}=require('electron');let {registry,p}=await target(s,ctx);
 const intent=ctx.intent;
 if(p&&p.status!==(intent==='reenroll'?'revoked':'active'))throw error('AUTH_STALE');
 const isNew=['enroll','replace','reenroll'].includes(intent);
 let c={action:isNew?'enroll':['metadata','rename'].includes(intent)?'rename':intent,participantId:isNew?null:ctx.participantId,
  expectedAuthorizationRevision:isNew?0:p.authorizationRevision,name:p?.name||'',role:ctx.role,connection:p?.connection||'',nonContribution:p?.nonContribution||'',sourceRefs:[...(p?.sourceRefs||[])],replaces:intent==='replace'?ctx.participantId:isNew?null:p.replaces??null};
 if(intent==='replace'){c.name='';c.connection='';c.nonContribution='';c.sourceRefs=[];}
 if(intent==='reassign'){if(!roles[ctx.targetRole]||ctx.targetRole===ctx.role)throw error('INVALID_INPUT');c.role=ctx.targetRole;}
 if(supplied){c={...c,...supplied};}else if(['enroll','replace','reenroll','rename','metadata'].includes(intent)){
  const fields=await require('./participants-window.cjs').collect(s.window,{intent,role:ctx.role,roleLabel:roles[ctx.role],participantId:ctx.participantId||null,participant:p,candidate:c});
  if(!fields)return;({registry,p}=await target(s,ctx));c={...c,...fields};
 }
 let remote;try{remote=remoteUI.state(await s.host.call('remote-settings'));}catch(e){if(intent!=='revoke')throw e;remote={bindings:[],unavailable:true};}
 const hasImpact=!['rename','metadata'].includes(intent)&&remote.bindings.some(b=>b.participantId===ctx.participantId);
 if(hasImpact){try{const view=await remoteUI.snapshot(remoteUI.boundCall(s),remote.revision);if(view.registry.revision!==registry.revision)throw error('STALE');if(!view.summary.known)throw error('REMOTE_STATE_UNAVAILABLE');registry=view.registry;remote=view.remote;}catch(e){if(intent!=='revoke')throw e;remote={bindings:[],unavailable:true};}}
 // Main fixes action/id/role and revalidates identity after renderer input and native consent.
 if(options.validate)await options.validate(registry,remote);
 const q=options.question?options.question(p,c):confirmation(intent,ctx,p,c,registry,remote,s.displayLanguage?.language);
 const preview=check(await s.host.call('participants-preview',{expectedRevision:registry.revision,changes:[c]})).preview;
 const args={operationId:preview.operationId,previewDigest:preview.previewDigest};
 if(JSON.stringify(preview.changes)!==JSON.stringify([c])){
  // Key order is not a contract; compare each field's value.
  if(preview.changes.length!==1||Object.keys(c).some(k=>JSON.stringify(preview.changes[0][k])!==JSON.stringify(c[k])))throw error('PREVIEW_MISMATCH');
 }
 if((await dialog.showMessageBox(options.parent||s.window,q)).response!==0){check(await s.host.call('participants-abort',args));return;}
 await target(s,ctx);
 const latest=remote.unavailable?remote:remoteUI.state(await s.host.call('remote-settings'));
 if(latest.revision!==remote.revision){await s.host.call('participants-abort',args);throw error('STALE');}
 if(hasImpact&&!remote.unavailable){const view=await remoteUI.snapshot(remoteUI.boundCall(s),remote.revision);if(view.registry.revision!==registry.revision||!view.summary.known)throw error('STALE');}
 if(options.validate)await options.validate(registry,latest);
 let effect;
 try{effect=check(await s.host.call('participants-confirm',args));}
 catch(e){options.onUnknown?.(args);const r=check(await s.host.call('participants-status',{operationId:preview.operationId}));if(!r.effect)throw error('COMMIT_UNKNOWN');effect=r.effect;}
 s.invalidate();await refresh(s);
 const msg=intent==='revoke'?p.name+'の資格は解除済みです。個別設定の整理は同じ画面で続けられます。':'設定を更新しました。登録済みAIの設定と接続状況から同じ担当の接続を続けられます。登録・設定だけでは実応答確認は完了しません。';
 notice(s,msg);return effect;
}
async function guide(s,section,copy=false){
 const language=s.displayLanguage?.language;
 section=selectedSection(language,section);
 const {dialog,clipboard}=require('electron');const g=check(await readConnectionGuide({section}));
 if(!copy&&(await dialog.showMessageBox(s.window,{message:g.title,detail:guideText(g),buttons:language==='en'?['Copy these instructions','Close']:['この説明をコピー','閉じる'],defaultId:1,cancelId:1})).response!==0)return;
 const fresh=check(await readConnectionGuide({section,expectedContentDigest:g.contentDigest}));
 clipboard.writeText(guideText(fresh));notice(s,language==='en'?'Instructions copied.':'案内をコピーしました。');
}
function guideText(g){return g.text+'\n\n'+g.children.map(c=>c.title+' ['+c.id+']：'+c.summary).join('\n')+'\nsection: '+g.sectionId+'\ncontentDigest: '+g.contentDigest;}
async function handoff(s,ctx,p){
 if(!p||p.status!=='active')throw error('AUTH_STALE');
 const {dialog,clipboard}=require('electron');
 const {selection,projectName}=check(await s.host.call('navigation-state'));
 const g=check(await readConnectionGuide({section:'handoff/new-chat'}));
 const observedAt=new Date().toISOString(),recipient=plain(p.name)+' / '+roles[p.role];
 const project=selection?.projectId?'Coreで選択中のProject：'+plain(projectName||selection.projectId):'CoreではProjectが未選択です。';
 const q=await dialog.showMessageBox(s.window,{
  title:'新しいチャットへの引継ぎ',message:'引継ぎ先：'+recipient,
  detail:project+
   '\n\n役割とProjectを確認できる場合は、引継ぎメッセージをコピーして '+plain(p.name)+' の新しいチャットに貼ります。'+
   '\n資格を使えない場合は、同じAIの既存資格を渡す設定を開きます。ツールが見えない場合は、まずそのAIの接続設定を確認してください。',
  buttons:['引継ぎメッセージをコピー','既存の資格を渡す設定へ…','キャンセル'],defaultId:2,cancelId:2,
 });
 if(q.response!==0&&q.response!==1)return;
 if(q.response===0)check(await readConnectionGuide({section:g.sectionId,expectedContentDigest:g.contentDigest}));
 const fresh=check(await s.host.call('navigation-state'));
 if(!require('node:util').isDeepStrictEqual(fresh.selection,selection))throw error('ROUTE_STALE');
 const {p:current}=await target(s,ctx);
 if(current.credentialRevision!==p.credentialRevision)throw error('AUTH_STALE');
 if(q.response===1)return require('./connection-flow.cjs').open(s,{...ctx,intent:'setup'});
 const ref={documentId:selection?.documentId??null,projectId:selection?.projectId??null,hostSessionId:selection?.sessionId??null};
 clipboard.writeText('新しいチャットへの引継ぎ（接続資格は含まれません）\n対象：'+recipient+
  '\n'+project+'\n観測時点：'+observedAt+
  '\n照合用の参照：\n'+JSON.stringify(ref,null,2)+
  '\nこのチャットでツール一覧を確認し、接続確認の実応答で役割とProjectを照合してください。'+
  '\n作業再開点：元のAIが用意した協議・作業の要約を添えてください。\n\n'+guideText(g));
 notice(s,'引継ぎメッセージをコピーしました。'+plain(p.name)+' の新しいチャットに貼り付けてください。');
}
async function run(s,ctx){
 if(!ctx||typeof ctx.intent!=='string')throw error('INVALID_INPUT');
 const {dialog,clipboard}=require('electron'),intent=ctx.intent;
 if(['setup','confirm','revoke-window','guide-window'].includes(intent))return require('./connection-flow.cjs').open(s,{...ctx,intent:{'revoke-window':'revoke','guide-window':'guide'}[intent]||intent});
 if(intent==='refresh'){await refresh(s);notice(s,'登録・接続記録を更新しました。AIへの実接続確認ではありません。');return;}
 if(intent==='guide')return guide(s,ctx.section);
 if(intent==='tunnel')return require('./tunnel-window.cjs').open(s.window,remoteUI.boundCall(s));
 if(intent==='recovery')throw error('INVALID_INPUT');
 if(['start','stop','autostart'].includes(intent))return remoteUI.shared(s.window,remoteUI.boundCall(s),intent,s.displayLanguage?.language);
 if(intent==='revoke')return require('./connection-flow.cjs').open(s,{...ctx,intent:'revoke'});
 if(intent==='replace')return require('./connection-flow.cjs').open(s,{...ctx,intent:'setup',newTarget:true});
 if(['enroll','reenroll','rename','metadata','reassign','rotate'].includes(intent))return edit(s,ctx);
 const {p}=!ctx.participantId&&intent==='copy'?{p:null}:await target(s,ctx,{background:intent==='status'});
 if(intent==='handoff')return handoff(s,ctx,p);
 if(intent==='status'){
  const status=check(await s.host.call('connection-status',{},{background:true})),o=status.participants.find(x=>x.participantId===ctx.participantId);
  const remote=remoteUI.state(await s.host.call('remote-settings',{},{background:true})),bs=remote.bindings.filter(b=>b.participantId===ctx.participantId);
  await dialog.showMessageBox(s.window,{message:roles[p.role]+'：'+name(ctx.participantId,p),detail:'登録：'+(p.status==='active'?'登録済み':'解除済み')+'\n接続記録：'+observed(o)+'\n現在もオンラインとは限りません。\n接続先設定：'+(bs.map(endpoint).join('\n')||'HTTPS接続先なし')+'\n共有HTTPS：'+remote.state+'（起動とAIの実応答は別です）\n説明：'+p.connection+'\n寄与・独立性：'+p.nonContribution+'\n出所：'+p.sourceRefs.join('\n'),buttons:['閉じる']});return;
 }
 if(['https','endpoint','remove-binding'].includes(intent)){
  const remote=require('./remote-window.cjs');
  if(intent==='endpoint')return remote.copyConnection(s.window,remoteUI.boundCall(s),ctx);
  if(intent==='remove-binding')return remote.remove(s.window,remoteUI.boundCall(s),ctx);
  return remote.open(s.window,remoteUI.boundCall(s),ctx);
 }
 if(['credential','secret'].includes(intent)){
  if(!p||p.status!=='active'||p.credentialMode!=='code')throw error('AUTH_STALE');
  const secret=intent==='secret';
  const a=await dialog.showMessageBox(s.window,{type:'warning',message:name(ctx.participantId,p),detail:secret?'AIサービスの接続設定にある秘密欄専用です。会話へ貼らないでください。':'この案内には接続資格が含まれます。選んだAIの会話へ渡してください。会話とクリップボードに資格が残ります。',buttons:[secret?'秘密欄用コードをコピー':'資格付き案内をコピー','キャンセル'],defaultId:1,cancelId:1});
  if(a.response!==0)return;await target(s,ctx);check(await s.host.call(secret?'provider-code-copy':'role-instruction-copy',{participantId:ctx.participantId}));notice(s,'指定した貼付先用の資格をコピーしました。');return;
 }
 const localGuide=ctx.transport==='tunnel'?'':require('./instance.cjs').localGuide(s.instance);
 const preview=s.instance?.slot==='preview';
 const core=preview?s.instance.installRoot:path.resolve(__dirname,'../..');
 const launch={transport:'stdio',serverName:s.instance?.serverName||'kmad-project',command:path.resolve(s.python),
  args:['-I',...(preview?['-B']:[]),path.join(core,'kmad_core','project_bridge.py'),'--project-session',s.sessionPath,
   ...(ctx.transport==='tunnel'?['--remote-o1-o9']:[])]};
 if(intent==='launch'){
  if(!s.sessionPath)throw error('CONNECTION_STATE_UNAVAILABLE');
  const text='対象：'+name(ctx.participantId,p)+' / '+roles[p.role]+'\n実際に'+(ctx.transport==='tunnel'?'Tunnel':'ローカルstdio')+'を利用できる場合の非秘密起動情報です。資格は登録済みAIの設定と接続状況 → 既存の接続設定を開くから渡します。\n'+(localGuide?localGuide+'\n':'')+JSON.stringify(launch,null,2);
  if((await dialog.showMessageBox(s.window,{message:'起動情報',detail:text,buttons:['この起動情報をコピー','閉じる'],defaultId:1,cancelId:1})).response===0){await target(s,ctx);clipboard.writeText(text);notice(s,'非秘密の起動情報をコピーしました。');}return;
 }
 if(intent==='copy'){
  const language=s.displayLanguage?.language;
  const g=check(await readConnectionGuide({section:selectedSection(language,'index')}));
  if(language==='en'){
   check(await readConnectionGuide({section:g.sectionId,expectedContentDigest:g.contentDigest}));
   if(p){
    const fresh=await target(s,ctx);
    if(fresh.p.credentialRevision!==p.credentialRevision)throw error('AUTH_STALE');
   }
   clipboard.writeText(guideText(g)+
    '\nIntended role: '+ctx.role+(p?' / '+name(ctx.participantId,p):' / General connection instructions')+
    '\nObserved at: '+new Date().toISOString()+
    '\nConfirm the client capabilities and reuse valid settings. Verify the role and project in a fresh authenticated response.'+
    (p&&s.sessionPath?'\nNonsecret launch information for a compatible local client:\n'+JSON.stringify(launch,null,2):''));
   notice(s,'Nonsecret instructions copied.');return;
  }
  const text=guideText(g)+
   '\nCore由来の対象：'+roles[ctx.role]+(p?' / '+name(ctx.participantId,p):' / 接続したいAIへの一般案内。担当登録・接続方式は未確認')+'\n観測時点：'+new Date().toISOString()+
   '\n接続済みでguideを取得できる場合は案内の再共有は不要です。接続方式は未確認です。実能力を確認し、正常な設定を再利用してください。新しい会話では役割とProjectを実応答で確認してください。協議の要約は現在のAIが用意します。'+
   (p&&s.sessionPath?'\nローカルstdioが利用できる場合の非秘密起動情報：\n'+(localGuide?localGuide+'\n':'')+JSON.stringify(launch,null,2):'');
  check(await readConnectionGuide({section:g.sectionId,expectedContentDigest:g.contentDigest}));
  if(p){
   const fresh=await target(s,ctx);
   if(fresh.p.credentialRevision!==p.credentialRevision)throw error('AUTH_STALE');
  }
  clipboard.writeText(text);notice(s,'秘密を含まない案内をコピーしました。');return;
 }
 throw error('INVALID_INPUT');
}
module.exports={build,refresh,run,target,confirmation,httpsImpact,roles,check,edit};
