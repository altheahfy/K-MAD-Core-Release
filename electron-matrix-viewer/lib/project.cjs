'use strict';
const path=require('node:path'),fs=require('node:fs/promises'),{spawn}=require('node:child_process');
const {decode,validate}=require('./wire.cjs');
const ROOT=path.resolve(__dirname,'../..'),HOST=path.join(ROOT,'kmad_core/project_host.py');
const fail=code=>Object.assign(new Error(code),{code});
function decisionName(documentPath){
 const name=path.basename(documentPath).replace(/\s+/g,' ').trim();
 return name.length>80?name.slice(0,35)+'…'+name.slice(-44):name;
}

function stageQuestion(stage,documentPath,revision){
 return decisionName(documentPath)+(stage==='plan'?' のPlan案 r'+revision+'をFIXしますか？':' の設計 r'+revision+'を実装基礎として承認しますか？');
}
function decisionQuestion(action,project,revision,counts,count,reason){
 const label={'assessment-batch':'この評価を確定','feedback':'成果の反映を確定','outcome-establish':'このOutcomeを採用','outcome-replace':'このOutcomeへ置換','outcome-reaffirm':'このOutcomeを再確認','outcome-cancel':'このOutcomeを取り消す'}[action];
 return {message:label+'しますか？',detail:project+'\n案／対象 r'+revision+(counts?'\nこの版の全'+count+' Cell\nGAP '+counts.gap+' / ACHIEVED '+counts.achieved+' / UNASSESSED '+counts.unassessed:'')+'\n'+reason+'\n全内容・根拠は'+(counts?'Matrix':'Cognitive Update Panel')+'で確認してください。',buttons:[label,'中止']};
}

class PrivateHost{
 constructor(python,sessionPath,instance){this.instance=instance;this.python=python;this.path=sessionPath;this.id=0;this.pending=new Map();this.queue=[];this.inFlight=null;this.buffer=Buffer.alloc(0);this.dead=false;}
 async start(){
  const root=this.instance?.slot==='preview'?this.instance.installRoot:ROOT;
  const host=root===ROOT?HOST:path.join(root,'kmad_core','project_host.py');
  const options=this.instance?.slot==='preview'?['-I','-B']:['-I'];
  this.child=spawn(this.python,[...options,host],{cwd:root,shell:false,windowsHide:true,stdio:['ignore','pipe','pipe','pipe']});
  const ready=this.wait(0);
  this.child.on('error',()=>this.stop('HOST_START_FAILED'));
  this.child.on('exit',()=>this.stop('HOST_OFFLINE'));
  this.child.stdio[3].on('error',()=>this.stop('HOST_CHANNEL_FAILED'));
  this.child.stderr.on('data',()=>{});
  this.child.stdout.on('data',chunk=>{
   this.buffer=Buffer.concat([this.buffer,chunk]);
   if(this.buffer.length>24*1024*1024)return this.stop('SIZE_LIMIT');
   let at;while((at=this.buffer.indexOf(10))>=0){
    const line=this.buffer.subarray(0,at);this.buffer=this.buffer.subarray(at+1);
    try{
     const r=JSON.parse(line.toString('utf8')),p=this.pending.get(r.id);
     if(!p)throw fail('HOST_PROTOCOL');
     if(p.expired){this.pending.delete(r.id);this.inFlight=null;this.drain();continue;}
     // Reuse the configured Viewer's strict wire validator and integer projection.
     if(r.result?.cognition){
      const b=decode(line).result.cognition;
      const i=b.upstream.identity;
      r.result.cognition.upstream=validate(b.upstream,Number(b.httpStatus),{
       instanceId:i.instanceId,definitionSource:i.definitionSource,components:i.components});
     }
     this.pending.delete(r.id);clearTimeout(p.timer);
     if(r.id===0&&!r.ok)p.reject(fail(r.error?.code||'HOST_START_FAILED'));
     else p.resolve(r.id===0?r:r.result);
     if(r.id!==0){this.inFlight=null;this.drain();}
    }catch{this.stop('HOST_PROTOCOL');}
   }
  });
  this.child.stdio[3].write(JSON.stringify({sessionPath:this.path,ownerPid:process.pid,...(this.instance?{slot:this.instance.slot,instanceId:this.instance.instanceId}:{})})+'\n');
  return await ready;
 }
 wait(id,{readOnly=false,timeoutMs=20000}={}){
  return new Promise((resolve,reject)=>{
   const timer=setTimeout(()=>{
    if(!readOnly){this.stop('COMMIT_UNKNOWN');return;}
    // The wire still owns this ID until the Host drains the read.
    this.pending.set(id,{expired:true});
    reject(fail('READ_TIMEOUT'));
   },timeoutMs);
   this.pending.set(id,{resolve,reject,timer});
  });
 }
 call(operation,args={},options={}){
  if(this.dead)return Promise.reject(fail('HOST_OFFLINE'));
  const {background=false,readOnly=background,urgent=false,timeoutMs=20000}=options;
  const key=background?JSON.stringify([operation,args]):null;
  if(key!==null){
   const duplicate=[this.inFlight,...this.queue].find(job=>job?.key===key);
   if(duplicate)return duplicate.promise;
  }
  const id=++this.id,input=JSON.stringify({id,operation,arguments:args})+'\n';
  if(Buffer.byteLength(input)>4*1024*1024)return Promise.reject(fail('SIZE_LIMIT'));
  const job={id,input,operation,key,background,readOnly,urgent,timeoutMs};
  job.promise=new Promise((resolve,reject)=>{
   job.resolve=resolve;job.reject=reject;
   job.queuedTimer=setTimeout(()=>{
    this.queue=this.queue.filter(item=>item!==job);
    reject(fail('HOST_BUSY_NOT_SENT'));
   },60000);
  });
  if(urgent)this.cancelBackground();
  this.queue.push(job);
  this.drain();
  return job.promise;
 }
 cancelBackground(){
  this.queue=this.queue.filter(job=>{
   if(!job.background)return true;
   clearTimeout(job.queuedTimer);
   job.reject(fail('REFRESH_REQUIRED'));
   return false;
  });
 }
 drain(){
  if(this.dead||this.inFlight||!this.queue.length)return;
  let next=this.queue.findIndex(job=>job.urgent);
  if(next<0)next=this.queue.findIndex(job=>!job.background);
  const job=this.queue.splice(next<0?0:next,1)[0];
  clearTimeout(job.queuedTimer);
  this.inFlight=job;
  const pending=this.wait(job.id,job);
  pending.then(result=>{
   if(this.instance?.slot==='development'&&result?.ok&&
      (job.operation==='remote-settings'||job.operation.startsWith('tunnel-')))result={...result,manualOnly:true};
   job.resolve(result);
  },job.reject);
  this.child.stdio[3].write(job.input);
 }
 stop(code='HOST_CLOSED'){
  if(this.dead)return;this.dead=true;
  for(const p of this.pending.values()){
   if(p.expired)continue;
   clearTimeout(p.timer);p.reject(fail(code));
  }
  this.pending.clear();
  for(const job of this.queue){clearTimeout(job.queuedTimer);job.reject(fail(code));}
  this.queue.length=0;this.inFlight=null;
  this.child?.stdio[3]?.end();
  this.child?.kill();
 }
}

