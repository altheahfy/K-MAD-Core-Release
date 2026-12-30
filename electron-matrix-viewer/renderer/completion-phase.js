import {localize,workflowLabel} from './display-text.mjs';
// Presentation only: readiness is owned by the host, never inferred from PASS.
export const completionLabels={actual:'Actual',bcheck:'B-check',review:'Standing Core',decision:'Operator Decision'};
const sameRef=(a,b)=>!!a&&!!b&&['kind','id','revision','digest'].every(k=>a[k]===b[k]);
export function completionBindingCurrent(v){
 const c=v.completionData,p=c?.presentation;
 if(v.currentProgress&&(v.currentProgress.availability!=='available'||
    v.currentProgress.context.roundId!==c?.roundId||
    !sameRef(v.currentProgress.context.fixedPlanRef,c?.subject?.fixedPlanRef)||
    !sameRef(v.currentProgress.context.approvedDesignRef,c?.subject?.designApprovalRef)))return false;
 return v.progressCurrent===true&&p?.version===1&&!!c.subjectDigest&&
  p.context?.roundId===c.roundId&&p.context?.subjectDigest===c.subjectDigest&&
  JSON.stringify(p.context?.identity)===JSON.stringify(c.subject?.identity);
}
// Banner priority requires an accepted, exactly bound Completion subject.
export function completionLane(v){
 if(v.progressCurrent!==true||v.completionError||v.executionError)return 'unknown';
 if(completionBindingCurrent(v))return 'completion';
 if(!v.completionData||v.completionData.problem==='COMPLETION_IMPLEMENTATION_REQUIRED')return 'plan';
 return 'unknown';
}
export function deriveCompletionPhase(v){
 const c=v.completionData,p=c?.presentation,valid=p?.version===1;
 const unavailable=v.progressCurrent===false||v.completionError||v.executionError;
 const stage=!unavailable&&valid&&completionLabels[p.activeStage]&&!c.completedCurrent?p.activeStage:null;
 const retained=c?.retainedDecision;
 const historical=retained?.decisionRef&&retained.subject?.identity?.documentId===v.expected?.documentId&&retained.subject?.roundId===c.roundId;
 const rows={};
 for(const key of Object.keys(completionLabels)){
  const s=valid?p.stages[key]:null;
  let text='確認できません・再取得',tone='warning';
  if(!c&&!unavailable){text='Waiting（対象round選択）';tone='waiting';}
  else if(s&&!unavailable){
   const upstream=!c.subject?'Actual':key==='review'?'B-check':'SC';
   if(s.availability==='unavailable')text='確認不可・再取得';
   else if(s.availability==='absent'){
    text=key==='actual'?'Waiting（Implementation受理）':key==='bcheck'?'Waiting（未提出）':key==='review'&&stage==='review'?'Waiting（独立レビュー）':'Waiting（'+upstream+'待ち）';tone='waiting';
   }else if(s.currentness==='current'){
    text=key==='actual'?'受理済み':s.storedVerdict||'現在利用可';tone='done';
    if(s.storedVerdict==='FAIL')tone='failure';
    if(s.storedVerdict==='REVIEW_REQUIRED'){text=c.completedCurrent?'本人確認済み（保存時 REVIEW_REQUIRED）':c.ready&&c.pendingOperatorTests?.length?'本人の試用待ち':'要確認';tone=c.completedCurrent?'done':c.ready?'waiting':'warning';}
    if(s.issues?.some(i=>i.code==='COMPLETION_BCHECK_REQUIRED')){text='要確認（保存時PASS・AC／所見不整合）';tone='warning';}
   }else if(key==='bcheck'&&s.currentness==='stale'){
    text='Waiting（再提出・'+(s.withdrawn?'撤回済み':'対象更新')+'）';tone='waiting';
    if(s.storedVerdict==='FAIL'){text+=' ／ 保存時 FAIL';tone='failure';}
   }else{
    text=(s.storedVerdict?'保存時 '+s.storedVerdict+' ／ ':'')+(s.currentness==='stale'?'現在利用不可':'現在性未確認');
    if(s.storedVerdict==='FAIL')tone='failure';
   }
   if(s.issues?.some(i=>i.code==='RULE_SET_MISMATCH'))text+=' ／ Rule Set不一致';
   if(key==='decision'&&c.completedCurrent){text='最終Completion確定済み';tone='done';}
   else if(key==='decision'&&c.ready){text=c.pendingOperatorTests?.length?'Waiting（本人試用・COMPLETE判断）':'Waiting（COMPLETE判断）';tone='waiting';}
  }
  if(key==='decision'&&historical&&!c.completedCurrent){
   text=retained.status==='assessment-only'?'完了決定を保持／評価更新後・Gap分析へ':'完了決定を保持／現在との差分を確認';tone='warning';
  }
  rows[key]={text,tone,current:stage===key};
 }
 return {stage,rows,text:historical&&!c.completedCurrent?rows.decision.text:stage?rows[stage].text:c?.completedCurrent?'COMPLETE':'確認不可・再取得'};
}

