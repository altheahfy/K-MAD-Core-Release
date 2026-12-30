'use strict';
// Target-bound native UI. No renderer-selected host operations or credential reads.
const {readConnectionGuide,selectedSection}=require('./connection-guide.cjs');
const {registerLanguageWindow}=require('./display-language.cjs');
const support=require('./connection-support.cjs');
const remote=require('./remote-window.cjs');
const roles={strategy:'戦略担当',author:'作者担当',reviewer:'レビュー担当'};
const fail=code=>Object.assign(Error(code),{code});
const check=r=>{if(!r?.ok)throw fail(r?.error?.code||'CONNECTION_STATE_UNAVAILABLE');return r;};
const context=(id,p)=>({participantId:id,role:p.role,status:p.status,authorizationRevision:p.authorizationRevision});
const validObservation=o=>['役割確認済み','Project未選択'].includes(o?.state)&&!!o.checkedAt;
function observation(o,language='ja',preview=false){
 if(preview&&o?.state!=='取得できません'){
  const en=language==='en',past=o?.state==='対象変更・再読取り'&&!!o.checkedAt;
  const last=validObservation(o)||past;
  const project=o?.project?.name||o?.project?.projectId;
  const routes={'local-stdio':['ローカルstdio','Local stdio'],'tunnel-stdio':['Tunnel用stdio入口','Tunnel stdio entry point'],'shared-https':['共有HTTPS受口','Shared HTTPS entry point']};
  const index=en?1:0;
  const date=last?o.checkedAt:en?'Unverified since this Core startup':'この起動では未確認';
  const lastProject=last?(project||(en?'No project selected at the time':'確認時は未選択')):date;
  const route=last&&routes[o?.entryRoute]?.[index]||(en?'Unobserved':'未観測');
  if(past)return {state:en?'Project changed. Recheck required.':'対象変更・再確認が必要',date,project:lastProject,route};
  return {...observation(o,language),date,project:lastProject,route};
 }
 if(language==='en'){
  const states={'未確認':'Unverified','応答未確認':'Live response unverified','役割確認済み':'Role verified',
   'Project未選択':'No project selected','再確認必要':'Recheck required','対象変更・再読取り':'Target changed. Read again.',
   '失効':'Revoked','取得できません':'Unavailable'};
  if(o?.state==='取得できません')return {state:'Unavailable',date:'Unavailable',project:'Unavailable'};
  if(!validObservation(o))return {state:states[o?.state]||'Unverified',date:'No valid check for this target since Core started',project:'Recheck required'};
  return {state:states[o.state]+' (current connectivity is unknown)',date:'Since this Core startup: '+o.checkedAt,
   project:o.state==='Project未選択'?'No project was selected at the time of the check':o.project?.name||o.project?.projectId||'No project information was recorded'};
 }
 if(!o)return {state:'未確認',date:'この起動後・現在対象での有効な確認なし',project:'再確認が必要'};
 return {state:o.state+(validObservation(o)?'（現在オンラインとは限りません）':''),date:validObservation(o)?'このCore起動後 '+o.checkedAt:'この起動後・現在対象での有効な確認なし',project:validObservation(o)?(o.state==='Project未選択'?'未選択（確認時）':o.project?.name||o.project?.projectId||'確認時のProject情報なし'):'再確認が必要'};
}
function diagnosticStatus(o){
 if(o?.state==='役割確認済み'&&validObservation(o))return 'verified';
 if(o?.state==='Project未選択'&&validObservation(o))return 'noProject';
 return 'unconfirmed';
}
function diagnosticCopy(observed){
 const status=support.states[diagnosticStatus(observed)];
 const reasons=new Map([
  ['再確認必要','RECHECK_REQUIRED'],
  ['対象変更・再読取り','TARGET_CHANGED'],
  ['失効','CREDENTIAL_REVOKED'],
 ]);
 const reason=reasons.get(observed?.state);
 const lines=['K-MAD 接続の確認 / Connection check',status.ja,status.en];
 if(reason)lines.push('確認種別 / Check category: '+reason);
 if(reason==='CREDENTIAL_REVOKED')lines.push(
  '本人が現在の担当と許可状態を確認してください。',
  'The Operator checks the intended role assignment and permissions.');
 else lines.push(support.verification.ja,support.verification.en);
 return lines.join('\n');
}
function guideText(g){return g.text+'\n'+g.children.map(c=>c.title+' ['+c.id+']：'+c.summary).join('\n')+'\nsection: '+g.sectionId+'\ncontentDigest: '+g.contentDigest;}
function sectionRequest(text){
 if(typeof text!=='string'||Buffer.byteLength(text)>1024)throw fail('INVALID_INPUT');
 let v;try{v=JSON.parse(text);}catch{throw fail('INVALID_INPUT');}
 if(!v||Array.isArray(v)||Object.keys(v).sort().join(',')!=='expectedContentDigest,section'||typeof v.section!=='string'||v.section.length>80||!/^[a-f0-9]{64}$/.test(v.expectedContentDigest))throw fail('INVALID_INPUT');
 return v;
}
function noteRequest(text){
 if(typeof text!=='string'||text.length>530000)throw fail('INVALID_INPUT');
 let v;try{v=JSON.parse(text);}catch{throw fail('INVALID_INPUT');}
 if(!v||Array.isArray(v)||v.kind!=='participant-note'||Object.keys(v).some(k=>!['kind','name','connection','nonContribution','sourceRefs'].includes(k)))throw fail('INVALID_INPUT');
 for(const k of ['name','connection','nonContribution'])if(k in v&&(typeof v[k]!=='string'||v[k].length>(k==='name'?120:4000)||k!=='nonContribution'&&!v[k].trim()))throw fail('INVALID_INPUT');
 if('sourceRefs' in v&&(!Array.isArray(v.sourceRefs)||v.sourceRefs.length>128||v.sourceRefs.some(x=>typeof x!=='string'||x.length>4000)))throw fail('INVALID_INPUT');
 return v;
}
const holdText='整理するまで、共有HTTPSの次回起動・Core起動時の準備は全担当で保留されます。ローカル・Tunnelはこの保留で停止しません。';
class Flow {
 constructor(s,ctx){this.s=s;this.ctx={...ctx};this.mode=ctx.intent==='setup'?'setup':ctx.intent;this.transport=ctx.transport||'';this.selected='';this.setMessage('','');this.note={};this.unknown=null;}
 setMessage(ja,en){this.message=ja;this.messageEn=en;}
 async target(options){return require('./connection-menu.cjs').target(this.s,this.ctx,options);}
 async syncTarget(id){const reg=check(await this.s.host.call('participants'));const p=reg.participants[id];if(!p||p.role!==this.ctx.role)throw fail('AUTH_STALE');this.ctx={...this.ctx,...context(id,p)};}
 async read(){
  const display={background:true};
  let reg,p;try{({registry:reg,p}=await this.target(display));}catch(e){return {unavailable:true,message:e.code||'取得できません',mode:this.mode};}
  let remoteState=null,tunnel=null,o=null;try{remoteState=remote.state(await this.s.host.call('remote-settings',{},display));}catch{}
  try{tunnel=check(await this.s.host.call('tunnel-settings',{},display));}catch{}
  try{o=check(await this.s.host.call('connection-status',{},display)).participants.find(x=>x.participantId===this.ctx.participantId);}catch{o={state:'取得できません'};}
  const own=remoteState?.bindings.filter(b=>b.participantId===this.ctx.participantId)||[];
  const oldId=p?.replaces,cleanup=remoteState?.bindings.filter(b=>b.participantId===oldId)||[];
  const rid=this.retiredId||(this.mode==='revoke'?this.ctx.participantId:p?.replaces),rp=reg.participants[rid];
  const retirement=rp?{qualification:rp.status==='revoked'?'失効済み':'有効',settings:remoteState?(remoteState.bindings.some(b=>b.participantId===rid)?'対象設定が残っています':'対象設定なし'):'確認できません',shared:remoteState?.state||'確認できません',external:'自動削除していません。不要な外部の公開経路・AIサービス側設定は、対象と現在値を確認して整理してください。',endpoints:this.externalEndpoints||[]}:null;
  const preview=this.s.instance?.slot==='preview';
  const state=observation(o,'ja',preview);if(o?.state==='取得できません')state.date=state.project='取得できません';
  const statusKey=diagnosticStatus(o);
  const guidance={status:support.states[statusKey].ja,statusEn:support.states[statusKey].en,verification:support.verification,version:support.version,
   services:support.services.filter(row=>!this.transport||row.transport===(this.transport==='local'?'local':this.selected)||this.transport==='remote'&&!this.selected&&row.transport!=='local')
    .map(row=>({name:[row.service,row.client,support.transportLabels[row.transport]].join(' / '),
     guidance:Object.fromEntries(['ja','en'].map(language=>[language,[
      row.prerequisite[language],row.recovery[language],support.observationText(row,language),
     ].join(' ')]))}))};
  const localGuide=require('./instance.cjs').localGuide;
  return {mode:this.mode,preview,guidance,localGuide:localGuide(this.s.instance),localGuideEn:localGuide(this.s.instance,'en'),role:roles[this.ctx.role],name:p?.name||this.note.name||'',new:!p||this.ctx.newTarget===true,replacing:this.ctx.newTarget===true,transport:this.transport,selected:this.selected,credentialMode:p?.credentialMode,status:p?.status,observation:state,observationEn:observation(o,'en',preview),retirement,message:this.message,messageEn:this.messageEn,unknown:!!this.unknown,remote:remoteState?{manualOnly:!!remoteState.manualOnly,canDisableAuto:!!(remoteState.restoreState||remoteState.autoStart),preference:remote.preference(remoteState),preferenceEn:remote.preference(remoteState,'en'),state:remoteState.state,revision:remoteState.revision,running:remoteState.running,stopping:remoteState.stopping,bindings:this.ctx.newTarget?[]:own,cleanup,hostname:own.length===1?own[0].host:remoteState.bindings[0]?.host||'',hostnameSource:own.length===1?'この担当の保存設定（到達未確認）':remoteState.bindings.length?'別の保存設定からの候補（このAIからの到達未確認）':'未設定',hostnameSourceEn:own.length===1?'Saved for this participant (reachability unverified)':remoteState.bindings.length?'Suggested from another saved setting (reachability from this AI unverified)':'No endpoint configured',hold:remoteState.bindings.some(b=>reg.participants[b.participantId]?.status==='revoked')}:null,tunnel:tunnel?{state:tunnel.state}:null};
 }
 async commit(intent,fields,options={}){
  if(this.unknown)throw fail('COMMIT_UNKNOWN');
  const effect=await require('./connection-menu.cjs').edit(this.s,{...this.ctx,intent},fields,{...options,parent:this.parent,onUnknown:args=>{this.unknown=args;}});
  if(!effect)return false;this.unknown=null;
  await this.syncTarget(effect.participants[0].participantId);this.ctx.newTarget=false;this.setMessage('登録・設定を更新しました。接続確認はまだ完了していません。','Registration or settings updated. The live connection still needs verification.');return true;
 }
 async ensure(name){
  if(this.ctx.participantId&&!this.ctx.newTarget){await this.target();return true;}
  const value=(this.note.name||name||'').trim();if(!value||value.length>120)throw fail('NAME_REQUIRED');
  const fields={name:value,connection:this.note.connection||value,nonContribution:this.note.nonContribution||'',sourceRefs:this.note.sourceRefs||[]};
  if(this.ctx.newTarget){const r=await this.retire('replace',fields);return !r.cancelled;}
  return this.commit('enroll',fields);
 }

