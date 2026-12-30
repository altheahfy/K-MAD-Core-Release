"use strict";
const path=require('node:path');
function confirmationQuestion(preview,documentPath){
 if(typeof documentPath!=='string'||!documentPath||!Number.isInteger(preview.claimRef?.revision))throw Error('INVALID_CONFIRMATION_TARGET');
 return displayQuestion(documentPath,preview.claimRef.revision);
}
function displayQuestion(documentPath,revision){
 if(typeof documentPath!=='string'||!documentPath||!Number.isInteger(revision))throw Error('INVALID_CONFIRMATION_TARGET');
 return path.basename(documentPath)+' の実装 r'+revision+' を承認しますか？';
}
function confirmationNotice(preview){
 const items=preview?.operatorCheck?.items;
 if(!Array.isArray(items)||items.some(i=>!i||!Array.isArray(i.testIds)||['steps','expected'].some(k=>typeof i[k]!=='string')))throw Error('INVALID_CONFIRMATION_CHECK');
 return displayNotice(!!preview.pendingOperatorTests?.length);
}
function displayNotice(requiresOperatorUse){
 if(!requiresOperatorUse)return '提出結果と独立レビューを確認し、この版の実装を承認してください。';
 return '詳細画面の手順で実物を確認し、期待結果と一致した場合に承認してください。未確認・不一致なら見送り、担当Agentへ結果を伝えてください。';
}
module.exports={confirmationQuestion,confirmationNotice,displayQuestion,displayNotice};
