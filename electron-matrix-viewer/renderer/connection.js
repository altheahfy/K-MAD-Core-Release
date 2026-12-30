import {clearLocalization,localize} from './display-text.mjs';
const $=id=>document.getElementById(id),api=window.connectionFlow;let busy=false,refreshing=null,view,inspection=null;
function show(id,value){$(id).hidden=!value;}
function text(id,value){clearLocalization($(id));$(id).textContent=value||'';}
function localized(node,ja,en){localize(node,language=>language==='en'?en:ja);}
function label(id,ja,en){localized($(id),ja,en);}
const englishRole=role=>({'戦略担当':'Strategy','作者担当':'Author','レビュー担当':'Reviewer'}[role]||'Unverified');
const missing=['取得できません','Unavailable'];
const bindingKey=b=>JSON.stringify(b);
function showInspection(){
 for(const e of document.querySelectorAll('#bindings .binding-result')){
  const b=view?.remote?.bindings.find(row=>row.bindingId===e.dataset.bindingId);
  const message=b&&inspection?.key===bindingKey(b)?inspection:null;
  localized(e,message?.message||'',message?.messageEn||'');
  e.hidden=!message;
  e.parentElement.querySelector('.copy-serve').hidden=!message?.canCopyServe;
 }
}
function renderFacts(v){
 const selected=v.transport==='local'?'stdio':v.selected==='tunnel'?'Tunnel':v.selected==='https'?'HTTPS':'';
 const configured=selected?[selected+'（今回の選択）',selected+' (selected)']:v.remote?.bindings.length===1
  ?['HTTPS（保存済み）','HTTPS (saved)']:['未選択','None selected'];
 const share=v.remote?.stopping?['停止処理中','Stopping']:v.remote?.running?['起動中','Running']:v.remote?['停止中','Stopped']:missing;
 const facts=[
  ['AIの名称','AI name',v.name,v.name],
  ['担当する役割','Assigned role',v.role,englishRole(v.role)],
  ...(v.preview?[
   ['設定・選択した方式','Saved or selected method',...configured],
   ['最終応答で観測した入口','Entry point observed at last check',v.observation.route||missing[0],v.observationEn.route||missing[1]],
  ]:[['接続方式','Connection method','未確認（実経路の観測なし）','Unverified (no live route observed)']]),
  ['最終接続確認日時','Last connection check',v.observation.date,v.observationEn.date],
  ['接続確認時のProject','Project at last check',v.observation.project,v.observationEn.project],
  ['接続状態','Connection status',v.observation.state,v.observationEn.state],
  ...(v.preview?[['共有サービスの状態','Shared service state',
   'HTTPS：'+share[0]+' / Tunnel：'+(v.tunnel?.state||missing[0]),
   'HTTPS: '+share[1]+' / Tunnel: '+(v.tunnel?.state||missing[1])]]:[]),
 ];
 $('facts').replaceChildren();
 for(const [i,[ja,en,jaValue,enValue]] of facts.entries()){
  const dt=document.createElement('dt'),dd=document.createElement('dd');
  localized(dt,ja,en);
  if(i===0){
   dd.textContent=v.name;
   const b=document.createElement('button');
   localized(b,'変更…','Change…');
   b.onclick=()=>{show('rename-editor',true);$('rename-name').focus();};
   dd.append(' ',b);
  }else localized(dd,jaValue,enValue);
  $('facts').append(dt,dd);
 }
}
function setupStatus(v,https){
 if(v.unknown)return ['登録結果が不明です。「登録結果を確認する」で同じ試行を照会してください。','The registration result is unknown. Use “Check registration result” to look up the same attempt.'];
 if(!v.transport)return ['接続したいAIの案内に従って接続方式を選択してください。','Choose a connection method with guidance from the intended AI.'];
 if(v.transport==='remote'&&!v.selected)return ['「利用する通信環境」でTunnelまたはHTTPSを選択してください。','Select Tunnel or HTTPS under Communication environment.'];
 if(v.selected==='tunnel'&&v.tunnel?.state!=='READY')return ['TunnelがRemote待機中になるとコピーできます。保存済みなら設定を再保存せず、必要な場合だけ開始してください。','You can copy connection information once the Tunnel is ready. Reuse saved settings and start it only if needed.'];
 if(https&&!v.remote)return ['HTTPS設定を取得できません。変更せず状態の確認が必要です。','HTTPS settings are unavailable. Check the current state before making changes.'];
 if(https&&!v.remote.bindings.length)return ['このAIの保存済み接続先はありません。ホスト候補を確認して保存すると、URL横に公開経路の確認が表示されます。','This AI has no saved endpoint. Verify the proposed hostname and save it to show the routing check beside the URL.'];
 if(https&&v.remote.bindings.length>1)return ['保存済み接続先が複数あります。各URLを確認し、不要な設定だけを整理して1件にするとコピーできます。','There are several saved endpoints. Check each URL and remove only unused settings so one remains available to copy.'];
 return https?['保存済みURLを確認してください。正常な既存設定は保存・停止せず再利用できます。','Check the saved URL. A working configuration can be reused without resaving it or stopping the service.']:['',''];
}
function credentialNote(v,https,transportSelected){
 if(!transportSelected)return ['',''];
 if(https)return ['接続資格が必要なときは、接続先を照合し、AIサービスのコネクターにある秘密欄で使います。','If a credential is needed, verify the endpoint and use the AI service connector’s secret field.'];
 if(v.new)return ['登録で接続資格が発行されます。続けて、入力した名前のAIに渡す接続情報をコピーできます。','Registration issues a credential. Then copy the connection information for the AI you named.'];
 if(v.credentialMode==='profile')return ['既存の登録を使う起動情報を、'+v.name+' のチャットに貼り付けます。','Paste the launch information for the existing registration into '+v.name+'’s chat.'];
 return ['接続資格を使えない場合に、接続情報と一緒にコピーして '+v.name+' のチャットに貼り付けます。','If the credential is unavailable to the AI, copy it with the connection information and paste it into '+v.name+'’s chat.'];
}
function render(v){
 view=v;if(v.unavailable||v.mode!=='setup'||v.transport!=='remote'||v.selected!=='https'||!v.remote?.bindings.some(b=>bindingKey(b)===inspection?.key))inspection=null;
 label('message',v.message||'',v.messageEn||'');
 if(v.unavailable){
  for(const id of ['setup','confirm','revoke','cleanup','shared','retirement','support'])show(id,false);
  label('message','状態を取得できません。完了済みの変更を含め、状態の再確認が必要です。'+(v.message||''),
   'The current state is unavailable. Recheck it, including any changes already completed.'+(v.message&&v.message!=='取得できません'?' '+v.message:''));
  return;
 }
 const titles={guide:['ファイルを読めないAI向け案内','Instructions for an AI that cannot read files'],setup:['AIの個別接続設定','Individual AI connection settings'],confirm:['登録済みAIの設定と接続状況','Registered AI settings and connection status'],revoke:['AIの接続解除','Disconnect the AI']};
 if(titles[v.mode])label('title',...titles[v.mode]);
 for(const id of ['guide','setup','confirm','revoke'])show(id,v.mode===id);
 show('additional',['guide','setup'].includes(v.mode));show('resolve',v.unknown);
 label('role','担当する役割：'+v.role,'Intended role: '+englishRole(v.role));
 label('target',v.new?'新しいAIの接続':'対象AI：'+v.name,v.new?'Connect a new AI':'Target AI: '+v.name);show('name-row',v.new);
 if(v.new&&v.name&&!$('name').value)$('name').value=v.name;
 $('transport').value=v.transport||'';$('selected').value=v.selected||'';show('remote-row',v.transport==='remote');show('environment',v.mode==='setup'&&v.transport==='remote');
 label('https-env',v.remote?.manualOnly?'HTTPSの保存済み自動設定を無効にする…':'Core起動時のHTTPS状態復元…',
  v.remote?.manualOnly?'Disable saved HTTPS auto-start…':'Restore HTTPS state at Core startup…');
 $('https-env').disabled=!!v.remote?.manualOnly&&!v.remote.canDisableAuto;
 if(v.transport==='remote')label('environment-state','Tunnel：'+(v.tunnel?.state||missing[0])+' / HTTPS：'+(v.remote?.state||missing[0]),
  'Tunnel: '+(v.tunnel?.state||missing[1])+' / HTTPS: '+(v.remote?.state||missing[1]));
 else label('environment-state',v.transport==='local'?v.localGuide:'',v.transport==='local'?v.localGuideEn:'');
 label('connection-state','接続状態：'+v.observation.state,'Connection status: '+v.observationEn.state);
 label('guidance-status',v.guidance?.status||'',v.guidance?.statusEn||'');
 show('support',v.mode!=='revoke'&&!!v.guidance);
 if(v.guidance){
  label('support-title','利用形態と復旧手順 / v'+v.guidance.version,'Client setup and recovery / v'+v.guidance.version);
  label('support-verification',v.guidance.verification.ja,v.guidance.verification.en);
  const list=$('support-services');list.replaceChildren();
  for(const row of v.guidance.services){
   const dt=document.createElement('dt'),dd=document.createElement('dd');
   dt.textContent=row.name;
   localize(dd,language=>row.guidance[language]);
   list.append(dt,dd);
  }
 }
 const https=v.transport==='remote'&&v.selected==='https';show('https',v.mode==='setup'&&https);
 const transportSelected=v.transport==='local'||Boolean(v.selected);
 show('copy',transportSelected);
 show('secret',v.mode==='setup'&&https);
 label('rotate',(v.name?v.name+' の':'')+'接続資格を再発行する…','Reissue connection credential'+(v.name?' for '+v.name:'')+'…');
 label('copy',https?'接続先URLをコピー':v.replacing?'このAIへの交代手続きへ…':v.new?'このAIを登録して接続資格を発行する…':v.credentialMode==='profile'?'既存の起動情報をコピー…':v.name+' の接続資格をコピー…',
  https?'Copy endpoint URL':v.replacing?'Continue replacement with this AI…':v.new?'Register AI and issue credential…':v.credentialMode==='profile'?'Copy existing launch information…':'Copy credential for '+v.name+'…');
 label('save',v.replacing?'このAIへの交代手続きへ…':v.new?'このAIを登録して接続先を保存する…':'接続先を保存する…',
  v.replacing?'Continue replacement with this AI…':v.new?'Register this AI and save the endpoint…':'Save endpoint…');
 label('secret',(v.name?v.name+' の':'')+'接続資格をコピー（秘密欄用）…','Copy credential'+(v.name?' for '+v.name:'')+' (secret field)…');
 label('credential-note',...credentialNote(v,https,transportSelected));
 $('copy').disabled=v.unknown||!v.transport||(v.transport==='remote'&&!v.selected)||(v.selected==='tunnel'&&v.tunnel?.state!=='READY')||(https&&(!v.remote||v.remote.bindings.length!==1));
 label('setup-status',...setupStatus(v,https));
 label('hostname-source',v.remote?.hostnameSource||'',v.remote?.hostnameSourceEn||'');if(document.activeElement!==$('hostname'))$('hostname').value=v.remote?.hostname||'';
 $('save').disabled=v.unknown||!v.remote||v.remote.bindings.length>1;
 $('secret').disabled=v.new||v.credentialMode!=='code'||v.remote?.bindings.length!==1;
 // Preserve endpoint controls across unchanged background/focus reads so a
 // pressed or focused button survives until its native click/key activation.
 const rows=v.remote?.bindings||[],rowsKey=JSON.stringify(rows);
 if($('bindings').dataset.rowsKey!==rowsKey){
  $('bindings').replaceChildren();
  for(const b of rows){
   const div=document.createElement('div');div.className='binding-row';div.dataset.bindingId=b.bindingId;
   const url=document.createElement('p');url.textContent='https://'+b.host+b.path;div.append(url);
   for(const [op,ja,en] of [['inspect','公開経路を確認・再照合','Verify endpoint routing'],['remove','この設定を削除…','Remove this setting…']]){
    const button=document.createElement('button');localized(button,ja,en);button.onclick=()=>act(op,b.bindingId);div.append(button);
   }
   const result=document.createElement('p');result.className='binding-result';result.dataset.bindingId=b.bindingId;result.setAttribute('role','status');div.append(result);
   const command=document.createElement('button');command.className='copy-serve';command.hidden=true;
   localized(command,'Serve コマンドをコピー','Copy Serve command');command.onclick=()=>act('copyServe',b.bindingId);
   div.append(command);$('bindings').append(div);
  }
  $('bindings').dataset.rowsKey=rowsKey;
 }
 showInspection();
 renderFacts(v);
 if(document.activeElement!==$('rename-name'))$('rename-name').value=v.name;
 show('retirement',!!v.retirement);
 const retirement=v.retirement;
 label('retirement-state',retirement?['資格：'+retirement.qualification,'Core内の対象設定：'+retirement.settings,'共有HTTPS：'+retirement.shared,'外部設定：'+retirement.external,...retirement.endpoints].join('\n'):'',
  retirement?['Credential: '+(retirement.qualification==='失効済み'?'Revoked':'Active'),
   'Core settings: '+({'対象設定が残っています':'Settings remain','対象設定なし':'No settings remain'}[retirement.settings]||'Could not verify'),
   'Shared HTTPS: '+(retirement.shared==='確認できません'?'Could not verify':retirement.shared),
   'External settings: Core does not remove them automatically. Check the target and current values before removing unused routes or AI service settings.',...retirement.endpoints].join('\n'):'');
 $('revokeOnly').disabled=v.status!=='active'||v.unknown;
 const revoked=v.status==='revoked';
 label('revoke-target',v.name+' / '+v.role+(revoked?'：資格は解除済みです。過去の履歴は保持されています。':''),
  v.name+' / '+englishRole(v.role)+(revoked?': The credential is revoked. Past history is retained.':''));
 $('revoke-button').disabled=revoked||v.unknown;
 const cleanup=v.mode==='revoke'?v.remote?.bindings:v.remote?.cleanup;
 show('cleanup',cleanup?.length>0&&(v.mode!=='revoke'||revoked));
 const endpoints=(cleanup||[]).map(b=>'https://'+b.host+b.path).join('\n');
 label('cleanup-state',endpoints+'\n整理するまで、共有HTTPSの次回起動・Core起動時の準備は全担当で保留されます。ローカル・Tunnelはこの保留で停止しません。',
  endpoints+'\nShared HTTPS cannot start for any participant until cleanup finishes. Local and Tunnel connections continue independently.');
 $('cleanup-button').disabled=v.mode==='revoke'&&!revoked;
 show('shared',v.mode==='revoke'||v.mode==='setup'&&v.transport==='remote');
 const hold=v.remote?.hold,running=v.remote?.running;
 label('shared-state','共有HTTPS：'+(v.remote?.state||missing[0])+'\n'+(v.remote?.preference||'HTTPSの保存設定を取得できません')+
  (hold?'\n解除済み設定が残るため次回起動・Core起動時の準備は全担当で保留。対象役割 → AI接続設定 → AIの解除から整理できます。':'')+
  (running&&hold?'\n現在動いている共有HTTPSは、資格失効だけでは止まりません。':''),
  'Shared HTTPS: '+(v.remote?.state||missing[1])+'\n'+(v.remote?.preferenceEn||'Saved HTTPS preferences are unavailable.')+
  (hold?'\nSettings for a revoked participant prevent the next start for everyone. To clean up, choose the role, then AI connection settings → Disconnect AI.':'')+
  (running&&hold?'\nThe current HTTPS service continues running until it is stopped.':''));
}
function readFailed(e){inspection=null;showInspection();label('message','状態を取得できません。'+e.message,'The current state is unavailable. '+e.message);for(const id of ['setup','confirm','revoke','cleanup','shared','retirement','support'])show(id,false);}
function refresh(){
 if(busy)return;
 if(refreshing)return refreshing;
 // An accepted action owns the controls until its final read has completed.
 // Do not let an earlier background read repaint that action's pending state.
 refreshing=(async()=>{try{const v=await api.read();if(!busy)render(v);}catch(e){if(!busy)readFailed(e);}finally{refreshing=null;}})();
 return refreshing;
}
function operationError(error){
 const reasons={
  HOSTNAME_REQUIRED:['新しいAIのHTTPSホスト名を確認してください。','Check the new AI’s HTTPS hostname.'],
  REMOTE_STATE_UNAVAILABLE:['設定の対象を確認できません。通常の解除は保留します。必要な場合は「設定を残して資格だけ失効する…」を選択できます。','Core could not verify the settings. If necessary, you can revoke the credential and retain the settings.'],
  STALE:['情報が変わりました。状態を読み直し、同じ対象か確認してください。','The information changed. Refresh it and check the intended target.'],
  PROFILE_REQUIRES_EXPLICIT_ROTATE:['既存profileはローカル接続で再利用できます。Remoteを使う必要がある場合だけ、確認画面の「接続資格を再発行する…」から本人が資格更新を判断してください。','The existing profile can be reused locally. If Remote is needed, the Operator can decide whether to reissue the credential from the confirmation screen.'],
  BINDING_STALE:['保存済み接続先と現在の資格・役割が一致しません。対象と変更履歴を確認し、必要な場合だけ同じ接続先を保存し直してください。','The saved endpoint does not match the current credential or role. Check the target and change history. Save the same endpoint again only if needed.'],
  NAME_REQUIRED:['新しいAIの名称を入力してください。','Enter a name for the new AI.'],
  SAVE_NEW_BINDING_FIRST:['HTTPSで交代する場合は、新しいAIの接続先を保存してから旧設定を整理してください。','For an HTTPS replacement, save the new AI’s endpoint before removing the old settings.'],
  SETTINGS_SAFETY_HOLD:['旧client設定の書込み・復元は保留中です。保全記録を確認してください。','Writing or restoring the previous client’s settings is on hold. Check the preservation record.'],
  SERVE_ROUTE_UNVERIFIED:['対象URLの「公開経路を確認・再照合」でホストと転送先の一致を確認してください。','Use “Verify endpoint routing” next to the URL to check the hostname and forwarding target.'],
 };
 const code=Object.keys(reasons).find(k=>new RegExp('\\b'+k+'\\b').test(error));
 const [ja,en]=reasons[code]||['',''];
 return {
  message:'操作を完了できませんでした。完了済みの登録・変更は保持されます。自動再送はしません。\n'+(ja?ja+'\n':'')+error,
  messageEn:'The operation could not be completed. Completed registrations and changes were retained. Core will not retry automatically.\n'+(en?en+'\n':'')+error,
 };
}
async function act(op,value){
 if(busy)return;
 busy=true;const controls=[...document.querySelectorAll('button,input,select,textarea')],old=controls.map(c=>c.disabled);
 controls.forEach(c=>c.disabled=true);text('message','');inspection=null;
 const inspected=op==='inspect'?view?.remote?.bindings.find(b=>b.bindingId===value):null;
 if(inspected)inspection={key:bindingKey(inspected),message:'公開経路を確認しています…',messageEn:'Checking endpoint routing…'};
 showInspection();let error='',copied=false;
 try{
  await refreshing;const r=await api[op](value);copied=!!r?.copied;
  if(op==='inspect'){
   if(!inspection||r?.inspection?.bindingId!==value||typeof r.inspection.message!=='string')throw Error('STALE');
   inspection.message=r.inspection.message;
   inspection.messageEn=r.inspection.messageEn;
   inspection.canCopyServe=r.inspection.canCopyServe===true;
  }
 }catch(e){
  error=e.message;
  if(inspection)Object.assign(inspection,operationError(error));
 }
 finally{
  let next,readError;try{next=await api.read();}catch(e){readError=e;}
  controls.forEach((c,i)=>c.disabled=old[i]);if(readError)readFailed(readError);else render(next);busy=false;
  if(copied&&!readError){
   const https=next.transport==='remote'&&next.selected==='https';
   if(op==='secret')label('message','コピーしました。'+next.name+' のコネクターの秘密欄に貼り付けてください。','Copied. Paste it into the secret field for '+next.name+'’s connector.');
   else if(op==='copy')label('message','コピーしました。'+next.name+(https?' のコネクター設定で接続先URLを使ってください。':' のチャットに貼り付けてください。'),
    https?'Copied. Use the endpoint URL in '+next.name+'’s connector settings.':'Copied. Paste it into '+next.name+'’s chat.');
   else if(op==='copyServe')label('message','確認済みのServeコマンドをコピーしました。','Copied the verified Serve command.');
   else label('message','コピーしました。指定された相手・貼付先へ渡してください。','Copied. Pass it only to the intended recipient or destination.');
  }
  if(error&&!(op==='inspect'&&inspection)){const display=operationError(error);label('message',display.message,display.messageEn);}
  if(op==='inspect'&&!inspection&&!error&&!readError)label('message','接続先が変わったため確認結果を表示していません。対象URLを再確認してください。','The endpoint changed during the check. Verify the intended URL again.');
 }
}
for(const op of ['continue','rotate','resolve','start','stop','secret','revokeOnly','diagnostic'])$(op).onclick=()=>act(op);
$('revoke-button').onclick=()=>act('revoke');$('cleanup-button').onclick=()=>act('cleanup');$('copy').onclick=()=>act('copy',$('name').value);$('save').onclick=()=>act('save',{name:$('name').value,hostname:$('hostname').value});$('rename').onclick=async()=>{await act('rename',$('rename-name').value);show('rename-editor',false);};$('rename-cancel').onclick=()=>show('rename-editor',false);
$('transport').onchange=()=>act('select',$('transport').value);$('selected').onchange=()=>act('select',$('selected').value);$('tunnel').onclick=()=>act('environment','tunnel');$('https-env').onclick=()=>act('environment','https');$('apply-note').onclick=()=>act('note',$('note').value);$('copy-section').onclick=()=>act('section',$('section').value);$('close').onclick=()=>window.close();api.onRefresh(refresh);refresh();