 async retire(intent,fields,hostname){
  if(this.unknown)throw fail('COMMIT_UNKNOWN');
  const {registry,p}=await this.target(),oldId=intent==='replace'||this.mode==='revoke'?this.ctx.participantId:p?.replaces;
  const old=registry.participants[oldId];if(!old||!['active','revoked'].includes(old.status))throw fail('AUTH_STALE');
  const host=this.s.host,child=host.child;
  const alive=()=>{if(this.closed||this.s.shuttingDown||this.s.alive===false||this.s.host!==host||host.child!==child||host.dead)throw fail('HOST_CHANGED');};
  const call=async(op,a)=>{alive();const r=await host.call(op,a);alive();return r;};
  let view=await remote.snapshot(call);
  if(!view.summary.known||!Number.isSafeInteger(view.remote.runtimeRevision))throw fail('REMOTE_STATE_UNAVAILABLE');
  if(view.remote.stopping||!view.remote.running&&view.remote.activeWorkers)throw fail('REMOTE_STOP_PENDING');
  const same=require('node:util').isDeepStrictEqual;
  if(!same(view.registry,registry))throw fail('STALE');
  let expected=structuredClone(view),bs=view.remote.bindings.filter(b=>b.participantId===oldId);
  const https=this.mode==='setup'&&this.transport==='remote'&&this.selected==='https';
  const currentBindings=view.remote.bindings.filter(b=>b.participantId===this.ctx.participantId);
  if(intent==='cleanup'&&https&&currentBindings.length){
   if(currentBindings.length!==1||view.summary.rows.some(b=>b.participantId===this.ctx.participantId&&b.kind!=='matching')||hostname!==undefined&&currentBindings[0].host!==hostname)throw fail('BINDING_STALE');
  }
  const saveNew=https&&(intent==='replace'||!currentBindings.length);
  if(saveNew&&(typeof hostname!=='string'||!/^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$/.test(hostname)||hostname.includes('..')))throw fail('HOSTNAME_REQUIRED');
  this.retiredId=oldId;this.externalEndpoints=bs.map(remote.endpoint);
  const isPreview=this.s.instance?.slot==='preview';
  const previewActive=async()=>!isPreview||check(await call('preview-status')).active===true;
  const activeAtConsent=await previewActive();
  const wasRunning=view.remote.running,needChange=bs.length>0||saveNew;
  const remaining=view.summary.rows.filter(b=>b.participantId!==oldId),canRestore=wasRunning&&remaining.every(b=>b.kind==='matching');
  const assertSnapshot=async()=>{
   const now=await remote.snapshot(call);
   if(!same(now.registry,expected.registry)||now.remote.revision!==expected.remote.revision||
    now.remote.runtimeRevision!==expected.remote.runtimeRevision||!same(now.remote.bindings,expected.remote.bindings)||
    now.remote.autoStart!==expected.remote.autoStart||now.remote.restoreState!==expected.remote.restoreState||now.remote.desiredRunning!==expected.remote.desiredRunning||now.remote.running!==expected.remote.running||now.remote.stopping!==expected.remote.stopping)throw fail('STALE');
   return now;
  };
  const guard=()=>({expectedRegistryRevision:expected.registry.revision,expectedRuntimeRevision:expected.remote.runtimeRevision});
  const detail='対象：'+old.name+' / '+roles[old.role]+' / '+oldId+
   '\n現在の資格では、このCoreへ接続できなくなります。Core内の専用HTTPS設定 '+bs.length+' 件を削除します。'+
   '\n過去の作業履歴・寄与・来歴は保持します。他のAIの資格・接続設定は変更しません。このCoreで開くすべてのProjectに適用されます。'+
   (saveNew?'\n新しいAIのHTTPS接続先を '+hostname+' に保存してから旧設定を削除します。既存設定があれば共有portを再利用します。':'')+
   (wasRunning&&needChange?'\n共有HTTPSを一時停止します。影響する保存設定：\n'+view.summary.text+'\n'+remote.settingsNote+
    '\n受け付けた処理の終了を待ちます。共有通信の終了時、未完了の処理には取消を要求します。成立済みの変更は元に戻りません。'+
    (!activeAtConsent?'\nプレビュー期限後のため、整理後の共有通信は停止したままになります。':
     canRestore&&(remaining.length||saveNew)?'\n整理後、他の操作による状態変更がなく、有効な設定が残り、プレビュー期限前の場合に共有通信を元に戻します。':
     '\n整理後の共有通信は停止します。残る有効設定がないか、資格・設定の不整合があるためです。'):
    '\n共有HTTPSの現在の稼働状態は変更しません。停止中の環境は起動しません。')+
   '\n途中で失敗しても、成立した失効・登録・削除は元に戻りません。外部Serve経路とAIサービス側の設定は自動削除しません。';
  const question=()=>({type:'question',message:intent==='replace'?old.name+'から'+fields.name+'へ交代しますか？':old.status==='active'?old.name+'の接続を解除しますか？':'残っている設定の整理を続けますか？',
   detail:detail+(intent==='replace'?'\n新AIを登録し旧資格を失効します。新AIの実接続は未確認です。':''),buttons:[intent==='replace'?'交代する':old.status==='active'?'接続を解除する':'残りの設定を整理する','キャンセル'],defaultId:1,cancelId:1});
  if(intent==='cleanup'&&!needChange){this.setMessage('Core内の対象設定は既にありません。','No settings remain for this participant in Core.');return {ok:true};}
  try{
   if(intent==='replace'||old.status==='active'){
    if(!await this.commit(intent==='replace'?'replace':'revoke',fields,{question,validate:assertSnapshot}))return {ok:true,cancelled:true};
    alive();
    const next=check(await call('participants')),want=structuredClone(expected.registry);
    want.revision++;want.participants[oldId]={...want.participants[oldId],status:'revoked',authorizationRevision:old.authorizationRevision+1};
    if(intent==='replace'){
     const id=this.ctx.participantId,np=next.participants[id];
     if(id===oldId||want.participants[id]||!np||np.replaces!==oldId||np.status!=='active'||np.role!==old.role||
      np.authorizationRevision!==1||np.credentialRevision!==1||np.credentialMode!=='code'||Object.keys(fields).some(k=>!same(fields[k],np[k])))throw fail('AUTH_STALE');
     want.participants[id]=np;
    }
    if(!same(next,want))throw fail('STALE');expected.registry=next;
   }else{
    if(!await remote.consent(this.parent||this.s.window,question().message,detail,'残りの設定を整理する'))return {ok:true,cancelled:true};
   }
   await assertSnapshot();
   let stoppedByUs=false;
   if(needChange&&wasRunning){
    const r=check(await call('remote-stop',{expectedRemoteRevision:expected.remote.revision,...guard(),preserveIntent:true}));
    if(r.revision!==expected.remote.revision||!same(r.bindings,expected.remote.bindings)||r.running||
       r.runtimeRevision<=expected.remote.runtimeRevision||r.runtimeRevision>expected.remote.runtimeRevision+3)throw fail('STALE');
    if(r.autoStart!==expected.remote.autoStart||r.restoreState!==expected.remote.restoreState||r.desiredRunning!==expected.remote.desiredRunning)throw fail('STALE');
    expected.remote=r;
    // Only this stop's drain may advance. A second lifecycle admission still
    // changes runtimeRevision and cannot be mistaken for listener/worker exit.
    const drainProgress=(prior,now)=>same(now.bindings,prior.bindings)&&now.revision===prior.revision&&
     now.autoStart===prior.autoStart&&now.restoreState===prior.restoreState&&now.desiredRunning===prior.desiredRunning&&now.reason===prior.reason&&!now.running&&now.activeWorkers<=prior.activeWorkers&&
     (now.runtimeRevision===prior.runtimeRevision&&now.stopping===prior.stopping||
      now.runtimeRevision===prior.runtimeRevision+1&&prior.stopping&&remote.stopped(now));
    const until=Date.now()+40000;
    while(!remote.stopped(expected.remote)&&Date.now()<until){
     await new Promise(resolve=>setTimeout(resolve,200));
     const now=await remote.snapshot(call,undefined,drainProgress),prior=expected.remote;
     if(!same(now.registry,expected.registry)||!drainProgress(prior,now.remote))throw fail('STALE');
     expected.remote=now.remote;
    }
    if(!remote.stopped(expected.remote))throw fail('REMOTE_STOP_PENDING');
    stoppedByUs=true;
   }
   if(saveNew){
    await assertSnapshot();
    const r=check(await call('remote-binding-save',{participantId:this.ctx.participantId,hostname,header:'bearer',expectedRevision:expected.remote.revision,...guard()})),b=r.binding,np=expected.registry.participants[this.ctx.participantId];
    if(!b||r.revision!==expected.remote.revision+1||b.participantId!==this.ctx.participantId||b.installationId!==expected.registry.installationId||
     b.expectedRole!==np.role||b.credentialRevision!==np.credentialRevision||b.host!==hostname||b.header!=='bearer'||
     b.path!=='/kmad/mcp/'+b.bindingId||expected.remote.bindings.some(x=>x.bindingId===b.bindingId)||
     expected.remote.bindings.length&&b.port!==expected.remote.bindings[0].port)throw fail('BINDING_STALE');
    expected.remote={...expected.remote,revision:r.revision,bindings:[...expected.remote.bindings,b]};
   }
   for(const b of bs){
    await assertSnapshot();
    if(!remote.stopped(expected.remote))throw fail('REMOTE_STOP_PENDING');
    const r=check(await call('remote-binding-remove',{bindingId:b.bindingId,retiredParticipantId:oldId,
     expectedRevision:expected.remote.revision,...guard()}));
    const bindings=expected.remote.bindings.filter(x=>x.bindingId!==b.bindingId);
    if(r.revision!==expected.remote.revision+1||r.runtimeRevision!==expected.remote.runtimeRevision||!same(r.bindings,bindings)||!remote.stopped(r))throw fail('STALE');
    expected.remote={...expected.remote,revision:r.revision,bindings};
   }
   view=await assertSnapshot();
   if(view.remote.bindings.some(b=>b.participantId===oldId))throw fail('CLEANUP_PENDING');
   let expired=!activeAtConsent;
   if(stoppedByUs&&canRestore&&view.remote.bindings.length&&view.summary.rows.every(x=>x.kind==='matching')){
    expired=!(await previewActive());
    if(!expired){
     this.setMessage('資格失効・Core内対象設定の削除は完了しました。共有通信の再開結果を確認します。','The credential was revoked and its Core settings were removed. Checking that the shared service resumes.');
     try{
      const r=check(await call('remote-start',{expectedRemoteRevision:expected.remote.revision,...guard(),preserveIntent:true}));
      if(!r.running||r.revision!==expected.remote.revision||!same(r.bindings,expected.remote.bindings)||r.runtimeRevision<=expected.remote.runtimeRevision)throw fail('REMOTE_START_FAILED');
      expected.remote=r;await assertSnapshot();
     }catch(e){
      if(!isPreview||e.code!=='PREVIEW_EXPIRED'||await previewActive())throw e;
      expired=true;
      view=await assertSnapshot();
      if(!remote.stopped(view.remote))throw fail('REMOTE_STOP_PENDING');
     }
    }
   }else if(stoppedByUs)expired=!(await previewActive());
   if(intent==='replace')this.setMessage('交代登録と旧AIのCore内対象設定の整理が完了しました。新AIの実接続は未確認です。','The replacement was registered and the previous AI’s Core settings were removed. The new AI’s live connection is unverified.');
   else this.setMessage('接続を解除しました。Core内の対象設定は削除済みです。履歴は保持されています。'+(expired&&remote.stopped(view.remote)?' 期限終了のため共有通信は停止したままです。':''),
    'The AI was disconnected and its Core settings were removed. Its history was retained.'+(expired&&remote.stopped(view.remote)?' The shared service remains stopped because the preview has ended.':''));
   return {ok:true};
  }catch(e){
   const reason=e.code||e.message;
   this.setMessage('処理の一部が未完了または結果不明です。成立済みの失効・登録・削除は保持します。状態を確認し、未完了部分だけ続けてください。'+reason,'Some steps are incomplete or their result is unknown. Completed revocations, registrations, and removals were retained. Check the current state and continue only the remaining steps. '+reason);
   // Read only after an uncertain write. Never repeat it or resume this consent.
   try{await this.syncTarget(this.ctx.participantId);}catch{}
   throw e;
  }
 }
 async copySection(text){const args=sectionRequest(text),g=check(await readConnectionGuide(args));require('electron').clipboard.writeText(guideText(g));return {ok:true,copied:true};}
 async action(op,value){
  const call=remote.boundCall(this.s),parent=this.parent||this.s.window;
  if(op==='read')return this.read();
  if(this.routeHold&&['save','remove','start','copyServe'].includes(op))throw fail(this.routeHold);
  if(op==='section')return this.copySection(value);
  if(op==='diagnostic'){
   if(this.mode!=='confirm'||!this.ctx.participantId)throw fail('READ_DENIED');
   await this.target();
   const status=check(await this.s.host.call('connection-status')).participants.find(x=>x.participantId===this.ctx.participantId);
   await this.target();
   require('electron').clipboard.writeText(diagnosticCopy(status));
   return {ok:true,copied:true};
  }
  if(op==='resolve'){
   if(!this.unknown)throw fail('INVALID_INPUT');const r=check(await call('participants-status',{operationId:this.unknown.operationId}));
   if(!r.effect)throw fail('COMMIT_UNKNOWN');await this.syncTarget(r.effect.participants[0].participantId);this.unknown=null;this.ctx.newTarget=false;this.setMessage('登録結果を確認しました。接続を続けられます。','Registration result verified. You can continue setup.');return {ok:true};
  }
  if(op==='continue'){if(this.mode!=='confirm')throw fail('READ_DENIED');await this.target();this.mode='setup';return {ok:true};}
  if(op==='select'){
   if(this.mode!=='setup'||!['local','remote','tunnel','https'].includes(value))throw fail('INVALID_INPUT');
   if(value==='local'||value==='remote'){this.transport=value;this.selected='';}else{if(this.transport!=='remote')throw fail('INVALID_INPUT');this.selected=value;}return {ok:true};
  }
  if(op==='environment'){
   if(this.mode!=='setup'||this.transport!=='remote'||!['tunnel','https'].includes(value))throw fail('READ_DENIED');
   if(value==='tunnel')await require('./tunnel-window.cjs').open(parent,call);
   else await remote.shared(parent,call,'autostart');return {ok:true};
  }
  if(op==='note'){
   if(this.mode!=='setup')throw fail('READ_DENIED');const n=noteRequest(value);
   if(!this.ctx.participantId||this.ctx.newTarget){this.note=n;this.setMessage('AIからの申告候補です。接続の本人確認時に確定します。','These are proposed notes from the AI. The Operator confirms them during connection setup.');return {ok:true};}
   const {p}=await this.target();const refs=[...new Set([...p.sourceRefs,...(n.sourceRefs||[])])];if(refs.length>128)throw fail('INVALID_INPUT');
   await this.commit('metadata',{name:n.name??p.name,connection:n.connection??p.connection,nonContribution:n.nonContribution??p.nonContribution,sourceRefs:refs});return {ok:true};
  }
  if(op==='rename'){if(this.mode!=='confirm'||typeof value!=='string'||!value.trim()||value.length>120)throw fail('READ_DENIED');const {p}=await this.target();await this.commit('rename',{name:value,connection:p.connection,nonContribution:p.nonContribution,sourceRefs:p.sourceRefs});return {ok:true};}
  if(op==='rotate'){if(this.mode!=='confirm')throw fail('READ_DENIED');if(await this.commit('rotate')){this.mode='setup';this.transport='';this.selected='';}return {ok:true};}
  if(op==='revoke'||op==='revokeOnly'){
   if(this.mode!=='revoke')throw fail('READ_DENIED');
   if(op==='revoke')return this.retire('revoke');
   if(this.unknown)throw fail('COMMIT_UNKNOWN');
   const {p}=await this.target();if(p.status!=='active')throw fail('AUTH_STALE');
   await this.commit('revoke',undefined,{question:()=>({type:'question',message:p.name+'の資格だけ失効しますか？',
    detail:'対象：'+p.name+' / '+roles[p.role]+' / '+this.ctx.participantId+'\n全Projectで旧資格を無効にします。履歴・寄与は保持します。他AIの資格は変更しません。\nCore内の対象設定は残します。共有通信の停止・設定削除・再開は行いません。残存設定で共有HTTPSの次回起動が保留される場合があります。受理済み処理は取り消しません。外部設定も変更しません。',
    buttons:['資格だけ失効する','キャンセル'],defaultId:1,cancelId:1})});
   this.setMessage('資格の状態を確認してください。Core内の設定と外部設定は変更していません。','Check the credential status. Core and external settings were left intact.');return {ok:true};
  }
  if(op==='cleanup'){
   if(!['setup','revoke'].includes(this.mode))throw fail('READ_DENIED');
   const {registry,p}=await this.target(),old=registry.participants[this.mode==='revoke'?this.ctx.participantId:p?.replaces];
   if(!old||old.status!=='revoked')throw fail('READ_DENIED');
   return this.retire('cleanup');
  }
  if(op==='start'||op==='stop'){if(this.mode!=='revoke'&&!(this.mode==='setup'&&this.transport==='remote'))throw fail('READ_DENIED');return remote.shared(parent,call,op,this.s.displayLanguage?.language);}
  if(op==='save'){
   if(this.mode!=='setup'||this.transport!=='remote'||this.selected!=='https'||!value||Object.keys(value).sort().join(',')!=='hostname,name'||typeof value.hostname!=='string'||value.hostname.length>253)throw fail('INVALID_INPUT');
   const prior=await this.target();
   if(this.ctx.newTarget){
    const name=(this.note.name||value.name||'').trim();if(!name||name.length>120)throw fail('NAME_REQUIRED');
    return this.retire('replace',{name,connection:this.note.connection||name,nonContribution:this.note.nonContribution||'',sourceRefs:this.note.sourceRefs||[]},value.hostname);
   }
   if(prior.p?.replaces){const r=remote.state(await call('remote-settings'));if(r.bindings.some(b=>b.participantId===prior.p.replaces))return this.retire('cleanup',undefined,value.hostname);}
   if(!await this.ensure(value.name))return {ok:true,cancelled:true};const {p}=await this.target();if(p.credentialMode!=='code')throw fail('PROFILE_REQUIRES_EXPLICIT_ROTATE');
   let view=await remote.snapshot(call);const own=view.remote.bindings.filter(b=>b.participantId===this.ctx.participantId);if(own.length>1)throw fail('MULTIPLE_BINDINGS');
   const rev=view.remote.revision;if(!remote.stopped(view.remote)){const r=await remote.stop(parent,call,{forChange:true});if(r.cancelled)return r;}
   if(!await remote.consent(parent,p.name+'の接続先を保存しますか？',value.hostname+'\n同じ担当・同じホストならURLを維持します。新規なら新URLです。公開経路の確認とAIサービス側の設定が必要です。CoreはServeを変更しません。','接続先を保存する'))return {ok:true,cancelled:true};
   await this.target();view=await remote.snapshot(call,rev);if(!remote.stopped(view.remote)||!view.summary.known)throw fail('REMOTE_STATE_UNAVAILABLE');
   const r=check(await call('remote-binding-save',{participantId:this.ctx.participantId,hostname:value.hostname,header:'bearer',expectedRevision:rev}));this.setMessage('保存しました。公開経路を確認・再照合し、必要なら共有HTTPSを起動してください。','Endpoint saved. Verify its routing and start shared HTTPS if needed.');return r;
  }
  if(['inspect','remove','secret','copyServe'].includes(op)){
   if(this.mode!=='setup'||this.transport!=='remote'||this.selected!=='https')throw fail('READ_DENIED');const {p}=await this.target();if(!p||p.status!=='active')throw fail('READ_DENIED');
   if(op==='secret'){
    if(p.credentialMode!=='code')throw fail('PROFILE_REQUIRES_EXPLICIT_ROTATE');
    const route=await remote.inspectConnection(call,this.ctx);
    if(route.inspect.state!=='same')throw fail('SERVE_ROUTE_UNVERIFIED');
    if(!await remote.consent(parent,p.name+' / '+roles[p.role],remote.endpoint(route.b)+'\n転送先：127.0.0.1:'+route.b.port+route.b.path+'\nAIサービスの接続設定にある秘密欄専用です。','接続資格をコピー（秘密欄用）'))return {ok:true,cancelled:true};
    const fresh=await remote.inspectConnection(call,this.ctx);
    if(fresh.inspect.state!=='same'||fresh.inspect.snapshotDigest!==route.inspect.snapshotDigest||
       fresh.revision!==route.revision||fresh.b.bindingId!==route.b.bindingId)throw fail('SERVE_ROUTE_UNVERIFIED');
    return check(await call('provider-code-copy',{participantId:this.ctx.participantId,
     expectedAuthorizationRevision:this.ctx.authorizationRevision,expectedCredentialRevision:fresh.p.credentialRevision}));
   }
   const r=remote.state(await call('remote-settings')),b=r.bindings.find(b=>b.bindingId===value&&b.participantId===this.ctx.participantId);if(!b)throw fail('UNKNOWN_BINDING');
   if(op==='remove')return remote.remove(parent,call,{...this.ctx,bindingId:b.bindingId},r.revision);
   const unique=r.bindings.filter(row=>row.participantId===this.ctx.participantId).length===1;
   if(op==='copyServe'){
    if(!unique)throw fail('MULTIPLE_BINDINGS');
    return remote.copyServe(call,{...this.ctx,bindingId:b.bindingId},this.serveCopy);
   }
  this.serveCopy=null;
  const result=check(await call('remote-serve-inspect',{bindingId:b.bindingId}));
  this.serveDigests ||= new Map();const prior=this.serveDigests.get(b.bindingId);
  if(prior&&result.unrelatedDigest!==prior){this.routeHold='UNRELATED_ROUTE_CHANGED';this.setMessage('他用途の公開経路が変わりました。変更を止めてAIへ確認してください。','Another endpoint’s routing changed. Stop making changes and check with the AI.');throw fail(this.routeHold);}
  if(result.unrelatedDigest&&!prior)this.serveDigests.set(b.bindingId,result.unrelatedDigest);
  if(['conflict','unsupported'].includes(result.state))this.routeHold='SERVE_'+result.state.toUpperCase();
  const canCopyServe=unique&&!this.routeHold&&remote.serveCandidate(result);
  if(canCopyServe)this.serveCopy={b,inspect:result,revision:r.revision};
  const command=result.command?'\n'+result.command:'';
  return {ok:true,inspection:{bindingId:b.bindingId,
   canCopyServe,
   message:'公開経路：'+result.state+'（今回の設定照合。AIからの到達確認とは別）'+command,
   messageEn:'Endpoint routing: '+result.state+' (saved settings checked. Reachability from the AI still needs verification.)'+command}};
  }
  if(op==='copy'){
   if(this.mode!=='setup'||typeof value!=='string')throw fail('READ_DENIED');
   const t=this.transport==='local'?'local':this.selected;if(!['local','tunnel','https'].includes(t))throw fail('TRANSPORT_REQUIRED');
   if(t==='tunnel'){const r=check(await call('tunnel-settings'));if(r.state!=='READY')throw fail('TUNNEL_SETUP_REQUIRED');}
   if(t==='https'&&(!this.ctx.participantId||this.ctx.newTarget))throw fail('SAVE_ENDPOINT_FIRST');
   if(!await this.ensure(value))return {ok:true,cancelled:true};const {p}=await this.target();
   const english=this.s.displayLanguage?.language==='en';
   const g=check(await readConnectionGuide({section:selectedSection(english?'en':'ja',t)}));
   if(t==='https')return remote.copyConnection(parent,call,this.ctx,g);
   if(p.credentialMode==='profile'&&t!=='local')throw fail('PROFILE_REQUIRES_EXPLICIT_ROTATE');
   const byCode=p.credentialMode==='code';
   const instructions=byCode ? (english
    ? 'Paste once into the intended conversation for this AI and role. The credential can remain in the conversation. The clipboard is no longer needed after pasting.'
    : '対象AIの担当会話に一度だけ貼り付けてください。資格は会話に残る場合があります。貼り付け後はクリップボードを使い続ける必要はありません。')
    : (english?'Copy launch information for the existing profile and role.':'既存のprofileと役割を使う起動情報をコピーします。');
   const copyLabel=byCode && t==='local'
    ? (english?'Copy instructions for this local stdio conversation':'この会話に渡す接続案内をコピー（ローカルstdio）')
    : english?(byCode?'Copy connection credential':'Copy launch information'):(byCode?'接続資格をコピー':'起動情報をコピー');
   if(!await remote.consent(parent,p.name+' / '+(english?p.role:roles[p.role]),instructions,copyLabel,
    english?'en':'ja',english?'Cancel copy':undefined))return {ok:true,cancelled:true};
   await this.target();check(await call('role-instruction-copy',{participantId:this.ctx.participantId,expectedAuthorizationRevision:this.ctx.authorizationRevision,transport:t,expectedContentDigest:g.contentDigest}));this.setMessage('接続情報をコピーしました。'+p.name+' のチャットに貼り付けてください。','Connection instructions copied for '+p.name+'.');return {ok:true,copied:true};
  }
  throw fail('READ_DENIED');
 }
}
async function open(s,ctx){
 if(!roles[ctx.role]||!['setup','confirm','revoke','guide'].includes(ctx.intent))throw fail('INVALID_INPUT');
 const f=new Flow(s,ctx);if(ctx.participantId)await f.target();
 if(ctx.intent==='guide'){
  const language=s.displayLanguage?.language;
  const g=check(await readConnectionGuide({section:selectedSection(language,'index')}));
  const request=JSON.stringify({section:selectedSection(language,'capability'),expectedContentDigest:g.contentDigest});
  const introduction=language==='en'
   ?'\nIntended role: '+ctx.role+'\nChoose the connection method from your own capabilities. To obtain another section, give the Operator a request such as '+request+'.'
   :'\n担当する役割：'+roles[ctx.role]+'\nあなた自身の能力と環境から方式を判断してください。追加節が必要なら '+request+' の形で本人へ指定してください。';
  require('electron').clipboard.writeText(guideText(g)+introduction);
 }
 const {BrowserWindow,ipcMain}=require('electron'),path=require('node:path'),{pathToFileURL}=require('node:url');
 const file=path.join(__dirname,'../renderer/connection.html'),url=pathToFileURL(file).href;
 const w=new BrowserWindow({parent:s.window,modal:true,width:880,height:820,show:false,webPreferences:{preload:path.join(__dirname,'../connection-preload.cjs'),contextIsolation:true,sandbox:true,nodeIntegration:false,webSecurity:true,partition:'connection-'+require('node:crypto').randomUUID()}});f.parent=w;w.setMenu(null);
 registerLanguageWindow(w,url);
 const wc=w.webContents;wc.setWindowOpenHandler(()=>({action:'deny'}));wc.on('will-navigate',e=>e.preventDefault());wc.on('will-attach-webview',e=>e.preventDefault());wc.session.setPermissionRequestHandler((_w,_p,cb)=>cb(false));wc.session.setPermissionCheckHandler(()=>false);wc.session.on('will-download',e=>e.preventDefault());
 let pending=false;
 const handler=async(e,op,value)=>{
  if(w.isDestroyed()||e.sender!==wc||e.senderFrame!==wc.mainFrame||wc.getURL()!==url||pending)throw fail('READ_DENIED');
  if(!['read','section','diagnostic','resolve','continue','select','environment','note','rename','rotate','revoke','revokeOnly','cleanup','start','stop','save','inspect','remove','secret','copy','copyServe'].includes(op))throw fail('READ_DENIED');
  if(['read','diagnostic','resolve','continue','rotate','revoke','revokeOnly','cleanup','start','stop','secret'].includes(op)&&value!==undefined)throw fail('INVALID_INPUT');
  pending=true;s.connectionChildBusy=true;try{return await f.action(op,value);}finally{pending=false;s.connectionChildBusy=false;}
 };
 ipcMain.handle('kmad:connection-flow',handler);const previous=s.connectionChildRefresh;s.connectionChildRefresh=()=>{if(!pending&&!w.isDestroyed())wc.send('kmad:connection-refresh');};
 w.on('focus',()=>s.connectionChildRefresh?.());
 return new Promise((resolve,reject)=>{w.on('closed',()=>{f.closed=true;ipcMain.removeHandler('kmad:connection-flow');s.connectionChildRefresh=previous;resolve();});w.loadFile(file).then(()=>w.show(),e=>{w.destroy();reject(e);});});
}
module.exports={open,Flow,sectionRequest,noteRequest,observation,validObservation,context,holdText,guideText};
