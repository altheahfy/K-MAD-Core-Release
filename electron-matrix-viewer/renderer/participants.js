'use strict';
const $=id=>document.getElementById(id);let context;
window.participants.read().then(s=>{
 context=s;const c=s.candidate;
 const titles={enroll:'担当AIを登録する',reenroll:'新しい担当として登録し直す',replace:'別のAIへ交代する',rename:'表示名・説明を変更する',metadata:'引き継いだ会話・資料を記録'};
 $('title').textContent=titles[s.intent];$('role').textContent=s.roleLabel+(s.participant?' / 現在の対象：'+s.participant.name+'（'+s.participantId+'）':'');
 for(const k of ['name','connection','nonContribution'])$(k).value=c[k];$('sourceRefs').value=c.sourceRefs.join('\n');
 if(s.intent==='metadata'){$('name').readOnly=true;$('connection').readOnly=true;$('details').open=true;}
 if(s.intent==='rename')$('details').open=true;
 $('submit').disabled=false;$('name').focus();
}).catch(()=>{$('error').textContent='入力画面を準備できません。閉じて登録・接続記録を更新してください。';});
$('cancel').onclick=()=>window.close();
$('submit').onclick=async()=>{
 if(!context)return;
 try{
  const name=$('name').value.trim(),connection=$('connection').value.trim()||name;
  if(!name)throw Error('表示名を入力してください');
  await window.participants.candidate({name,connection,nonContribution:$('nonContribution').value,sourceRefs:$('sourceRefs').value.split('\n').map(x=>x.trim()).filter(Boolean)});
 }catch(e){$('error').textContent=e.message;}
};
