import {localize} from './display-text.mjs';
const el=id=>document.getElementById(id);
const label=(id,[ja,en])=>localize(el(id),language=>language==='en'?en:ja);
const states={
 STOPPED:['停止中','Stopped'],
 STARTING:['起動中','Starting'],
 READY:['Remote接続待機可能（AIの認証成功とは別）','Ready for remote connections. Verify authentication in the AI client.'],
 RECONNECTING:['再接続中','Reconnecting'],
 STOPPING:['停止処理中','Stopping'],
 NEEDS_ATTENTION:['接続停止・更新または確認が必要','Connection stopped. Check or update settings.'],
};
const reasons={
 TUNNEL_CONFLICT:['同じTunnelが動いています。以前の起動窓を閉じてから開始してください。','This Tunnel is already running. Close the earlier Tunnel session before starting.'],
 TUNNEL_CONFLICT_UNKNOWN:['他のTunnelの状態を確認できません。以前の起動窓や設定を確認してください。','Could not check for another running Tunnel. Check earlier sessions and their settings.'],
 TUNNEL_AUTH_REJECTED:['providerが認証を拒否しました。キーの期限・権限を確認し、必要なら更新してください。','The provider rejected authentication. Check the key’s expiry and permissions, and replace it if needed.'],
 TUNNEL_KEY_REQUIRED:['キーを入力し直してください。','Enter the runtime API key again.'],
 TUNNEL_CLIENT_MISMATCH:['対応する検証済みclientを選択してください。','Select the supported, verified Tunnel client.'],
 TUNNEL_RETRY_EXHAUSTED:['自動回復を止めました。接続先を確認して「開始」で再試行できます。','Automatic retries have stopped. Check the endpoint, then select Start to retry.'],
 TUNNEL_HEALTH_UNCONFIRMED:['providerの準備状態はまだ確認できません。','The provider’s readiness is unverified.'],
 STOP_TUNNEL_FIRST:['先に停止してください。','Stop the Tunnel first.'],
 UNREGISTERED:['Coreの接続環境の初期化状態を確認してください。このエラーだけを理由にAIを再登録しないでください。','Check whether the Core connection environment is initialized before considering a new AI registration.'],
 TUNNEL_SETUP_REQUIRED:['試験対象のTunnel、client、キーの設定を確認してください。','Check the Tunnel ID, client, and runtime API key.'],
 TUNNEL_STORAGE_FAILED:['Tunnel設定の保存状態を確認してください。','Check the saved Tunnel settings.'],
 TUNNEL_JOB_FAILED:['Tunnel clientの実行環境を確認してください。','Check the Tunnel client’s execution environment.'],
 TUNNEL_START_FAILED:['Tunnelを起動できませんでした。','The Tunnel could not start.'],
 TUNNEL_STOP_FAILED:['Tunnelの停止状態を確認してください。','Check whether the Tunnel stopped.'],
};
const checkResult=['操作結果を確認してください。キーは表示しません。','Check the operation result. The runtime API key is hidden.'];
let revision=0,busy=false,initialized=false;
localize(el('startup-policy'),'tunnelStartup');
localize(el('startup-label'),'startupWithCore');
localize(el('startup-help'),'tunnelAutoHelp');
localize(el('autostart-save'),'saveAutoStart');
localize(el('status'),'checkingStatus');
function show(r,fill=false){
 if(!r.ok)throw Error(r.error?.code||'TUNNEL_SETUP_REQUIRED');
 revision=r.revision;label('status',states[r.state]||['状態未確認','Status unverified']);
 label('error',r.reason?(reasons[r.reason]||checkResult):['','']);
 label('key-state',r.keyPresent?['保存済み。変更しない場合は空欄のまま。','Key saved. Leave this field blank to keep it.']:
  ['未保存。キーはチャットへ送らないでください。','Key needed. Enter it in this field only.']);
 if(fill||!initialized){el('tunnelId').value=r.settings?.tunnelId||'';el('clientPath').value=r.settings?.clientPath||'';el('autoStart').checked=Boolean(r.settings?.autoStart);initialized=true;}
 if(r.manualOnly){
  label('startup-policy',r.settings?.autoStart?[
   '開発版のTunnelは手動起動のみです。保存済みの連動設定は有効ですが、起動時は適用しません。設定を保存すると連動を解除します。',
   'Development Core starts the Tunnel manually. Automatic startup is saved and inactive. Saving settings turns it off.',
  ]:['開発版のTunnelは手動起動のみです。連動設定は無効です。','Development Core starts the Tunnel manually. Automatic startup is disabled.']);
  el('autoStart').checked=false;
  el('autoStart').disabled=true;
  label('startup-label',['Coreとの連動起動は開発版では利用できません。','Automatic startup is unavailable in Development Core.']);
  label('startup-help',['キーはこのWindowsユーザー用に保存されます。次回も手動で開始してください。','The key is saved for this Windows user. Start the Tunnel manually next time.']);
  label('autostart-save',['保存済みの連動設定を無効にする','Disable saved automatic startup']);
 }
 const active=['STARTING','READY','RECONNECTING','STOPPING'].includes(r.state);
 for(const id of ['save','save-start','choose','tunnelId','key'])el(id).disabled=active;
 el('autostart-save').disabled=!r.settings||r.state==='STOPPING'||Boolean(r.manualOnly&&!r.settings.autoStart);
 el('start').disabled=active;el('stop').disabled=!active||r.state==='STOPPING';el('delete').disabled=!r.keyPresent||r.state==='STOPPING';
}
async function act(fn,fill=false){if(busy)return;busy=true;try{show(await fn(),fill);}catch(e){label('error',reasons[e.message]||checkResult);}finally{busy=false;}}
el('choose').onclick=async()=>{if(busy)return;busy=true;try{const p=await window.tunnel.chooseClient();if(p)el('clientPath').value=p;}finally{busy=false;}};
for(const [id,start] of [['save',false],['save-start',true]])el(id).onclick=()=>act(async()=>{
 const value={revision,tunnelId:el('tunnelId').value.trim(),clientPath:el('clientPath').value,autoStart:el('autoStart').checked,key:el('key').value};
 try{return await window.tunnel.save(value,start);}finally{el('key').value='';value.key='';}
},true);
el('start').onclick=()=>act(()=>window.tunnel.start());el('stop').onclick=()=>act(()=>window.tunnel.stop());el('delete').onclick=()=>act(()=>window.tunnel.delete(revision),true);
el('autostart-save').onclick=()=>act(()=>window.tunnel.autostart(revision,el('autoStart').checked),true);
act(()=>window.tunnel.status(),true);const timer=setInterval(()=>act(()=>window.tunnel.status()),5000);window.addEventListener('beforeunload',()=>{clearInterval(timer);el('key').value='';});