// Resolve one exact immutable record. No review_request collection or writes.
export async function resolveCompletionRecord(api,v,stage,reference,isCurrent){
 let offset=0,digest=null,text='';
 for(;;){
  if(!isCurrent())return null;
  const r=await api.progressDetail({expected:v.expected,authorization:v.authorization,stage,
   roundId:v.completionData.roundId,reference,readPage:digest?{offset,contentDigest:digest}:{offset}});
  if(!isCurrent())return null;
  if(!r.ok)throw Error(r.error?.code||'取得失敗');
  const p=r[stage+'Data']?.page;
  if(!p||p.offset!==offset||(digest&&p.contentDigest!==digest)||typeof p.text!=='string')throw Error('ページの対象が一致しません');
  digest=p.contentDigest;text+=p.text;
  if(p.complete){const record=JSON.parse(text);
   if(record.id!==reference.id||record.revision!==reference.revision)throw Error('原記録の参照が一致しません');
   return record;
  }
  if(!(p.nextOffset>offset))throw Error('ページを続行できません');offset=p.nextOffset;
 }
}

const completionFields = Object.freeze({
 review:['独立レビュー','Independent review'], report:['報告','Report'], priorClosure:['前段所見の充足','Resolution of prior findings'],
 reuse:['証拠の再利用','Evidence reuse'], operatorCheck:['本人の試用','Operator use'], steps:['手順','Steps'],
 testId:['検証','Test'], testIds:['検証','Tests'], designActionId:['設計の仕事','Design work'], implementationRefs:['実装根拠','Implementation grounds'],
 pendingOperatorTests:['本人試用待ち','Pending Operator use'], verificationFulfillment:['決定時の充足','Fulfillment at decision'],
 actual:['実績','Actual'], executedTests:['実施試験','Executed tests'], coverage:['対象範囲','Coverage'], limits:['限界','Limits'],
 limitations:['制約','Limitations'], implementation:['実装','Implementation'], sourceRefs:['原典参照','Source references'],
 acChecks:['AC別の照合','Checks by acceptance criterion'], acId:['AC','AC'], result:['結果','Result'], reason:['理由','Reason'],
 actualRefs:['Actual参照','Actual references'], evidenceRefs:['証拠参照','Evidence references'], findings:['所見','Findings'],
 priorDispositions:['前段所見の処置','Disposition of prior findings'], criticalCandidates:['重要な依存候補','Potential critical dependencies'],
 ruleResults:['5 Rulesの評価','Five Rule results'], lenses:['4観点の評価','Evaluation from four perspectives'],
 coverageAssessment:['範囲の評価','Coverage assessment'], nonContribution:['非寄与','Non-contribution'],
 lineageAssessment:['独立性・来歴','Independence and provenance'], criticalRequirements:['重要な依存','Critical dependencies'],
 evidenceChecks:['証拠の検査','Evidence checks'], reusedEvidence:['再利用証拠','Reused evidence'], hypothesis:['違反仮説','Hypothesized violation'],
 selectionReason:['観測点の選定理由','Reason for selecting observations'], counterexamples:['反例','Counterexamples'],
 unknowns:['未知','Unknowns'], expected:['適用規範','Applicable requirements'], observationRefs:['観測参照','Observation references'],
 summary:['要約','Summary'], verdict:['保存判定','Saved verdict'], writer:['記録者','Recorded by'], at:['記録日時','Recorded at'],
 subject:['対象','Target'], basis:['基礎','Basis'], ruleId:['Rule','Rule'], sourceRef:['原典','Source'], id:['ID','ID'],
 revision:['版','Revision'], digest:['digest','digest'], content:['内容','Contents'], title:['名称','Name'],
 definition:['原文','Original text'], operatorConfirmation:['受理時の本人確認','Operator confirmation at acceptance'],
 response:['独立評価','Independent evaluation'], admissionRef:['admission参照','Admission reference'],
 claimRef:['Actual参照','Actual reference'], evaluationRef:['評価参照','Evaluation reference'],
});
function completionField(node,key) {
 const pair=Object.hasOwn(completionFields,key)&&completionFields[key];
 return pair?localize(node,language=>pair[language==='en'?1:0]):workflowLabel(node,key);
}
export function completionProse(parent,label,value){
 const make=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
 const section=make('section');section.className='completion-prose';section.append(completionField(make('h4'),label));
 function append(p,x){
  if(typeof x==='function'){p.append(localize(make('p'),x));return;}
  if(x===null||x===undefined){p.append(localize(make('p'),'noRecord'));return;}
  if(Array.isArray(x)){
   if(!x.length){p.append(localize(make('p'),'none'));return;}
   const list=make('ol');for(const item of x){const li=make('li');append(li,item);list.append(li);}p.append(list);
  }else if(typeof x==='object'){
   const dl=make('dl');for(const [key,val] of Object.entries(x)){dl.append(completionField(make('dt'),key));const dd=make('dd');append(dd,val);dl.append(dd);}p.append(dl);
  }else{const node=make('p',String(x));node.dataset.displayOriginal='';p.append(node);}
 }
 append(section,value);parent.append(section);
}
