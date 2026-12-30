import {clearLocalization,localize} from './display-text.mjs';
const $=id=>document.getElementById(id),api=window.remoteBinding;
let data,busy=false,dirty=false,initialized=false,bindingKey,commandKey;const baselines=new Map();
const routeKey=()=>JSON.stringify([data?.binding,data?.revision]);
const idle=()=>data&&!data.running&&!data.stopping&&data.activeWorkers===0;
function show(){
 if(!data)return;
 if(data.unavailable){
  $('copy-serve').hidden=true;commandKey=undefined;
  for(const id of ['target','observation','status','shared','shared-note','endpoint','hostname-source','next','invalid','serve-state','serve-detail','result'])$(id).textContent='';
  $('status').textContent='確認できません。更新してください。';$('hostname').value='';$('hostname').disabled=true;
  document.querySelectorAll('button').forEach(b=>{b.disabled=!['cancel','refresh'].includes(b.id)||busy&&b.id==='refresh';});return;
 }
 const p=data.participant,b=data.binding,o=data.observation;
 $('target').textContent=p.name+' / '+p.role+' / '+data.participantId+' / '+(p.status==='active'?'登録済み':'解除済み');
 $('observation').textContent=o?.checkedAt?'最終実確認：'+o.checkedAt+'（現在オンラインとは限りません）':o?.state==='接続記録取得不能'?o.state:'AIの実応答未確認';
 $('status').textContent='共有HTTPS：'+({running:'起動中（実応答確認とは別です）',stopped:'停止中',stopping:'停止処理中',failed:'起動できませんでした'}[data.state]||'未確認')+' / 処理中 '+data.activeWorkers+'件'+(data.reason?' / '+data.reason:'');
 $('shared').textContent=data.sharedNames;$('shared-note').textContent=data.settingsNote;
 $('endpoint').textContent=b?'https://'+b.host+b.path:'この担当のHTTPS接続先は未保存です。';
 $('hostname-source').textContent=data.hostnameSource==='other'?'既存設定からの候補です。接続対象AIからの到達は未確認です。':data.hostnameSource==='saved'?'この担当の保存済み設定です。':'';
 $('editing').hidden=data.mode!=='edit';
 $('save').disabled=busy||!data.settingsKnown||!idle()||data.bindings.length>1||p.status!=='active'||p.credentialMode!=='code';
 $('hostname').disabled=busy||data.mode!=='edit';$('remove').disabled=busy||!data.settingsKnown||!b;
 $('start').disabled=busy||!data.settingsKnown||data.running||data.stopping||data.activeWorkers>0;
 $('stop').disabled=busy||!data.settingsKnown||idle();$('inspect').disabled=busy||!b;$('copy-connection').disabled=busy||!b||p.status!=='active';$('refresh').disabled=busy;
 $('copy-serve').disabled=busy;$('copy-serve').hidden=!commandKey||routeKey()!==commandKey||data.bindings.length!==1;
 $('next').textContent=data.running?'接続先の保存には共有HTTPSの一時停止が必要です。このHTTPS経路を利用中のAIに影響します。ローカル・Tunnel経路はこの操作では停止しません。':data.stopping?'受け付けた処理の終了を待っています。保存・削除は停止完了後に進めます。':b?'公開経路を照合してから共有通信を再開してください。保存だけでは接続確認は完了しません。':'保存すると新しいURLになります。公開経路の追加とAIサービス側のURL・秘密欄の設定が必要です。';
 $('invalid').textContent=data.invalid.length?'起動前に整理・更新が必要な保存設定：\n'+data.invalid.map(x=>x.label+' — '+x.status).join('\n')+'\n解除済みは「対象役割 → AI接続設定 → AIの解除 → 解除済み・設定整理待ちの対象」で該当設定だけを削除し、資格変更後の有効担当は接続先を再保存してください。新規担当を保存してから旧設定を整理すると共有portを引き継げます。':'';
 if(!data.settingsKnown)$('next').textContent='保存設定の対象情報を確認できないため、設定変更と起動を保留します。停止だけを行う場合はリモート接続環境の設定 → HTTPS → 停止を選んでください。';
 if(data.bindings.length>1)$('next').textContent='複数の接続先があるため更新できません。登録済みAIの設定と接続状況 → 対象AI → 既存の接続設定を開く…でRemote MCP／HTTPSを選び、各URLを確認して不要な設定だけを削除してください。';
}
async function refresh(){
 data=await api.read();
 if(data.unavailable){bindingKey=undefined;initialized=false;dirty=false;show();return;}
 const nextKey=JSON.stringify(data.binding);if(bindingKey!==nextKey){$('serve-state').textContent='Serve：未確認';$('serve-detail').textContent='';bindingKey=nextKey;}
 if(!initialized||!dirty)$('hostname').value=data.defaultHostname;initialized=true;show();
}
const messages={CREDENTIAL_STALE:'資格または役割が変わりました。対象の接続設定とAIサービスの秘密欄を更新してください。',STOP_REMOTE_FIRST:'共有通信を停止してから保存してください。',STALE:'設定が変更されました。最新の表示を確認してから操作してください。',REMOTE_STOP_PENDING:'停止完了を確認できません。設定は変更せず保留します。結果不明の操作は再送しません。',AUTH_STALE:'担当の状態が変わりました。閉じて登録・接続記録を更新してください。',SETUP_REQUIRED:'接続先が未設定です。',REMOTE_START_FAILED:'共有通信を起動できません。保存先portと設定を確認してください。'};
async function run(work,{reload=true,success=''}={}){
 if(busy)return;busy=true;$('error').textContent='';show();
 try{clearLocalization($('result'));const r=await work();if(reload)await refresh();if(r?.cancelled)$('result').textContent='設定は変更していません。共有通信の状態は上の表示を確認してください。';else if(success)$('result').textContent=success;return r;}
 catch(e){$('error').textContent=Object.entries(messages).find(([k])=>e.message.includes(k))?.[1]||'操作を完了できませんでした。自動再試行せず、状態を確認してください。';try{await refresh();}catch{data={unavailable:true};show();}}
 finally{busy=false;if(data)show();else document.querySelectorAll('button').forEach(b=>{if(b.id!=='cancel'&&b.id!=='refresh')b.disabled=true;});}
}
$('hostname').oninput=()=>{dirty=true;};$('cancel').onclick=()=>window.close();$('refresh').onclick=()=>run(refresh,{reload:false});
$('stop').onclick=()=>run(()=>api.stop(),{success:'共有通信は停止中です。設定を確認して保存・削除へ進めます。'});
$('start').onclick=()=>run(()=>api.start(),{success:'共有通信を起動しました。AIの実応答を確認してください。'});
$('save').onclick=()=>run(async()=>{const r=await api.save({participantId:data.participantId,hostname:$('hostname').value.trim().toLowerCase(),header:'bearer',expectedRevision:data.revision});if(!r.cancelled)dirty=false;return r;},{success:'接続先を保存しました。公開経路を確認し、共有通信を再開してAI側設定・実応答確認へ進んでください。'});
$('remove').onclick=()=>run(()=>api.remove({bindingId:data.binding.bindingId,expectedRevision:data.revision}),{success:'対象の接続先設定を削除しました。登録・資格の状態と履歴は保持されています。他の有効担当があれば共有通信を再開できます。'});
$('copy-connection').onclick=()=>run(()=>api.connection(data.binding.bindingId),{success:'秘密を含まない接続情報をコピーしました。'});
$('copy-serve').onclick=()=>run(async()=>{
 commandKey=undefined;
 await api.copyServe(data.binding.bindingId);
 localize($('result'),'serveCommandCopied');
},{reload:false});
$('inspect').onclick=()=>run(async()=>{
 commandKey=undefined;
 const r=await api.inspect(data.binding.bindingId),before=baselines.get(r.bindingId);
 if(r.canCopyServe)commandKey=routeKey();
 $('serve-state').textContent='Serve：'+({same:'対象経路が一致・再設定不要',absent:'対象経路が未設定',conflict:'競合あり・変更せず確認',unsupported:'この構造は自動照合できません'}[r.state]||'未確認');
 $('serve-detail').textContent=(r.command?'必要な一回分の公式手順（許可されたAIまたは本人が実行）\n'+r.command+'\n':'')+
  (before&&r.unrelatedDigest?(before===r.unrelatedDigest?'前回照合から他用途設定の変化は検出されませんでした。':'他用途設定が変わっています。操作を止めて確認してください。'):'最初の観測です。設定後に再照合してください。')+'\nCoreはServeを書き換えません。外部writerとの原子的保証ではありません。';
 if(r.unrelatedDigest&&!before)baselines.set(r.bindingId,r.unrelatedDigest);
 return r;
},{reload:false});
run(refresh,{reload:false});
