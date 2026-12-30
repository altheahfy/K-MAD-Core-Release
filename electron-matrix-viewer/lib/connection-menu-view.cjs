'use strict';
const {observation,validObservation,context}=require('./connection-flow.cjs');
const {version:supportVersion}=require('./connection-support.cjs');
const roles={strategy:'戦略担当',author:'作者担当',reviewer:'レビュー担当'},duties={strategy:'方針を考える',author:'成果物を作る',reviewer:'独立して確認する'};
const label=v=>String(v??'').replace(/[\x00-\x1f\x7f]/g,' ').replace(/&/g,'&&');
function targetLabel(id,p,all){const same=Object.entries(all).filter(([,v])=>v.name===p.name);if(same.length<2)return label(p.name);let n=8;while(n<id.length&&same.some(([x])=>x!==id&&x.slice(-n)===id.slice(-n)))n++;return label(p.name)+'（'+id.slice(-n)+'）';}
function build(s){
 const snap=s.connectionSnapshot||{},all=snap.registry?.participants||{};
 const en=s.displayLanguage?.language==='en',t=(ja,english)=>en?english:ja;
 const off=label=>({label,enabled:false});
 const item=(label,intent,ctx={})=>({label,...(intent==='guide-window'?{id:'connection-guide-'+ctx.role}:{}),click:()=>s.native('connection',{intent,...ctx})});
 function environment(){
  const state=snap.remote?.state;
  const retired=snap.remote?.bindings?.some(b=>all[b.participantId]?.status==='revoked');
  const https=en?({running:'Running',stopped:'Stopped',stopping:'Stopping',failed:'Check required'}[state]||'Unavailable'):
   ({running:'起動中',stopped:'停止中',stopping:'停止処理中',failed:'要確認'}[state]||'取得できません');
  const status=t('通信状態：','Service state: ');
  return [{label:'Tunnel',submenu:[
   off(en?status+(s.tunnelState||'Unverified'):(s.tunnelLabel||'Tunnel: 状態未確認').replace('Tunnel: ',status)),
   item(t('設定と起動・停止…','Settings and start/stop…'),'tunnel')]},
   {label:'HTTPS',submenu:[
    off(status+https+(retired?t(' / 解除済み設定が残るため次回起動・Core起動時の準備は保留（対象役割 → AI接続設定 → AIの解除で整理）',
     ' / Revoked settings remain. The next start is held until they are resolved under Disconnect AI.') :'')),
    off(snap.remote?require('./remote-window.cjs').preference(snap.remote):t('HTTPSの保存設定を取得できません','Saved HTTPS settings unavailable')),
    item(t('起動','Start'),'start'),item(t('停止','Stop'),'stop'),
    snap.remote?.manualOnly?{...item(t('保存済み自動設定を無効にする…','Disable saved automatic startup…'),'autostart'),enabled:Boolean(snap.remote.autoStart||snap.remote.restoreState)}
     :item(t('Core起動時のHTTPS状態復元…','Restore HTTPS state at Core startup…'),'autostart'),
   ]}];
 }
 const branches=ctx=>[
  item(t('ファイルを読めないAI向け案内','Instructions for an AI that cannot read files'),'guide-window',{role:ctx.role}),
  {label:t('ローカル接続（stdio）','Local connection (stdio)'),submenu:[item(t('個別接続設定…','Individual connection settings…'),'setup',{...ctx,transport:'local'})]},
  {label:t('リモート接続（Remote MCP）','Remote connection (Remote MCP)'),submenu:[item(t('個別接続設定…','Individual connection settings…'),'setup',{...ctx,transport:'remote'}),{label:t('リモート接続環境の設定','Remote environment settings'),submenu:environment()}]},
 ];
 const operator={label:t('承認者（本人）— 方針と成果を承認する','Operator — Decide the direction and results'),submenu:[
  off(t('承認はあなた自身が行います','You make the approval decisions')),
  off(t('AIの接続登録は不要です','No AI registration is required for the Operator')),
  item(t('接続の復旧手順 / v','Connection recovery / v')+supportVersion,'guide',{section:'recovery/stale'}),
 ]};
 return [operator,...Object.keys(roles).map(role=>{
  const active=Object.entries(all).filter(([,p])=>p.role===role&&p.status==='active'),
   old=Object.entries(all).filter(([id,p])=>p.role===role&&p.status==='revoked'&&snap.remote?.bindings?.some(b=>b.participantId===id&&b.installationId===snap.registry.installationId));
  const status=t('現在の担当：','Current participant: ');
  const observation=id=>snap.observations?.find(x=>x.participantId===id);
  const summaries=!snap.registry?[off(status+t('取得できません','Unavailable'))]:!active.length?[off(status+t('なし','None'))]:active.map(([id,p])=>{
   const o=observation(id);
   const state=!snap.observations?t('状態を確認できません','Status unavailable'):
    validObservation(o)?t('この起動後の確認 '+o.checkedAt+'・現在オンライン未確認','Verified in this session at '+o.checkedAt+'; current online status unknown'):
    en?'Unverified':o?.state||'未確認';
   return off(status+targetLabel(id,p,all)+'（'+state+'）');
  });
  const targets=(fn,values=active)=>values.map(([id,p])=>fn(id,p,context(id,p)));
  const englishRoles={strategy:'Strategy — Shape the direction',author:'Author — Create deliverables',reviewer:'Reviewer — Check independently'};
  return {label:en?englishRoles[role]:roles[role]+' — '+duties[role],submenu:[...summaries,
   {label:t('AI接続設定','AI connection settings'),submenu:[
    {label:t('新しいAIを接続する','Connect a new AI'),submenu:branches({role})},
    {label:t('登録済みAIの設定と接続状況','Registered AI settings and connection status'),enabled:active.length>0,submenu:targets((id,p,ctx)=>item(targetLabel(id,p,all)+(!validObservation(observation(id))?t('（接続途中・未確認）',' (connection unverified)'):'')+'…','confirm',ctx))},
    {label:t('担当AIの交代','Replace assigned AI'),enabled:active.length>0,submenu:targets((id,p,ctx)=>({label:targetLabel(id,p,all),submenu:branches({...ctx,newTarget:true})}))},
    {label:t('AIの解除','Disconnect AI'),enabled:active.length+old.length>0,submenu:targets((id,p,ctx)=>item(targetLabel(id,p,all)+(p.status==='revoked'?t('（解除済み・設定整理待ち）',' (revoked; settings remain)'):'')+'…','revoke-window',ctx),[...active,...old])},
   ]},
   {label:t('新しいチャットに担当と作業を引き継ぐ','Hand off the role and work to a new conversation'),enabled:active.length>0,submenu:targets((id,p,ctx)=>({label:targetLabel(id,p,all),submenu:[item(t('引継ぎ内容を選ぶ…','Select handoff details…'),'handoff',ctx)]}))},
  ]};
 })];
}
function structure(items){return items.map(x=>({label:x.click?'action':x.label.startsWith('現在の担当：')?'summary':x.label.startsWith('通信状態：')?'state':x.label,action:!!x.click,children:x.submenu?structure(x.submenu):null}));}
// Refresh labels/enabled only while an application menu may be open. Rebuild target
// sets at focus/native-completion boundaries, never on the five-second timer.
function update(s,{boundary=false}={}){
 if(!s.alive)return;const next=build(s),key=JSON.stringify([Object.entries(s.connectionSnapshot?.registry?.participants||{}).map(([id,p])=>[id,p.name,p.role,p.status,p.authorizationRevision]),s.connectionSnapshot?.remote?.bindings?.map(b=>[b.bindingId,b.participantId,b.installationId])]);
 if(!s.menu||boundary){s.connectionMenuKey=key;s.connectionMenuTemplate=next;s.installMenu();return;}
 const connection=s.menu.items?.find(x=>x.label==='Connection');if(!connection)return;
 const changed=key!==s.connectionMenuKey;
 // Match the displayed tree to its original template while membership is stale.
 // The next tree may have extra summary/target rows; indexing it would rebind old entries.
 const template=changed?s.connectionMenuTemplate:next;
 const sync=(actual,expected)=>{actual.forEach((a,i)=>{
  const b=expected?.[i];if(!b){a.enabled=false;return;}
  if(changed){
   if(b.label.startsWith('現在の担当：'))a.label='現在の担当：担当情報が変更されています';
   if(b.label.startsWith('Current participant: '))a.label='Current participant: Assignment has changed';
   const guide=b.id?.startsWith('connection-guide-');
   // Electron assigns .click even to submenu parents and disabled labels.
   a.enabled=b.enabled!==false&&(!b.click||guide===true);
  }else{a.label=b.label;a.enabled=b.enabled!==false;}
  if(a.submenu)sync(a.submenu.items,b.submenu);
 });};
 sync(connection.submenu.items,template);
}
module.exports={build,update,targetLabel};
