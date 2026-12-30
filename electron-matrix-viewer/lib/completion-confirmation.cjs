"use strict";
const path=require('node:path');
function confirmationQuestion(p,documentPath){
 return displayQuestion(documentPath,p.bcheckRef.revision);
}
function displayQuestion(documentPath,bcheckRevision){
 const name=path.basename(documentPath).replace(/\s+/g,' ').trim();
 const label=name.length>80?name.slice(0,35)+'…'+name.slice(-44):name;
 return `${label} の最終Completion（B-check r${bcheckRevision}）を確定しますか？`;
}
function confirmationNotice(p){
 return displayNotice(!!p.pendingOperatorTests?.length);
}
function displayNotice(requiresOperatorUse){
 return requiresOperatorUse
  ? '詳細画面の手順で試用し、期待結果と一致した場合に確定してください。未確認・不一致なら見送り、担当Agentへ結果を伝えてください。'
  : '受理済みの実績、B-check、独立レビューを確認して完了を確定してください。';
}
module.exports={confirmationQuestion,confirmationNotice,displayQuestion,displayNotice};