class ProjectSession{
 constructor(connection,window,onChange,reviewWindow){
  this.instance=connection.instance;
  this.previewStatus=this.instance?.preview??null;
  if(this.instance){
   this.label={stable:'安定版',development:'開発版',preview:'Preview'}[this.instance.slot];
   window.on('page-title-updated',event=>event.preventDefault());
   window.setTitle('Core — '+this.label);
  }
  this.window=window;this.python=connection.python;this.onChange=onChange;this.reviewWindow=reviewWindow;
  this.busy=false;this.alive=true;this.generation=0;this.last=null;this.preferenceNotice='';
 }
 async start(){
  const {app}=require('electron');this.userData=app.getPath('userData');
  if(this.instance){
   if(!require('./instance.cjs').same(this.userData,this.instance.userData))throw fail('SETUP_REQUIRED');
  }else await fs.mkdir(this.userData,{recursive:true});
  const legacySessionPath=path.join(this.userData,'project-session.json');
  this.preferences=path.join(this.userData,'project-preferences.json');
  this.host=new PrivateHost(this.python,legacySessionPath,this.instance);
  const bootstrap=await this.host.start(),{dialog}=require('electron');
  if(this.instance&&(bootstrap.runtimePreview?.required!==false||bootstrap.sessionPath!==this.instance.sessionPath)){
   this.host.stop();throw fail('SETUP_REQUIRED');
  }
  let acceptMigration=false;
  if(bootstrap.runtimePreview?.required){
   const p=bootstrap.runtimePreview;
   const answer=await dialog.showMessageBox(this.window,{type:'warning',message:'共有接続データの保存先を移行します',detail:'移行元: '+p.source+'\n移行先: '+p.destination+'\n登録数: '+p.participantCount+'\nInstallation: '+(p.installationId||'未登録')+'\n\n作業を保存し、既存のMCPセッションを終了してから進めてください。役割コード・担当者・履歴を保持し、元データは削除しません。移行後は各clientの公式手順で接続先を一度更新し、再起動します。\nAIアプリ内に分岐した保存先は統合・削除しません。そこにだけある登録や履歴は引き継がれません。',buttons:['セッション終了を確認して移行','中止'],defaultId:1,cancelId:1});
   if(answer.response!==0){this.host.stop();throw fail('RELOCATION_CANCELLED');}
   acceptMigration=true;
  }
  const started=this.check(await this.host.call('runtime-start',{acceptMigration}));
  if(this.instance&&started.sessionPath!==this.instance.sessionPath){this.host.stop();throw fail('SETUP_REQUIRED');}
  this.sessionPath=started.sessionPath;
  if(this.previewStatus){
   await this.refreshPreview();
   this.previewTimer=setInterval(()=>this.refreshPreview().catch(()=>{}),1000);
  }
  if(started.reopenError)await dialog.showMessageBox(this.window,{type:'warning',message:'保存先の移行後、Projectを開き直してください',detail:started.reopenError+'\n既存Projectと資格は保持しています。File → Openから同じProjectを開いてください。'});
  await require('./connection-menu.cjs').refresh(this);
  this.window?.on('focus',()=>{if(!this.busy&&!this.shuttingDown&&this.alive)require('./connection-menu.cjs').refresh(this,{boundary:true}).catch(()=>{});});
  this.pollTunnel();this.tunnelTimer=setInterval(()=>this.pollTunnel(),5000);
 }
 invalidate(){this.generation++;this.revisionAbort?.abort();this.decisionAbort?.abort();this.planAbort?.abort();}
 close(){this.alive=false;clearInterval(this.tunnelTimer);clearInterval(this.previewTimer);this.invalidate();this.host?.stop();}
 async refreshPreview(){
  if(!this.alive||this.shuttingDown||this.safetyIntent||this.previewPolling||!this.previewStatus||this.host.dead)return;
  this.previewPolling=true;
  try{
   const previous=this.previewStatus.active;
   this.previewStatus=this.check(await this.host.call('preview-status',{},{background:true}));
   if(previous!==this.previewStatus.active){
    this.installMenu();
    this.notify('preview-status');
   }
  }finally{this.previewPolling=false;}
 }
 async pollTunnel(){
  if((this.busy&&(!this.connectionChildRefresh||this.connectionChildBusy))||this.tunnelPolling||this.shuttingDown||this.safetyIntent||!this.alive||this.host?.dead)return;
  this.tunnelPolling=true;
  try{
   const r=this.check(await this.host.call('tunnel-settings',{},{background:true}));
   this.tunnelState=r.state;
   const labels={STOPPED:'停止中',STARTING:'起動中',READY:'Remote待機中',RECONNECTING:'再接続中',STOPPING:'停止処理中',NEEDS_ATTENTION:'要確認・接続停止'};
   const label='Tunnel: '+(labels[r.state]||'状態未確認');
   if(this.tunnelLabel!==label){this.tunnelLabel=label;}
   if(r.state==='NEEDS_ATTENTION'&&!this.tunnelNotified){
    this.tunnelNotified=true;
    const {dialog}=require('electron');await dialog.showMessageBox(this.window,{type:'warning',message:'Tunnelの自動接続を止めました',detail:'Connection → 対象役割 → AI接続設定 → 新しいAIを接続する → リモート接続（Remote MCP） → リモート接続環境の設定 → Tunnelで状態と必要な操作を確認してください。Coreのローカル操作は続けられます。'});
   }else if(r.state!=='NEEDS_ATTENTION')this.tunnelNotified=false;
  }catch{if(this.alive&&!this.shuttingDown){this.tunnelLabel='Tunnel: 状態未確認';}}
  finally{try{if(this.alive&&!this.shuttingDown){await require('./connection-menu.cjs').refresh(this,{boundary:false});}}finally{this.tunnelPolling=false;}}
 }
 async shutdownTunnel(){
  this.shuttingDown=true;clearInterval(this.tunnelTimer);
  try{
   let r=this.check(await this.host.call('tunnel-shutdown',{},{urgent:true}));
   const until=Date.now()+31000;
   while(r.state==='STOPPING'&&Date.now()<until){
    await new Promise(resolve=>setTimeout(resolve,200));
    r=this.check(await this.host.call('tunnel-settings',{},{urgent:true,readOnly:true}));
   }
  }catch{/* Host exit closes the non-inherited Job handle, including crash paths. */}
 }
 async shutdownRemote(){
  const {dialog}=require('electron');
  const observed=value=>{const r=this.check(value);if(typeof r.stopping!=='boolean'||!Number.isSafeInteger(r.activeWorkers)||r.activeWorkers<0)throw fail('REMOTE_STATE_UNAVAILABLE');return r;};
  const oldTitle=this.window.getTitle?.();this.window.setTitle?.('Core — 接続の停止処理中');
  try{
   let r=observed(await this.host.call('remote-stop',{preserveIntent:true},{urgent:true}));const until=Date.now()+40000;
   while((r.stopping||r.activeWorkers)&&Date.now()<until){
    await new Promise(resolve=>setTimeout(resolve,200));
    r=observed(await this.host.call('remote-settings',{},{urgent:true,readOnly:true}));
   }
   if(!r.stopping&&!r.activeWorkers)return true;
  }catch{/* Unknown results remain unknown, including a lost host. */}
  finally{if(oldTitle&&!this.window.isDestroyed?.())this.window.setTitle?.(oldTitle);}
  const answer=await dialog.showMessageBox(this.window,{type:'warning',message:'接続の停止完了を確認できません',
   detail:'既定は終了保留です。停止要求は取り消されません。現在の受付は停止要求済みです。次回Core起動時は保存されたHTTPS復元設定に従います。終了する場合、応答未受領の書込みはUNKNOWNです。再開後に元のoperationId/callIdで結果を照会し、自動再送しないでください。',
   buttons:['終了を保留','結果不明の可能性を確認して終了'],defaultId:0,cancelId:0});
  return answer.response===1;
 }
 notify(reason='invalidated'){
  if(reason==='saved'&&this.busy){this.savedNotice=true;return;}
  const e=this.last?.expected;
  const identity=e?Object.fromEntries(['sessionId','routingEpoch','documentId','workspaceId','projectId'].map(k=>[k,e[k]])):null;
  this.onChange({reason,identity});
 }
 view(){
  if(this.transition)return Promise.reject(fail('PROJECT_TRANSITION'));
  const next=(this.viewQueue||Promise.resolve()).catch(()=>{}).then(()=>this.readView());
  this.viewQueue=next;return next;
 }
 async readView(){
  if(this.transition||this.safetyIntent)throw fail('PROJECT_TRANSITION');
  const g=this.generation;let value;
  try{value=await this.host.call('view',{},{background:true});}catch(e){value={ok:false,mode:this.last?.mode||'blocked',error:{code:e.code||'HOST_OFFLINE'}};}
  if(!this.alive||g!==this.generation)throw fail('REFRESH_REQUIRED');
  if(!value.ok&&this.lastDecision){
   try{const r=await this.host.call('decision-status',this.lastDecision,{background:true});if(r.ok&&r.effect&&r.evidenceAvailable)value.decisionRecovery='採用済み・表示復旧中';}catch{}
  }
  if(this.decisionWatch){
   const w=this.decisionWatch,d=value.decisionView,q=d?.[w.kind+'Proposal'];
   if(!value.ok||!d||JSON.stringify(d.identity)!==JSON.stringify(w.identity)||
      (w.ref&&(JSON.stringify(q?.proposalRef)!==JSON.stringify(w.ref)||q.status!=='PROPOSED'||q.basis!=='CURRENT'))||
      (w.kind==='outcome'&&JSON.stringify(d.authority.currentRef)!==JSON.stringify(w.authority)))this.decisionAbort?.abort();
  }
  if(this.instance)this.window.setTitle('Core — '+this.label+' — '+(value.documentPath?path.basename(value.documentPath):'Project未確認'));
  this.last=value;this.updateSave(value);return {...value,preview:this.previewStatus,preferenceNotice:[this.connectionNotice,this.preferenceNotice].filter(Boolean).join(' / ')};
 }
 async transitionCall(op,args){
  const navigation=['open','new','import','close'].includes(op);
  this.transition=true;this.invalidate();this.notify(navigation?'transition-start':'invalidated');
  try{return await this.host.call(op,args);}
  finally{this.transition=false;this.invalidate();if(navigation)this.savedNotice=false;if(this.alive)this.notify(navigation?'transition-end':'invalidated');}
 }
 async commonRevision(v){
  const equal=(a,b)=>!!a&&!!b&&['kind','id','revision','digest'].every(k=>a[k]!=null&&a[k]===b[k]);
  const rows=(v.workData.presentation?.comparisons||[]).filter(x=>x.stage==='matrix-revision');
  if(rows.length!==1)throw fail(rows.length?'REVIEW_PROJECTION_INVALID':'NO_CURRENT_PROPOSAL');
  const comparison=rows[0];if(!comparison.valid||!comparison.afterMatrix)throw fail('REVIEW_REQUIRED');
  const ref=comparison.subjectRef,r=await this.commonRead(ref),record=r.record;
  if(!equal(record.ref,ref)||record.body.stage!=='matrix-revision'||record.body.action==='withdraw'||record.approvalRecorded||!record.ruleSet?.rules)throw fail('REVIEW_REQUIRED');
  const g=this.generation,frame=this.window.webContents.mainFrame,url=this.window.webContents.getURL(),controller=new AbortController();
  let child=null,childReady=false,stopped=false,pending=Promise.resolve(),watching=false,timer=null,submitted=false,answerResolve;
  const allowed=[];const collect=x=>{if(!x||typeof x!=='object')return;if(['kind','id','revision','digest'].every(k=>Object.hasOwn(x,k))){if(!allowed.some(r=>equal(r,x)))allowed.push(x);return;}for(const v of Object.values(x))collect(v);};collect(record);collect(r.documents);
  const evaluations=[];for(const e of record.evaluationRefs||[]){const value=await this.commonRead(e);if(!equal(value.record?.ref,e)||!equal(value.record.body.subjectRef,ref))throw fail('REVIEW_REQUIRED');evaluations.push(value);collect(value.record);}
  const valid=()=>!stopped&&!controller.signal.aborted&&this.alive&&!this.transition&&g===this.generation&&!this.window.isDestroyed()&&frame===this.window.webContents.mainFrame&&url===this.window.webContents.getURL()&&(!childReady||!child.isDestroyed());
  const abort=()=>{controller.abort();answerResolve?.(null);};
  const initial=this.check(await this.host.call('work-preview',{subjectRef:ref,operatorResults:[]})).preview;
  if(!Array.isArray(initial.operatorChecks))throw fail('REVIEW_REQUIRED');
  const checks=initial.operatorChecks;
  if(!initial.clearance&&(!checks.length||(initial.issues||[]).some(i=>!checks.some(c=>i.path==='/conditions/'+c.conditionId))))throw fail('REVIEW_REQUIRED');
  const context={valid,abort:()=>{if(childReady)abort();},read:async args=>{if(!valid()||!allowed.some(r=>equal(r,args.ref)))throw fail('READ_DENIED');const result=await this.action('work-read',args);if(!valid())throw fail('READ_DENIED');return result;},submit:async args=>{
   if(!valid()||submitted||!checks.length||!equal(args.subjectRef,ref)||!Array.isArray(args.operatorResults)||args.operatorResults.length!==checks.length||new Set(args.operatorResults.map(x=>x.conditionId)).size!==checks.length||args.operatorResults.some(x=>!checks.some(c=>c.conditionId===x.conditionId&&c.conditionDigest===x.conditionDigest)))throw fail('READ_DENIED');
   submitted=true;answerResolve(args.operatorResults);return {ok:true};
  },preserve:args=>{
   if(!valid()||!equal(args.subjectRef,ref))throw fail('READ_DENIED');
   return this.action('preview-recovery',args);
  }};
  const input=new Promise(resolve=>answerResolve=resolve);
  try{
   this.revisionAbort=controller;child=await this.reviewWindow({ok:true,mode:'draft',content:comparison.afterMatrix,review:true,documentPath:v.documentPath,expected:v.expected,preview:v.preview,
    revisionReview:{comparison,subject:record,documents:r.documents,evaluations,operatorChecks:checks}},context);childReady=true;
   child.once('closed',abort);child.webContents.once('render-process-gone',abort);child.webContents.once('did-start-navigation',abort);this.window.once('closed',abort);
   let operatorResults=[];if(checks.length){operatorResults=await input;if(!operatorResults||!valid())return;}
   if(!valid())throw fail('REFRESH_REQUIRED');
   const args={subjectRef:ref,operatorResults};let p=this.check(await this.host.call('work-preview',args)).preview;
   if(!p.clearance||!valid())throw fail('REVIEW_REQUIRED');
   const watch=async()=>{if(!valid())return;try{const q=this.check(await this.host.call('work-preview',args)).preview;if(!q.clearance||q.previewDigest!==p.previewDigest)abort();}catch{abort();}};
   timer=setInterval(()=>{if(watching)return;watching=true;pending=watch().finally(()=>{watching=false;});},1500);
   const reviewer=evaluations.find(e=>e.record.body.evaluationKind==='independent-review')?.record.body.writer;
   const contributors=record.body.contributors||[];const rules=record.ruleSet;
   const {dialog}=require('electron');
   const result=await dialog.showMessageBox({type:'warning',signal:controller.signal,
    message:'この版のMatrix改訂を採用しますか？',detail:comparison.afterMatrix.name+'\n'+v.documentPath+
    '\n案 r'+ref.revision+' / '+p.previewDigest.slice(0,16)+
    '\n移行対象 '+comparison.mapping.length+'交点 / reviewer '+(typeof reviewer==='string'?reviewer:JSON.stringify(reviewer??'未記録'))+' / contributors '+contributors.map(x=>typeof x==='string'?x:JSON.stringify(x)).join(', ')+
    '\nRule '+rules.id+'@'+rules.revision+' / '+record.body.ruleSetRef+
    '\n経路観測は未記録。保存された帰属・非寄与の申告を比較画面で確認してください。\nラベル・接続は独立性の認証ではありません。\n比較画面を読み、原応答・実際の非寄与・関連/除外判断・旧指摘処置を確認してください。確認できない場合は中止。採用はこれらを確認した一回の最終意思です。',buttons:['この版を採用','中止'],defaultId:1,cancelId:1});
   clearInterval(timer);timer=null;await pending;
   if(result.response!==0||!valid())return;
   const fresh=this.check(await this.host.call('work-preview',args)).preview;
   if(!valid()||!fresh.clearance||fresh.previewDigest!==p.previewDigest)throw fail('REVIEW_STALE');
   this.check(await this.host.call('work-confirm',{operationId:fresh.operationId,previewDigest:fresh.previewDigest}));this.invalidate();this.notify('saved');
  }finally{stopped=true;clearInterval(timer);abort();await pending;this.revisionAbort=null;this.window.removeListener('closed',abort);if(child&&!child.isDestroyed())child.close();if(this.alive)await this.view();}
 }
 async commonRead(ref,view){
  let offset=0,digest=null,text='';
  for(;;){
   const r=this.check(await this.host.call('work-read',{ref,...(view?{view}:{}),...(digest?{readPage:{offset,contentDigest:digest}}:{})}));
   if(!r.page){if(offset)throw fail('READ_PAGE_MISMATCH');return r;}
   const p=r.page;if(p.offset!==offset||(digest&&digest!==p.contentDigest))throw fail('READ_PAGE_MISMATCH');
   digest=p.contentDigest;text+=p.text;if(p.complete)return JSON.parse(text);
   if(!Number.isInteger(p.nextOffset)||p.nextOffset<=offset)throw fail('READ_PAGE_MISMATCH');offset=p.nextOffset;
  }
 }
 async commonConfirmation(p,v,lifecycle=false){
  const equal=(a,b)=>!!a&&!!b&&['kind','id','revision','digest'].every(k=>a[k]!=null&&a[k]===b[k]);
  if(!v.documentPath||!v.expected||!v.workData?.presentation)throw fail('INVALID_CONFIRMATION_TARGET');
  const english=this.displayLanguage?.language==='en';
  const domain=v.workData.presentation,options={type:'question',defaultId:1,cancelId:1};
  let record,documents,body;
  if(!lifecycle){
   const r=await this.commonRead(p.subjectRef,v.planAgreement||v.limitedConfirmation?'snapshot':undefined);
   record=r.record;documents=r.documents;body=record?.body;
   if(!equal(record?.ref,p.subjectRef)||body?.stage!==p.stage||body.action==='withdraw'||!Array.isArray(body.conditions)||!Array.isArray(record.conditionText))throw fail('INVALID_CONFIRMATION_TARGET');
   const canonical=x=>Array.isArray(x)?x.map(canonical):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])])):x;
   if(require('node:crypto').createHash('sha256').update(JSON.stringify(canonical(body.conditions))).digest('hex')!==p.conditionsDigest)throw fail('NATIVE_PREVIEW_STALE');
   if(!Array.isArray(p.evaluationRefs)||!v.limitedConfirmation&&(!Array.isArray(record.evaluationRefs)||record.evaluationRefs.length!==p.evaluationRefs.length||p.evaluationRefs.some(r=>!record.evaluationRefs.some(x=>equal(x,r)))))throw fail('NATIVE_PREVIEW_STALE');
  }
  if(p.stage==='plan'&&!lifecycle){
   const [shown, bound]=[v.planAgreement||record.planAgreement,p.planAgreement];
   const fields=['bindingRef','agreementRef','discussedSubjectRef','subjectRef'];
   if(shown?.state!=='current'||bound?.state!=='current'||!equal(bound.subjectRef,p.subjectRef)||
      !fields.every(key=>equal(shown[key],bound[key]))||
      !['agreementText','reflectionText'].every(key=>typeof shown[key]==='string'&&shown[key].trim())){
    throw fail('NATIVE_PREVIEW_STALE');
   }
   const conditions=body.conditions,rows=record.conditionText;
   if(rows.length!==conditions.length||conditions.some(c=>!rows.some(r=>r.conditionId===c.conditionId&&r.conditionDigest===c.conditionDigest&&typeof r.text==='string')))throw fail('INVALID_CONFIRMATION_CHECK');
   const special=conditions.filter(c=>c.assessor!=='author'||c.due!=='implementation'||c.applicability.state!=='applies'||c.evidenceMode!=='recorded-result');
   const specialCount='特殊条件 '+special.length+'件（'+Math.min(3,special.length)+'件を表示'+(special.length>3?'、他'+(special.length-3)+'件は条件欄':'')+'）。';
   options.message=stageQuestion('plan',v.documentPath,p.subjectRef.revision);
   options.detail='確認条件 '+conditions.length+'件（通常 '+(conditions.length-special.length)+'件）。'+specialCount+'通常は作者が実装までに技術試験を行い、独立レビューで評価します。\n'+special.slice(0,3).map(c=>rows.find(r=>r.conditionId===c.conditionId).text.slice(0,80)+'：独立した合格条件欄は未記録。要件本文を参照 ／ '+({author:'作者',reviewer:'レビュアー',operator:c.evidenceMode==='operator-use'?'本人試用':'本人'}[c.assessor]||c.assessor)+' ／ '+({'matrix-revision':'Matrix改訂まで',assessment:'評価まで',outcome:'Outcomeの判断まで',plan:'Plan審査まで',design:'設計審査まで',implementation:'実装まで',completion:'完了まで',feedback:'成果の反映まで'}[c.due]||'未確認')+' ／ '+({applies:'適用','not-applicable':'対象外',unknown:'未確認'}[c.applicability.state]||'未確認')+' ／ '+({'recorded-result':'実行結果の記録','observed-result':'観測結果の記録','operator-use':'本人による試用'}[c.evidenceMode]||'記録方式未記録')).join('\n')+'\n条件の全文は、この版の詳細の「条件」欄で確認できます。';
   options.buttons=['この版をFIX','中止'];options.noLink=true;
   const revision=equal(shown.discussedSubjectRef,shown.subjectRef)?'同じ版':'協議した案から改版';
   options.planAgreement={
    status:'現行案への結合を確認。協議した案 r'+shown.discussedSubjectRef.revision+
     '／FIX対象 r'+shown.subjectRef.revision+'（'+revision+'）',
    agreementText:shown.agreementText,reflectionText:shown.reflectionText
   };
   if(english){
    options.message='FIX Plan r'+p.subjectRef.revision+'?\n'+v.documentPath;
    options.detail=conditions.length+' confirmation conditions ('+(conditions.length-special.length)+' standard and '+special.length+' special). The Author performs routine technical tests by Implementation. Read the exact conditions for this revision before deciding.\n'+
     special.slice(0,3).map(c=>rows.find(r=>r.conditionId===c.conditionId).text.slice(0,80)+' / Assessor: '+c.assessor+' / Due: '+c.due+' / '+c.applicability.state+' / '+c.evidenceMode).join('\n');
    options.buttons=['FIX this revision','Cancel'];
    options.planAgreement.status='Agreement binding verified. Discussed proposal r'+shown.discussedSubjectRef.revision+' / FIX target r'+shown.subjectRef.revision+'.';
    options.language='en';
   }
  }else if(p.stage==='design'&&!lifecycle){
   options.message=stageQuestion('design',v.documentPath,p.subjectRef.revision);options.buttons=['この設計を承認','中止'];options.noLink=true;
   if(english){options.message='Approve Design r'+p.subjectRef.revision+'?\n'+v.documentPath;options.buttons=['Approve this Design','Cancel'];}
  }else if(['implementation','completion'].includes(p.stage)&&!lifecycle){
   if(!Array.isArray(p.operatorChecks))throw fail('INVALID_CONFIRMATION_CHECK');
   const conditions=p.operatorChecks.map(c=>{const x=body.conditions.find(x=>x.conditionId===c.conditionId&&x.conditionDigest===c.conditionDigest);if(!x||typeof c.requirement!=='string')throw fail('INVALID_CONFIRMATION_CHECK');return x;});
   const use=conditions.some(c=>c.evidenceMode==='operator-use');
   const helper=require('./'+p.stage+'-confirmation.cjs');let revision=p.subjectRef.revision;
   if(p.stage==='completion'){
    const checks=[];for(const ref of p.evaluationRefs){const e=(await this.commonRead(ref,'snapshot')).record;if(!equal(e.ref,ref)||!equal(e.body.subjectRef,p.subjectRef))throw fail('INVALID_CONFIRMATION_TARGET');if(e.body.evaluationKind==='b-check')checks.push(e.ref);}
    if(checks.length!==1)throw fail('INVALID_CONFIRMATION_TARGET');revision=checks[0].revision;options.noLink=true;
   }
   if(!Number.isInteger(revision)||revision<1)throw fail('INVALID_CONFIRMATION_TARGET');
   options.message=helper.displayQuestion(v.documentPath,revision);options.detail=helper.displayNotice(use);
   if(use)options.detail+='\n手順・期待結果の独立欄は未記録。要件本文で確認してください。';
   else if(conditions.length)options.detail+='\n本人確認条件は、この版の詳細の要件本文で確認してください。';
   options.buttons=p.stage==='implementation'?['承認する','今は承認しない']:['COMPLETEを確定する','戻る'];
   if(english){
    const implementation=p.stage==='implementation';
    options.message=implementation?'Approve Implementation r'+p.subjectRef.revision+'?\n'+v.documentPath:
     'Mark Completion r'+p.subjectRef.revision+' COMPLETE?\n'+v.documentPath+'\nB-check r'+revision;
    options.detail=(implementation?'Accept the submitted Actual and approve this implementation revision. Completion is a separate decision.':'Decide final completion for this revision.')+
     (conditions.length?'\nVerify the Operator conditions for this revision.' :'')+
     (use?' Read each requirement for the procedure and expected result before confirming actual use.':'');
    options.buttons=implementation?['Approve implementation','Go back']:['Confirm COMPLETE','Go back'];
   }
  }else{
   const stage=lifecycle?'outcome':p.stage;
   if(!['outcome','assessment','feedback'].includes(stage))throw fail('INVALID_CONFIRMATION_TARGET');
   const project=(domain.matrix?.name||v.content?.name||path.basename(v.documentPath)).slice(0,160);
   let action,revision,reason,counts=null,count;
   if(lifecycle){
    if(!equal(domain.outcome?.outcomeRef,p.outcomeRef)||!['reaffirm','cancel'].includes(p.action))throw fail('NATIVE_PREVIEW_STALE');
    action='outcome-'+p.action;revision=p.outcomeRef.revision;reason=p.action==='reaffirm'?'現在の根拠を確認して同じOutcomeを再確認する':'現在のOutcomeを取り消す';
   }else{
    revision=p.subjectRef.revision;const doc=documents?.[stage];let content;try{content=typeof doc==='string'?JSON.parse(doc):doc;}catch{throw fail('INVALID_CONFIRMATION_TARGET');}
    if(!content||typeof content!=='object')throw fail('INVALID_CONFIRMATION_TARGET');
    reason=typeof content.rationale==='string'?content.rationale.slice(0,360):'総括理由は未記録。各Cellの理由を詳細で確認してください。';
    if(stage==='outcome'){
     if(typeof content.rationale!=='string'||!domain.outcome||domain.outcome.availability==='unavailable')throw fail('INVALID_CONFIRMATION_TARGET');
     action=domain.outcome.outcomeRef?'outcome-replace':'outcome-establish';
    }else{
     const matches=(domain.comparisons||[]).filter(q=>q.stage===stage&&equal(q.subjectRef,p.subjectRef));
     if(matches.length!==1||!matches[0].valid||!Array.isArray(matches[0].entries))throw fail('INVALID_CONFIRMATION_TARGET');
     counts={gap:0,achieved:0,unassessed:0};for(const e of matches[0].entries){if(!Object.hasOwn(counts,e.status))throw fail('INVALID_CONFIRMATION_TARGET');counts[e.status]++;}count=matches[0].entries.length;action=stage==='feedback'?'feedback':'assessment-batch';
    }
   }
   Object.assign(options,decisionQuestion(action,project,revision,counts,count,reason));
   if(english){
    const labels={'outcome-reaffirm':'Reaffirm this Outcome','outcome-cancel':'Cancel this Outcome',
     'outcome-replace':'Adopt this replacement Outcome','outcome-establish':'Adopt this Outcome',
     'assessment-batch':'Adopt this Assessment','feedback':'Apply this Feedback'};
    options.message=labels[action]+' r'+revision+'?\n'+project;
    options.detail=(counts?'Affected cells: '+count+' / Achieved: '+counts.achieved+' / Gap: '+counts.gap+' / Unassessed: '+counts.unassessed+'\n':'')+
     (lifecycle?(p.action==='reaffirm'?'Confirm the same Outcome against its current basis.':'Withdraw the active Outcome.'):reason);
    options.buttons=[labels[action],'Go back'];
   }
  }
  if(p.changeImpact?.satisfied){
   const state={'no-comparison':'比較対象なし','no-impact':'影響なし',impact:'影響あり'}[p.changeImpact.state];
   if(state)options.detail=[options.detail,english?
    'Target r'+p.subjectRef.revision+' / Change-impact record and grounds verified: '+({'no-comparison':'No comparison basis','no-impact':'No impact',impact:'Impact identified'}[p.changeImpact.state]):
    '対象案 r'+p.subjectRef.revision+' ／ 変更影響の評価：'+state+'（記録・根拠の照合済み）'].filter(Boolean).join('\n');
  }
  return options;
 }
 async action(op,args){
  if(op==='preview-recovery'){
   if(!this.previewStatus||!this.alive||this.transition)throw fail('READ_DENIED');
   const key=JSON.stringify([args.expected?.projectId,args.subjectRef]);
   this.previewRecoveryFailures??=new Set();
   const pending=(this.previewRecoveryQueue||Promise.resolve()).then(async()=>{
    try{const result=this.check(await this.host.call(op,args));this.previewRecoveryFailures.delete(key);return result;}
    catch(error){this.previewRecoveryFailures.add(key);throw error;}
   });
   this.previewRecoveryQueue=pending.catch(()=>{});
   return pending;
  }
  if(['work-read','work-list'].includes(op)){
   if(this.transition||!this.alive)throw fail('PROJECT_TRANSITION');
   const g=this.generation,result=this.check(await this.host.call(op,args,{background:true}));
   if(g!==this.generation||!this.alive)throw fail('REFRESH_REQUIRED');return result;
  }
  if(op==='work-eligibility'){
   if(!args||Object.keys(args).sort().join(',')!=='authorization,expected,subjectRef'||!args.expected||!args.authorization)throw fail('INVALID_INPUT');
   if(this.busy||this.transition||!this.alive)throw fail('PROJECT_TRANSITION');
   const g=this.generation;
   const r=this.check(await this.host.call('work-preview',{subjectRef:args.subjectRef,operatorResults:[]},{readOnly:true}));
   const keys=['sessionId','routingEpoch','documentId','workspaceId','projectId'];
   if(g!==this.generation||this.busy||this.transition||!this.alive||
      !keys.every(key=>args.expected[key]!==undefined&&r.confirmation.expected[key]===args.expected[key])||
      !['installationId','revision'].every(key=>args.authorization[key]===r.confirmation.authorization[key]))throw fail('AUTHORIZATION_STALE');
   const {operationId,...preview}=r.preview;
   return {ok:true,preview};
  }
  if(op==='work-decision'||op==='outcome-lifecycle'){
   const lifecycle=op==='outcome-lifecycle';
   const fields=args&&Object.keys(args).sort().join(',');
   const withContext=!lifecycle&&fields==='authorization,expected,operatorResults,subjectRef';
   if(!withContext&&fields!==(lifecycle?'action,outcomeRef':'operatorResults,subjectRef'))throw fail('INVALID_INPUT');
   const previewArgs=withContext?{subjectRef:args.subjectRef,operatorResults:args.operatorResults}:args;
   if(this.busy||this.transition||!this.alive)throw fail('PROJECT_TRANSITION');
   this.busy=true;const g=this.generation;this.decisionAbort=new AbortController();
   const frame=this.window?.webContents?.mainFrame,url=this.window?.webContents?.getURL();
   const releaseLanguage=await this.displayLanguage?.hold();
   try{
    const first=this.check(await this.host.call(lifecycle?'outcome-lifecycle-preview':'work-preview',previewArgs,{readOnly:true,timeoutMs:60000}));
    if(withContext&&(!first.confirmation||
      !['sessionId','routingEpoch','documentId','workspaceId','projectId'].every(key=>args.expected?.[key]!==undefined&&args.expected[key]===first.confirmation.expected[key])||
      !['installationId','revision'].every(key=>args.authorization?.[key]!==undefined&&args.authorization[key]===first.confirmation.authorization[key])))throw fail('AUTHORIZATION_STALE');
    const p=first.preview;
    if(!p.clearance)throw fail('REVIEW_REQUIRED');
    if(g!==this.generation||!this.alive)throw fail('REFRESH_REQUIRED');
    const limited=!lifecycle&&first.confirmation&&['outcome','plan','design','implementation','completion'].includes(p.stage);
    const v=limited?{...first.confirmation,limitedConfirmation:true}:this.check(await this.view());
    const options=await this.commonConfirmation(p,v,lifecycle);
    if(g!==this.generation||!this.alive||this.decisionAbort.signal.aborted)throw fail('REFRESH_REQUIRED');
    const signal=this.decisionAbort.signal;
    const r=await require('./plan-fix.cjs').confirmPlan(this.window,{...options,language:this.displayLanguage?.language},signal);
    if(r.response===0){
     if(g!==this.generation||!this.alive||this.transition||signal.aborted||frame!==this.window?.webContents?.mainFrame||url!==this.window?.webContents?.getURL())throw fail('REFRESH_REQUIRED');
     const latest=this.check(await this.host.call(lifecycle?'outcome-lifecycle-preview':'work-preview',previewArgs,{readOnly:true,timeoutMs:60000}));
     if(withContext&&(!['sessionId','routingEpoch','documentId','workspaceId','projectId'].every(key=>
       first.confirmation.expected[key]===latest.confirmation?.expected?.[key])||
       !['installationId','revision'].every(key=>first.confirmation.authorization[key]===latest.confirmation?.authorization?.[key])))throw fail('NATIVE_PREVIEW_STALE');
     const fresh=latest.preview;
     if(!fresh.clearance||fresh.previewDigest!==p.previewDigest||g!==this.generation||!this.alive||this.decisionAbort.signal.aborted)throw fail('NATIVE_PREVIEW_STALE');
     this.window?.webContents?.send('kmad:decision-progress','recording');
     const saved=this.check(await this.host.call(lifecycle?'outcome-lifecycle-confirm':'work-confirm',
      {operationId:fresh.operationId,previewDigest:fresh.previewDigest},{timeoutMs:60000}));
     this.window?.webContents?.send('kmad:decision-progress','saved');
     this.invalidate();this.notify('saved');
     if(!lifecycle&&fresh.stage==='completion'&&saved.decisionRef?.kind==='decision'){
      return {ok:true,completionDecision:{subjectRef:fresh.subjectRef,decisionRef:saved.decisionRef}};
     }
    }
    return {ok:true,cancelled:r.response!==0};
   }finally{await releaseLanguage?.();this.busy=false;this.decisionAbort=null;}
  }
  if(op==='implementation'){
   if(!args||Object.keys(args).sort().join(',')!=='claimRef,evaluationRef,previewDigest,roundId')throw fail('INVALID_INPUT');
   await this.native(op,args);return {ok:true};
  }
  if(op==='completion'){
   if(!args||Object.keys(args).sort().join(',')!=='bcheckRef,evaluationRef,previewDigest,roundId')throw fail('INVALID_INPUT');
   await this.native(op,args);return {ok:true};
  }
  if(op==='implementation-round'){
   if(!args||Object.keys(args).sort().join(',')!=='expected,roundId')throw fail('INVALID_INPUT');
   this.invalidate();const result=this.check(await this.host.call(op,args));this.notify();return result;
  }
  if(['evidence-history','evidence-page','progress-history','progress-detail','currentness-check'].includes(op)){
   if(this.transition||!this.alive)throw fail('PROJECT_TRANSITION');
   const g=this.generation,result=await this.host.call(op,args,{background:true});
   if(g!==this.generation||!this.alive)throw fail('REFRESH_REQUIRED');
   return result;
  }
  if(['assessment','outcome','plan','design'].includes(op)){
   if(!args||Object.keys(args).join(',')!=='proposalRef')throw fail('INVALID_INPUT');
   await this.native(op,args.proposalRef);return {ok:true};
  }
  if(!args||typeof args!=='object'||Array.isArray(args)||Object.keys(args).length)throw fail('INVALID_INPUT');
  if(op==='view'){try{return await this.view();}catch(e){if(e.code==='PROJECT_TRANSITION')return {ok:false,mode:'blocked',error:{code:e.code}};throw e;}}
  if(!['open','save','info','reaffirm','cancel-outcome'].includes(op))throw fail('READ_DENIED');
  await this.native(op);return {ok:true};
 }
 updateSave(value){const allowed=this.previewStatus?.active!==false;const adopt=this.menu?.getMenuItemById('project-adopt');if(adopt)adopt.enabled=allowed&&value.ok&&value.mode==='draft'&&!value.workData?.upgradeRequired;const item=this.menu?.getMenuItemById('project-save');if(item){item.enabled=allowed&&value.ok&&value.mode==='draft';item.label=value.mode==='adopted'?(this.languageText?.('adoptedSave')??'保存（採用済み・変更なし）'):(this.languageText?.('save')??'保存');}}
 installMenu(){
  const {Menu}=require('electron');const action=op=>()=>this.native(op);
  const text=(key,ja)=>this.languageText?.(key)??ja;
  const english=this.displayLanguage?.language==='en',allowed=this.previewStatus?.active!==false;
  this.menu=Menu.buildFromTemplate([
   {label:'File',submenu:[{label:text('newProject','新しいProject'),enabled:allowed,click:action('new')},{label:text('openProject','開く…'),click:action('open')},
    ...(!this.previewStatus?[{label:text('importDraft','旧Draftを取り込む…'),click:action('import')}]:[]),{id:'project-save',label:text('save','保存'),enabled:false,click:action('save')},
    ...(this.previewStatus?[{label:english?'Export project files…':'成果物を取り出す…',click:action('preview-export')}]:[]),
    {type:'separator'},{label:text('closeProject','Projectを閉じる'),click:action('close')},{label:text('quit','終了'),click:action('quit')}]},
   {label:'View',submenu:[{label:text('refresh','更新'),click:action('refresh')}]},
   {label:'Project',submenu:[{label:text('developmentFolder','開発対象フォルダ… / Development folder…'),enabled:allowed,click:action('target-root')},{id:'project-adopt',label:text('adoptProject','Projectを正式採用…'),enabled:allowed,click:action('adopt')},{label:text('matrixRevision','Matrix改訂を確認…'),enabled:allowed,click:action('revision')},
    ...(this.previewStatus?[{label:english?'Select the approved PortableGit…':'指定のPortableGitを選択…',enabled:allowed,click:action('preview-git')}]:[])]},
   {label:'Connection',submenu:require('./connection-menu.cjs').build(this)},
   ...(this.previewStatus?[{label:english?'Help':'ヘルプ',submenu:[
    {label:english?'Open connection guide folder':'接続ガイドの場所を開く',click:action('preview-guide-folder')},
    {label:english?'Copy first-time instructions for AI':'AIへの初回案内をコピー',click:action('preview-guide-copy')},
    {type:'separator'},
    {label:english?'About K-MAD-Core Preview':'K-MAD-Core プレビューについて',click:action('preview-about')},
   ]}]:[]),
   ...(this.displayLanguage?[this.displayLanguage.menuItem()]:[])]);
  this.window.setMenu(this.menu);
  if(this.last)this.updateSave(this.last);
 }
 async folder(){
  const {app}=require('electron');
  const valid=async candidate=>{
   if(!candidate||!path.isAbsolute(candidate))return undefined;
   const result=await this.host.call('project-folder',{path:candidate});
   return result.ok?result.path:undefined;
  };
  let last;
  try{last=(await require('./preferences.cjs').preferences(this.preferences).read()).lastFolder;}
  catch{last=undefined;}
  const recent=await valid(last);
  if(recent)return recent;
  const initial=await valid(this.instance?.projectParent??app.getPath('documents'));
  if(initial)return initial;
  await this.showProjectLocationNotice('PROJECT_DEFAULT_UNAVAILABLE');
  return valid(app.getPath('downloads'));
 }
 async remember(file){
  try{await require('./preferences.cjs').preferences(this.preferences).update({lastFolder:path.dirname(file)});this.preferenceNotice='';}
  catch{this.preferenceNotice='最後の保存場所を保持できませんでした。次回はDocumentsを使用します。';}
 }
 navigationState(){
  const g=this.generation;
  const next=(this.viewQueue||Promise.resolve()).catch(()=>{}).then(async()=>{
   if(!this.alive||g!==this.generation||this.transition)throw fail('REFRESH_REQUIRED');
   const value=await this.host.call('navigation-state',{},{readOnly:true,urgent:this.safetyIntent===true});
   if(!this.alive||g!==this.generation)throw fail('REFRESH_REQUIRED');
   return this.check(value);
  });
  this.viewQueue=next;return next;
 }
 async showProjectLocationNotice(code,operation){
  const messages={
   CANONICAL_DATA_MISSING:['必要な隣接データがありません。元の一式から同名の .kmad.data を戻して開き直してください。','Required project data is missing. Restore the matching .kmad.data folder from the original set and reopen the project.'],
   PROJECT_LOCATION_LOST:['元の保存場所を確認できません。一式を元の場所に戻して未保存の作業を確認するか、「Projectを閉じる」で保存せずに現在の選択を閉じてから続けてください。','The previous location is unavailable. Restore the complete set there to check for unsaved work, or use Close project to close the current selection without saving before continuing.'],
   PROJECT_DEFAULT_UNAVAILABLE:['既定の場所を安全に確認できません。利用できる別のローカルフォルダを選んでください。','Core could not verify the default location. Choose another accessible local folder.'],
   PROJECT_LOCATION_CHANGED:['保存先の実体が変わったか確認できません。選択を閉じ、Projectを開き直してください。','The storage location changed or could not be verified. Close the selection and reopen the project.'],
   PROJECT_LOCATION_OCCUPIED:['同名のProjectまたは隣接データがあります。別の名前か場所を選んでください。','A project or its data already exists there. Choose a different name or folder.'],
   PROTECTED_PROJECT:['保護された正本またはその複製です。正本を管理するCoreで、元の場所から開いてください。','This is a protected project or a copy of it. Open the original in the Core installation that manages it.'],
   PROTECTED_PROJECT_LOCATION:['この場所は設置または正本の保護領域です。通常のローカルフォルダを選んでください。','This location belongs to a protected installation or project. Choose an ordinary local folder.'],
   PROJECT_LOCATION_SETUP_REQUIRED:['この設置では既定外の保存先をまだ使えません。既定の保存先を使用してください。','This installation cannot use a folder outside its default location yet. Use the default location.'],
   PROJECT_LOCATION_UNSUPPORTED:['利用できるローカルフォルダを選んでください。長いパスの場合は短い場所で試してください。','Choose an accessible local folder. If the path is too long, choose a shorter location.'],
   UNSAFE_ROOT:['場所または必要データの実体を確認できません。実体を確認できるローカルフォルダを選ぶか、対応する一式を元の場所で確認してください。','Core could not verify the location or required data. Choose an accessible local folder or check the complete project at its original location.'],
  };
  if(operation==='open'){
   const missing=['このProjectに必要な隣接データが不足しているか、このProjectに対応していません。元の一式から、対応する .kmad と同名の .kmad.data を揃え、その .kmad を開き直してください。','Required data is missing or does not belong to this project. Use the original matching .kmad file and its same-named .kmad.data folder together, then reopen the .kmad file.'];
   messages.COMMON_CONTENT_MISSING=missing;
   messages.COMMON_MATRIX_MISSING=missing;
   messages.COMMON_CONTENT_CHANGED=['このProjectの隣接データが一致しないか、破損しています。元の一式から、対応する .kmad と同名の .kmad.data を揃え、その .kmad を開き直してください。','This project’s data does not match or is damaged. Use the original matching .kmad file and its same-named .kmad.data folder together, then reopen the .kmad file.'];
   messages.COMMON_BLOBS_MISSING=['このProjectの履歴データのフォルダ（.kmad.data 内の revision/common/blobs）が見つかりません。元の一式の .kmad を開くか、対応する .kmad と同名の .kmad.data をバックアップから一式で復元して開き直してください。','This project’s history data folder (revision/common/blobs inside .kmad.data) is missing. Open the .kmad file from the original set, or restore the matching .kmad file and its same-named .kmad.data folder together from a backup and reopen the project.'];
  }
  if(this.previewStatus)messages.PROTECTED_PROJECT_LOCATION=[
   'Projectと隣接データは、プレビューの導入フォルダと保護領域の外に置いてください。',
   'Keep the Project and its adjacent data outside the Preview installation folder and protected locations.',
  ];
  if(!Object.hasOwn(messages,code))return false;
  const {dialog}=require('electron');const english=this.displayLanguage?.language==='en';
  await dialog.showMessageBox(this.window,{type:'warning',message:messages[code][english?1:0]});
  return true;
 }
 async dirtyGuard(allowDetach=false){
  const {dialog}=require('electron');let v=await this.navigationState();
  if(v.detachRequired){
   if(!allowDetach)throw fail(v.error?.code||'PROJECT_LOCATION_LOST');
   const english=this.displayLanguage?.language==='en';
   const reply=await dialog.showMessageBox(this.window,{type:'warning',
    message:english?'The previous project location is unavailable':'元のProjectの保存場所を確認できません',
    detail:english?'The current save status could not be verified. Reconnect the drive or close this selection without saving unconfirmed changes.':'現在の保存成否を確認できません。媒体を戻すか、未確定の変更を保存せずにこの選択を閉じてください。',
    buttons:english?['Close this selection','Cancel']:['この選択を閉じる','キャンセル'],defaultId:1,cancelId:1});
   return reply.response===0?{...v.selection,detach:true}:null;
  }
  if(v.mode==='draft'&&v.dirty){
   const english=this.displayLanguage?.language==='en';
   if(this.previewStatus?.active===false){
    const retained=await dialog.showMessageBox(this.window,{type:'question',
     message:english?'Keep the working draft and continue?':'復旧用の作業内容を残して続行しますか？',
     detail:english?'The saved checkpoint will stay unchanged. You can reopen or export the project.':'保存済みの版は変わりません。プロジェクトを開き直すか取り出して内容を確認できます。',
     buttons:english?['Continue','Cancel']:['続行','キャンセル'],defaultId:1,cancelId:1});
    return retained.response===0?v.selection:null;
   }
   const answer=await dialog.showMessageBox(this.window,{type:'question',
    message:english?'Unsaved changes':'未保存の変更があります。',
    detail:english?'Continuing without saving retains the working draft for recovery. The last saved checkpoint stays unchanged.':'「保存せず続行」でもworkingは復旧用に残り、次回開くと復元されます。最後のsavedは変更しません。',
    buttons:english?['Save and continue','Continue without saving','Cancel']:['保存して続行','保存せず続行','キャンセル'],defaultId:2,cancelId:2});
   if(answer.response===2)return null;
   if(answer.response===0){
    const result=this.check(await this.host.call('save',{expected:v.expected}));
    const saved=result.expected;
    this.notify('saved');v=await this.navigationState();
    const same=x=>saved&&x&&Object.keys(saved).length===Object.keys(x).length&&Object.keys(saved).every(k=>saved[k]===x[k]);
    if(v.mode!=='draft'||v.dirty!==false||!same(v.expected)||!same(v.selection))throw fail('REFRESH_REQUIRED');
   }
  }
  return v.selection;
 }
 check(v){if(!v.ok)throw fail(v.error?.code||'PROJECT_FAILED');return v;}
 async native(op,requestedRef){
  if(op==='setup-recovery')throw fail('READ_DENIED');
  if(this.busy||this.shuttingDown||!this.alive)return;
  this.busy=true;
  this.safetyIntent=op==='quit'||op==='close';
  if(this.safetyIntent)this.host.cancelBackground?.();
  const releaseLanguage=['new','open','import','close','quit','adopt','revision','assessment','outcome','plan','design','implementation','completion','reaffirm','cancel-outcome','recover'].includes(op)
   ?await this.displayLanguage?.hold():null;
  this.savedNotice=false;
  const {dialog,app,clipboard}=require('electron');
  const english=this.displayLanguage?.language==='en';
  let navigationAttempted=false;
  const navigate=(operation,args)=>{navigationAttempted=true;return this.transitionCall(operation,args);};
  try{
   if(this.previewStatus&&['preview-export','open','close','quit'].includes(op)){
    await this.previewRecoveryQueue;
    if(this.previewRecoveryFailures?.size)throw fail('PREVIEW_RECOVERY_PENDING');
   }
   if(this.previewStatus&&['preview-guide-folder','preview-guide-copy'].includes(op)){
    const {readConnectionGuide,selectedSection}=require('./connection-guide.cjs');
    const language=english?'en':'ja',section=selectedSection(language,'index');
    try{
     const guide=this.check(await readConnectionGuide({section}));
     if(op==='preview-guide-folder'){
      if(await require('electron').shell.openPath(this.instance.installRoot))throw fail('CONNECTION_GUIDE_UNAVAILABLE');
     }else{
      this.check(await readConnectionGuide({section,expectedContentDigest:guide.contentDigest}));
      clipboard.writeText(english
       ?`Read ${guide.source} from this K-MAD-Core Preview and help me connect [AI name] as [role]. If you cannot read this guide, ask me once for the same-version file. Give me the current meaningful step, the verified path and a sign of success.`
       :`このK-MAD-Coreプレビューの ${guide.source} を読み、〈AI名〉を〈役割〉として接続する案内をしてください。読めない場合は同じ版のファイルを一度だけ求めてください。いま必要な一手を、確認済みの経路と完了の目印まで短く教えてください。`);
     }
    }catch{
     await dialog.showMessageBox(this.window,{type:'warning',message:english
      ?'The connection guide could not be verified. Check the files from the same Preview version.'
      :'接続ガイドを確認できません。同じ版のプレビューの配布物を確認してください。'});
    }
    return;
   }
   if(this.previewStatus&&op==='preview-about'){
    const {shell}=require('electron');
    const result=await dialog.showMessageBox(this.window,{type:'info',message:'K-MAD-Core Preview',
     detail:(english?'K-MAD originator and original developer: Yuji Kusunoki.':'K-MADの考案者・原開発者　Yuji Kusunoki')+
      '\n\n'+require('./preview-text.cjs').description(this.previewStatus,english),
     buttons:english?['Third-party notices','Close']:['第三者表示','閉じる'],defaultId:1,cancelId:1});
    if(result.response===0){
     const error=await shell.openPath(path.join(this.instance.installRoot,'THIRD_PARTY_NOTICES.txt'));
     if(error)throw fail('NOTICE_UNAVAILABLE');
    }
    return;
   }
   if(this.previewStatus&&op==='preview-git'){
    const picked=await dialog.showOpenDialog(this.window,{title:english?'Select mingw64/bin/git.exe from the approved PortableGit':'指定のPortableGitから mingw64/bin/git.exe を選択',
     properties:['openFile'],filters:[{name:'git.exe',extensions:['exe']}]});
    if(!picked.canceled)this.check(await this.host.call(op,{path:picked.filePaths[0]}));
    return;
   }
   if(this.previewStatus&&op==='preview-export'){
    const selected=await this.navigationState();
    if(!selected.expected)throw fail('NO_PROJECT');
    const picked=await dialog.showOpenDialog(this.window,{title:english?'Select the export folder':'取り出し先のフォルダを選択',properties:['openDirectory']});
    if(picked.canceled)return;
    const output=this.check(await this.host.call(op,{destination:picked.filePaths[0],expected:selected.expected}));
    await dialog.showMessageBox(this.window,{type:'info',message:english?'Project files exported':'Projectの成果物を取り出しました',detail:output.path});
    return;
   }
   if(op==='connection'){
    return await require('./connection-menu.cjs').run(this,requestedRef);
   }
   if(op==='tunnel-settings'){
    await require('./tunnel-window.cjs').open(this.window,(operation,args={},options)=>this.host.call(operation,args,options));
    await this.pollTunnel();return;
   }
   if(op==='sharing-import'){
    const v=this.check(await this.view());if(!v.expected)throw fail('NO_PROJECT');
    const r=await dialog.showOpenDialog(this.window,{title:'旧runtime内のProject別共有フォルダ（binding.jsonとtasksを含む）',properties:['openDirectory']});
    if(r.canceled)return;
    this.check(await this.host.call('sharing-import',{expected:v.expected,path:r.filePaths[0]}));
    this.invalidate();this.notify('saved');return;
   }
   if(op==='target-root')return await require('./target-dialog.cjs').configure(this,dialog);
   if(['new','open','import','close','quit'].includes(op)){
    let pick;
    try{pick=await this.dirtyGuard(op==='close'||op==='quit');}
    catch(error){
     if(op!=='quit'||!['READ_TIMEOUT','HOST_BUSY_NOT_SENT','HOST_OFFLINE','COMMIT_UNKNOWN','REFRESH_REQUIRED'].includes(error.code))throw error;
     const reply=await dialog.showMessageBox(this.window,{type:'warning',
      message:english?'Could not verify the project save state':'Projectの保存状態を確認できません',
      detail:english?'You can quit Core now. The last saved revision and working recovery data are kept.':'Coreを終了できます。最後の保存済みの版と復旧用の作業内容は保持されます。',
      buttons:english?['Keep Core open','Quit Core']:['Coreを開いたままにする','Coreを終了'],defaultId:0,cancelId:0});
     if(reply.response===1&&await this.shutdownRemote()){
      await this.shutdownTunnel();this.allowClose=true;this.window.close();
     }
     return;
    }
    if(!pick)return;
    const {detach,...selection}=pick;
    let value,file;
    if(op==='close'||op==='quit'){
     if(op==='quit'&&!await this.shutdownRemote())return;
     value=await navigate('close',{selection,...(detach?{detach:true}:{})});
     this.check(value);
     if(op==='quit'){await this.shutdownTunnel();this.allowClose=true;this.window.close();return;}
    }else if(op==='open'){
     const r=await dialog.showOpenDialog(this.window,{title:english?'Open project':'Projectを開く',defaultPath:await this.folder(),properties:['openFile'],filters:[{name:'K-MAD Project',extensions:['kmad']}]});
     if(r.canceled)return;file=r.filePaths[0];value=await navigate('open',{path:file,selection});
    }else{
     let project;
     if(op==='import'){
      const r=await dialog.showOpenDialog(this.window,{title:'旧Draftのworkspace.jsonを選択',defaultPath:await this.folder(),properties:['openFile'],filters:[{name:'B Draft workspace',extensions:['json']}]});
      if(r.canceled)return;
      const preview=this.check(await this.host.call('import-preview',{path:r.filePaths[0]}));
      const projects=preview.projects.filter(p=>p.savedRevision!==null);
      if(!projects.length)throw fail('NOT_SAVED');
      if(projects.length===1)project=projects[0];
      else{const r=await dialog.showMessageBox(this.window,{message:'取り込む保存済みProjectを選択',buttons:[...projects.map(p=>p.name+' / '+p.id),'キャンセル'],defaultId:projects.length,cancelId:projects.length});if(r.response===projects.length)return;project=projects[r.response];}
      const r2=await dialog.showMessageBox(this.window,{message:'保存済みDraftから新しい個別Projectを作ります。',detail:project.name+' / saved r'+project.savedRevision+'\n'+(project.dirty?'未保存workingは取り込みません。必要なら旧Bで保存してください。\n':'')+'同じ出所でも別document・別Instanceとなります。旧workspaceは変更しません。',buttons:['続行','キャンセル'],defaultId:1,cancelId:1});if(r2.response!==0)return;
     }
     const folder=await this.folder();
     const name=(project?.name.replace(/[<>:"/\\|?*]/g,'_')||'新しいProject')+'.kmad';
     const r=await dialog.showSaveDialog(this.window,{title:op==='new'?'新しいProjectの名前と保存先':'取り込むProjectの新しい保存先',defaultPath:folder?path.join(folder,name):undefined,filters:[{name:'K-MAD Project',extensions:['kmad']}],properties:['showOverwriteConfirmation','createDirectory']});
     if(r.canceled)return;file=r.filePath;
     value=await navigate(op,{path:file,selection,...(project?{projectId:project.id}:{name:path.basename(file,'.kmad')})});
    }
    if(value?.createdProject&&!value.transitioned){
     await dialog.showMessageBox(this.window,{type:'warning',
      message:english?'The project was created, but Core could not select it. Open the saved file when its location is available.':'Projectは作成されましたが選択できませんでした。保存先が使える状態で作成済みファイルを開いてください。',
      detail:value.createdProject});
     return;
    }
    this.check(value);
    if(value?.error?.code==='CANONICAL_DATA_MISSING'&&!value.transitioned)await this.showProjectLocationNotice(value.error.code);
    if(file&&value?.transitioned&&value.documentPath===file)await this.remember(file);
    return;
   }else if(op==='save'){
    const v=this.check(await this.view());const saved=this.check(await this.host.call('save',{expected:v.expected}));this.notify('saved');
    await this.remember(v.documentPath);this.invalidate();
   }else if(op==='adopt'){
    const p=this.check(await this.host.call('preview'));
    const approved=await this.reviewWindow({ok:true,mode:'draft',content:p.review.content,review:true,
     documentPath:p.review.documentPath,expected:p.expected});
    if(!approved)return;
    const c=p.review.content,yes=c.cells.filter(x=>x.applies==='YES').length;
    const r=await dialog.showMessageBox(this.window,{type:'warning',message:'Projectを正式採用しますか？',detail:
     c.name+'\n'+p.review.documentPath+'\nsaved r'+p.review.sourceRevision+' / digest '+p.review.contentDigest+'\nYES '+yes+' / NO '+(c.cells.length-yes)+'。初期評価は全てunassessedです。\n正式なInstance・Definition binding・初期Assessmentを成立させます。公開後は取り消せません。\nこのProjectは .kmad と隣の .kmad.data の一組で保存されます。.kmadと.kmad.dataを一緒に移動・復元してください。',buttons:['採用','中止'],defaultId:1,cancelId:1});
    if(r.response!==0)return;
    this.check(await this.transitionCall('adopt',{expected:p.expected,review:p.review}));this.invalidate();
   }else if(['assessment','outcome','reaffirm','cancel-outcome'].includes(op)){
    const kind=op==='assessment'?'assessment':'outcome',v=this.check(await this.view()),d=v.decisionView;
    if(!d)throw fail('REFRESH_REQUIRED');
    const action=op==='reaffirm'?'outcome-reaffirm':op==='cancel-outcome'?'outcome-cancel':null;
    const ref=action?null:requestedRef;
    if(!action&&(!ref||JSON.stringify(ref)!==JSON.stringify(d[kind+'Proposal']?.proposalRef)))throw fail('PROPOSAL_STALE');
    const p=this.check(await this.host.call('decision-preview',{kind,proposalRef:ref,action,expected:v.expected})).preview;
    const controller=new AbortController(),g=this.generation;this.decisionAbort=controller;
    this.decisionWatch={kind,ref,identity:d.identity,authority:d.authority.currentRef};
    let watching=false;
    const watch=setInterval(async()=>{if(watching||controller.signal.aborted)return;watching=true;
     try{await this.view();}catch{controller.abort();}finally{watching=false;}
    },1500);
    const close=()=>controller.abort();this.window.once('closed',close);
    const q=p.summary;
    try{
     const answer=await dialog.showMessageBox(this.window,{type:'question',...decisionQuestion(q.action,q.project,q.revision,kind==='assessment'?q.counts:null,q.count,q.exceptions),defaultId:1,cancelId:1,signal:controller.signal});
     if(answer.response!==0||controller.signal.aborted||g!==this.generation)return;
     // Refresh invalidates a changed proposal; the host also performs the final CAS.
     await this.view();if(controller.signal.aborted||g!==this.generation)return;
     try{this.check(await this.host.call('decision-confirm',{decisionId:p.decisionId,previewDigest:p.previewDigest}));}
     catch(e){
      const result=this.check(await this.host.call('decision-status',{decisionId:p.decisionId,identity:p.request.identity}));
      if(!result.effect)throw e;
     }
     this.lastDecision={decisionId:p.decisionId,identity:p.request.identity};this.invalidate();this.notify('saved');
    }finally{
     clearInterval(watch);controller.abort();this.window.removeListener('closed',close);this.decisionAbort=null;this.decisionWatch=null;
     if(!this.host.dead)await this.host.call('decision-abort',{decisionId:p.decisionId});
    }
   }else if(op==='implementation'){
    const v=this.check(await this.view()),data=v.implementationData;
    if(!data?.ready||!v.progressCurrent||data.roundId!==requestedRef.roundId||JSON.stringify(data.claimRef)!==JSON.stringify(requestedRef.claimRef))throw fail('IMPLEMENTATION_REVIEW_REQUIRED');
    if(JSON.stringify(data.evaluationRef)!==JSON.stringify(requestedRef.evaluationRef)||data.previewDigest!==requestedRef.previewDigest)throw fail('NATIVE_PREVIEW_STALE');
    const p=this.check(await this.host.call('implementation-preview',{expected:v.expected,...requestedRef})).preview;
    if(p.previewDigest!==requestedRef.previewDigest)throw fail('NATIVE_PREVIEW_STALE');
    const g=this.generation,controller=new AbortController(),close=()=>controller.abort();
    this.planAbort=controller;this.window.once('closed',close);
    try{
     const {confirmationQuestion,confirmationNotice}=require('./implementation-confirmation.cjs');
     const answer=await dialog.showMessageBox(this.window,{type:'question',message:confirmationQuestion(p,v.documentPath),detail:confirmationNotice(p),
      buttons:['承認する','今は承認しない'],defaultId:1,cancelId:1,signal:controller.signal});
     if(answer.response!==0||controller.signal.aborted||g!==this.generation)return;
     try{this.check(await this.host.call('implementation-confirm',{operationId:p.operationId,previewDigest:p.previewDigest,operatorConfirmed:true}));}
     catch(e){const receipt=this.check(await this.host.call('implementation-status',{operationId:p.operationId,identity:p.identity}));if(!receipt.effect)throw e;}
     this.invalidate();this.notify('saved');
    }finally{this.window.removeListener('closed',close);controller.abort();this.planAbort=null;if(!this.host.dead)await this.host.call('implementation-abort',{operationId:p.operationId});}
   }else if(op==='completion'){
    const v=this.check(await this.view()),data=v.completionData;
    if(!data?.ready||!v.progressCurrent||data.roundId!==requestedRef.roundId||JSON.stringify(data.bcheckRef)!==JSON.stringify(requestedRef.bcheckRef))throw fail('COMPLETION_REVIEW_REQUIRED');
    if(JSON.stringify(data.evaluationRef)!==JSON.stringify(requestedRef.evaluationRef)||data.previewDigest!==requestedRef.previewDigest)throw fail('NATIVE_PREVIEW_STALE');
    const p=this.check(await this.host.call('completion-preview',{expected:v.expected,...requestedRef})).preview;
    if(p.previewDigest!==requestedRef.previewDigest)throw fail('NATIVE_PREVIEW_STALE');
    const g=this.generation,controller=new AbortController(),close=()=>controller.abort();
    this.planAbort=controller;this.window.once('closed',close);
    try{
     const {confirmationQuestion,confirmationNotice}=require('./completion-confirmation.cjs');
     const answer=await dialog.showMessageBox(this.window,{type:'question',message:confirmationQuestion(p,v.documentPath),detail:confirmationNotice(p),noLink:true,
      buttons:['COMPLETEを確定する','戻る'],defaultId:1,cancelId:1,signal:controller.signal});
     if(answer.response!==0||controller.signal.aborted||g!==this.generation)return;
     try{this.check(await this.host.call('completion-confirm',{operationId:p.operationId,previewDigest:p.previewDigest,operatorConfirmed:true}));}
     catch(e){const receipt=this.check(await this.host.call('completion-status',{operationId:p.operationId,identity:p.identity}));if(!receipt.effect)throw e;}
     this.invalidate();this.notify('saved');
    }finally{this.window.removeListener('closed',close);controller.abort();this.planAbort=null;if(!this.host.dead)await this.host.call('completion-abort',{operationId:p.operationId});}
   }else if(op==='design'){
    const v=this.check(await this.view()), data=v.designData;
    if(!data?.clearance || JSON.stringify(data.proposalRef)!==JSON.stringify(requestedRef))throw fail('DESIGN_REVIEW_REQUIRED');
    const p=this.check(await this.host.call('design-preview',{expected:v.expected,proposalRef:requestedRef})).preview;
    const g=this.generation, controller=new AbortController(), close=()=>controller.abort();
    this.planAbort=controller;
    this.window.once('closed',close);
    try{
     const answer=await dialog.showMessageBox(this.window,{type:'question',message:stageQuestion('design',v.documentPath,p.proposalRef.revision),noLink:true,
      buttons:['この設計を承認','中止'],defaultId:1,cancelId:1,signal:controller.signal});
     if(answer.response!==0||controller.signal.aborted||g!==this.generation)return;
     try{this.check(await this.host.call('design-confirm',{operationId:p.operationId,previewDigest:p.previewDigest}));}
     catch(e){const receipt=this.check(await this.host.call('design-status',{operationId:p.operationId,identity:p.identity}));if(!receipt.effect)throw e;}
     this.invalidate();this.notify('saved');
    }finally{this.window.removeListener('closed',close);controller.abort();this.planAbort=null;if(!this.host.dead)await this.host.call('design-abort',{operationId:p.operationId});}
   }else if(op==='plan'){
    const v=this.check(await this.view()),data=v.executionData;
    if(!data?.clearance||JSON.stringify(requestedRef)!==JSON.stringify(data.proposalRef))throw fail('PLAN_REVIEW_REQUIRED');
    if(data.fixedRef){
     const target=data.fixed?.content?.request?.proposalRef;
     if(!target||typeof data.fixedCurrent!=='boolean')throw fail('REFRESH_REQUIRED');
     if(data.fixedCurrent && ['kind','id','revision','digest'].every(k=>target[k]===requestedRef[k]))throw fail('PLAN_ALREADY_FIXED');
    }
    const p=this.check(await this.host.call('plan-preview',{expected:v.expected,proposalRef:requestedRef})).preview;
    const controller=new AbortController(),g=this.generation;this.planAbort=controller;
    const abort=()=>controller.abort();this.window.once('closed',abort);
    let checking=false;
    const timer=setInterval(async()=>{
     if(checking||controller.signal.aborted)return;checking=true;
     try{const fresh=this.check(await this.view());
      if(JSON.stringify(fresh.expected)!==JSON.stringify(v.expected)||fresh.executionData?.request?.requestDigest!==p.requestDigest||!fresh.executionData?.clearance)abort();
     }catch{abort();}finally{checking=false;}
    },1500);
    try{
     const special=p.verificationConditions.filter(c=>c.performer!=='author'||c.due!=='implementation'||c.applicability.kind!=='required'||c.evidence.kind!=='recorded-result');
     const specialCount='特殊条件 '+special.length+'件（'+Math.min(3,special.length)+'件を表示'+(special.length>3?'、他'+(special.length-3)+'件は構造欄':'')+'）。';
     const answer=await dialog.showMessageBox(this.window,{type:'question',message:stageQuestion('plan',v.documentPath,p.proposalRef.revision),noLink:true,
      detail:'確認条件 '+p.verificationConditions.length+'件（通常 '+(p.verificationConditions.length-special.length)+'件）。'+specialCount+'通常は作者が実装までに技術試験を行い、独立レビューで評価します。\n'+special.slice(0,3).map(c=>c.text.slice(0,80)+'：'+c.passCondition.slice(0,120)+' ／ '+({author:'作者',reviewer:'レビュアー',operator:'本人試用'}[c.performer])+' ／ '+({'plan-review':'Plan審査まで','design-review':'設計審査まで',implementation:'実装まで',completion:'完了まで'}[c.due])+' ／ '+({required:'必須',conditional:'条件付き',optional:'任意',unknown:'未確認'}[c.applicability.kind])).join('\n')+'\n条件の全文は、この版の「構造」欄で確認できます。',
      buttons:['この版をFIX','中止'],defaultId:1,cancelId:1,signal:controller.signal});
     if(answer.response!==0||controller.signal.aborted||g!==this.generation)return;
     try{this.check(await this.host.call('plan-confirm',{operationId:p.operationId,previewDigest:p.previewDigest}));}
     catch(e){const r=this.check(await this.host.call('plan-status',{operationId:p.operationId,identity:p.identity}));if(!r.effect)throw e;}
     this.invalidate();this.notify('saved');
    }finally{clearInterval(timer);controller.abort();this.planAbort=null;this.window.removeListener('closed',abort);if(!this.host.dead)await this.host.call('plan-abort',{operationId:p.operationId});}
   }else if(op==='revision'){
    const v=this.check(await this.view());if(v.workData)return await this.commonRevision(v);
    const p=this.check(await this.host.call('revision-preview')).preview;
    const g=this.generation,controller=new AbortController();this.revisionAbort=controller;
    const materials=p.materials;
    const comparison=await this.reviewWindow({ok:true,mode:'draft',content:materials.proposal.content,
     review:true,revisionPreview:p,documentPath:materials.current.documentPath,expected:p.expected.session});
    const abort=()=>controller.abort();comparison.on('closed',abort);comparison.webContents.on('render-process-gone',abort);
    let checking=false;
    const timer=setInterval(async()=>{if(checking||controller.signal.aborted)return;checking=true;
     try{const q=this.check(await this.host.call('revision-preview')).preview;if(q.previewDigest!==p.previewDigest)abort();}
     catch{abort();}finally{checking=false;}},1500);
    try{
     const r=await dialog.showMessageBox({type:'warning',signal:controller.signal,
      message:'この版のMatrix改訂を採用しますか？',detail:materials.proposal.content.name+'\n'+materials.current.documentPath+
      '\n案 r'+materials.proposal.revision+' / '+p.previewDigest.slice(0,16)+
      '\n移行対象 '+materials.proposal.mapping.length+'交点 / reviewer '+p.reviewer+' / contributors '+p.contributors.join(', ')+
      '\nRule '+materials.ruleSet.id+'@'+materials.ruleSet.revision+' / '+p.ruleSetDigest+
      '\n'+p.routeNotice+'\n'+(p.labelNotice || 'ラベル・接続は独立性の認証ではありません。')+'\n比較画面を読み、原応答・実際の非寄与・関連/除外判断・旧指摘処置を確認してください。確認できない場合は中止。採用はこれらを確認した一回の最終意思です。',
      buttons:['この版を採用','中止'],defaultId:1,cancelId:1});
     if(r.response!==0||controller.signal.aborted||g!==this.generation||comparison.isDestroyed())return;
     const fresh=this.check(await this.host.call('revision-preview')).preview;
     if(fresh.previewDigest!==p.previewDigest||controller.signal.aborted||g!==this.generation)throw fail('REVIEW_STALE');
     this.revisionAbort=null;
     this.check(await this.transitionCall('revision-adopt',{expected:p.expected,previewDigest:p.previewDigest}));
    }finally{clearInterval(timer);controller.abort();this.revisionAbort=null;if(!comparison.isDestroyed())comparison.close();}
   }else if(op==='recover'){
    const p=this.check(await this.host.call('recovery-preview'));
    if(!await this.reviewWindow({ok:true,mode:'draft',content:p.document.workspace.projects[0].saved?.content,review:true,documentPath:p.document.adoptionRef.documentPath,expected:p.expected}))return;
    const r=await dialog.showMessageBox(this.window,{type:'warning',message:'未公開の採用を復旧',detail:'正式stateがない場合だけ操作します。再開では検証済みpendingを公開、または部分状態をrecoveryに保全して正規手順を再実行します。取消では元のsource/pendingを保全しDraftへ戻します。移動・復元にはProjectファイルと隣の.dataフォルダを一緒に保存してください。',buttons:['再開','未公開の採用を取り消す','中止'],defaultId:2,cancelId:2});
    if(r.response===2)return;
    this.check(await this.transitionCall('recover',{expected:p.expected,cancel:r.response===1}));this.invalidate();
   }else if(op==='info'){
    await require('./connection-menu.cjs').refresh(this);
    const choice=await dialog.showMessageBox(this.window,{message:'接続するAIの役割',buttons:['戦略担当','作者担当','レビュー担当','閉じる'],defaultId:3,cancelId:3});
    if(choice.response<3)await require('./connection-menu.cjs').run(this,{intent:'guide-window',role:['strategy','author','reviewer'][choice.response]});
   }
   if(!this.savedNotice)this.notify();
  }catch(e){
   if(e.code==='PREVIEW_RECOVERY_PENDING'){
    await dialog.showMessageBox(this.window,{type:'warning',message:english?'The recovery inputs are still open.':'復旧入力は画面に残っています。',
     detail:english?'Retry saving the recovery inputs before exporting or closing.':'取り出しや終了の前に、画面で復旧入力の保存を再試行してください。'});
   }else if(!await this.showProjectLocationNotice(e.code,op))await dialog.showMessageBox(this.window,{type:'error',message:op==='target-root'?'設定を確認できません。再実行前に現在値を確認してください / Settings unverified. Check current settings before retrying.':e.code==='ADOPTED_OFFLINE'?'正式採用は成立しましたが読取接続に失敗しました。':'操作を完了できませんでした',detail:(e.code||e.message)+'\n保存結果が不明な場合は更新して確認してください。自動再試行はしません。'});
   if(!navigationAttempted)this.notify();
  }
  finally{await releaseLanguage?.();this.busy=false;this.safetyIntent=false;if(this.alive&&!this.shuttingDown&&['connection','new','open','import','close'].includes(op)){await require('./connection-menu.cjs').refresh(this,{boundary:true}).catch(()=>{});}if(this.savedNotice){this.savedNotice=false;this.notify('saved');}}
 }
}
module.exports={PrivateHost,ProjectSession};
