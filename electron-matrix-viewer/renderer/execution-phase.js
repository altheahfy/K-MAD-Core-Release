const stages=['plan','check','review','decision'];
export const stageLabels={plan:'Plan',check:'A-check',review:'Standing Core',decision:'Operator Decision'};

// Common Owner projections only. These values guide reading; native owns admission.
const stageNames={plan:'Plan',design:'Design',implementation:'Implementation',completion:'Completion'};
const buckets={confirmed:['この版','This revision'],other:['別の版・工程','Other revisions or stages'],pending:['対象版確認待ち','Target revision unknown']};
export function approvalNotes(v,stage,language){
 const notes=[];
 const pair=(ja,en)=>language?notes.push(language==='en'?en:ja):notes.push(ja,en);
 const action=stage==='plan'?'FIX':stage==='completion'?'COMPLETE':'承認';
 const after=stage==='plan'?'approval (FIX)':stage==='completion'?'completion (COMPLETE)':'approval';
 if(v?.approvalHistory==='unavailable')pair('承認履歴を確認できません。','Approval history unavailable.');
 for(const a of [v?.postApproval,v?.priorApproval]){
  if(!a)continue;
  const rev='r'+a.subjectRef.revision,name=stageNames[stage]+' '+rev;
  const prior=a===v.priorApproval;
  const counts=a.counts;
  if(!prior&&a.state==='complete'&&counts&&!Object.values(counts).some(Boolean))continue;
  if(prior)pair('直前の承認版　'+name,'Prior approval · '+name);
  else notes.push(name);
  if(!counts||a.state==='unavailable'){
   pair(action+'後の記録を確認できません。','Records after '+after+' are unavailable.');
   continue;
  }
  if(a.state!=='complete')pair('履歴を一部しか確認できません。以下は確認できた範囲です。','Only part of the history was available. Only verified entries are shown.');
  if(counts.confirmed)pair(rev+'の'+action+'後、'+rev+'に対する問題が報告されました。','A problem was reported for '+name+' after '+after+'.');
  if(counts.other)pair('別の版または工程に対する記録があります。','At least one entry concerns another revision or stage.');
  if(counts.pending)pair('対象の版を特定できない記録があります。','At least one entry has an unknown target revision.');
 }
 if(v?.priorBasis){
  const rev='r'+v.priorBasis.subjectRef.revision;
  if(v.priorBasis.state==='reaffirmed')pair('以前の成立判断の承認版あり '+rev,'Earlier approval under a prior Outcome decision · '+rev);
  else pair('別の基礎の承認版 '+rev,'Approval under a different basis · '+rev);
 }
 return notes.join('\n');
}

// Counts come directly from the Owner. One document can contain several rows in different buckets.
export function approvalBreakdown(a,language){
 if(!a?.counts||a.state==='unavailable')return [];
 const rows=[];
 for(const [key,[ja,en]] of Object.entries(buckets)){
  const n=a.counts[key];
  if(a.state!=='complete'&&!n)continue;
  const japanese=ja+'　'+n+'件',english=en+' · '+n+(n===1?' entry':' entries');
  rows.push(language==='en'?english:language==='ja'?japanese:japanese+' / '+english);
 }
 return rows;
}
export function deriveCommonPhase(v,stage){
 const phase=basePhase(v,stage),note=approvalNotes(v,stage);
 if(note){
  phase.historyNote=note;
  phase.rows.decision.note+='\n'+note;
  if(v.approvalHistory||[v.postApproval,v.priorApproval].some(a=>a&&(a.state!=='complete'||Object.values(a.counts||{}).some(Boolean))))phase.rows.decision.tone='warning';
 }
 return phase;
}
function basePhase(v,stage){
 const names={plan:'Plan',design:'設計',implementation:'実装結果（Actual）',completion:'成果確認'};
 const checkKind=stage==='plan'?'a-check':stage==='completion'?'b-check':null;
 const rows=Object.fromEntries(['body',...(checkKind?['check']:[]),'review','decision'].map(k=>[k,{text:'未到達',note:'前段の提出と確認を待ちます。',tone:'waiting'}]));
 const p={rows,currentPart:'body',text:'状態を確認できません・再取得',canDecide:false,complete:false,headApproved:false,reasons:[]};
 const at=(part,text,note,tone='waiting')=>{p.currentPart=part;p.text=text;rows[part]={text,note:note+(part==='decision'?(p.oldApprovalNote||''):''),tone};return p;};
 if(!v||v.availability==='unavailable'){
  for(const row of Object.values(rows))Object.assign(row,{text:'取得不能',note:'状態を確認できません。参照原本を確認して再取得してください。',tone:'warning'});
  for(const [part,kind] of [['check',checkKind],['review','independent-review']])if(rows[part]&&v?.verdicts?.[kind])rows[part].text='保存 '+v.verdicts[kind]+' ／ 取得不能';
  p.reasons=(v?.issues||[]).map(i=>(i.code||'')+' '+(i.path||''));return p;
 }
 const subject=v.proposalRef,adopted=v.adoptedSubjectRef;
 p.headApproved=!!v.decisionRef&&sameRef(subject,adopted);
 const parentName={plan:'Outcomeの採用',design:'PlanのFIX',implementation:'Designの承認',completion:'Implementationの受理'}[stage];
 rows.body={text:v.withdrawn?'撤回済み':subject?(stage==='plan'?'提案済み':'提出 r'+subject.revision):(stage==='plan'?'案待ち':'未提出'),note:subject?(v.proposalCurrent?'この読取時点の現在性を確認。提出内容と採用基礎に一致しています。':'保存された'+names[stage]+'と基礎・条件を確認できます。'):'Author：'+(v.parentCurrent?'現在の基礎に基づく':parentName+'を確認した後、')+names[stage]+'を提出してください。',tone:subject?'done':'waiting'};
 const evalState=kind=>v.evaluationStates?.[kind]||{ref:v.evaluations?.[kind]||(kind==='independent-review'?v.evaluationRef:null),storedVerdict:v.verdicts?.[kind]||(kind==='independent-review'?v.evaluationVerdict:null),usableForClearance:null};
 for(const [part,kind] of [['check',checkKind],['review','independent-review']]){
  if(!kind)continue;const e=evalState(kind);
  rows[part]={text:e.availability==='unavailable'?'取得不能':!e.ref||e.storedVerdict==='NOT_RUN'?'未実施':e.storedVerdict||'判定不明',note:part==='check'?'Author：この版の所定点検と結果を確認してください。':'Reviewer：この版の独立評価・技術判断・5 Rules・条件定義と前段所見の処置を確認してください。',tone:e.storedVerdict==='FAIL'?'failure':'waiting'};
 }
 rows.decision={text:p.headApproved?(v.current?'提案 r'+adopted.revision+'を承認':'承認記録あり／現在利用不可'):subject?'提案 r'+subject.revision+'は未承認':'未確定',note:p.headApproved?'当時の本人承認を保持しています。新規の判断資格とは区別します。':'現在は承認要件が未成立です。提出・所定点検・独立レビューを確認後、本人が判断します。',tone:p.headApproved&&v.current?'done':'waiting'};
 if(v.decisionRef&&!p.headApproved){p.oldApprovalNote=' 旧承認 r'+adopted?.revision+'は'+(v.current?'現在利用可':'現在利用不可')+'。今回の案への承認ではありません。';rows.decision.note+=p.oldApprovalNote;}
 const issues=v.issues||[];
 p.reasons=issues.map(i=>{
  const path=i.path||'';
  const who=/^\/(basis|subjectRef|documents)/.test(path)?'Author':path==='/conditions'?'Creator・Author':path.startsWith('/conditions/')?'指定された確認者':'Reviewer';
  return who+'：'+(path.startsWith('/conditionDefinitionReview')?'条件定義のレビュー・理由・対象集合を確認してください。':path.startsWith('/priorDisposition')?'前段所見の処置を確認してください。':i.message||'対象の不足を確認してください。');
 });
 const retained=retainedStage(v,stage);
 if(p.headApproved&&(v.current===true||retained)){
  p.complete=true;
  p.retainedCompletion=retained;
  if(retained){
   p.reasons=[];
   rows.body={...rows.body,tone:'done',note:'承認時の提出を表示しています。Feedbackによる評価更新後も当時の完了を保持しています。'};
   rows.decision.text='提案 r'+adopted.revision+'を承認（完了時）';
   rows.decision.note='当時の完了決定を保持しています。Feedbackにより評価基礎が更新されています。現在MatrixのGap分析・次Outcome判断へ進んでください。最新基礎への再利用資格とは別です。';
  }
  if(stage==='completion'||retained)for(const [part,kind] of [['check',checkKind],['review','independent-review']]){
   if(!part||!kind||!rows[part])continue;
   const e=evalState(kind);
   // Retain the PASS used by this completion; do not grant reuse eligibility.
   if(e.availability==='available'&&e.storedVerdict==='PASS'&&
      (v.evaluationRefs||[]).some(ref=>sameRef(ref,e.ref))){rows[part].tone='done';if(retained)rows[part].note='承認時に用いた評価です。新しい判断への利用可否とは別です。';}
  }
  return at('decision',stage==='plan'?'FIXED':stage==='completion'?'COMPLETE':rows.decision.text,rows.decision.note,'done');
 }
 if(!subject||v.withdrawn){if(stage==='plan')for(const k of ['check','review','decision'])rows[k]={...rows[k],text:'未到達',tone:'neutral'};return at('body',stage==='plan'&&v.withdrawn?'案は撤回済み':rows.body.text,rows.body.note,stage==='plan'?'current':'waiting');}
 if(v.proposalCurrent!==true)return at('body','現在の基礎と不一致・改訂確認','Author・Creator：対象版、上位basis、資料と条件を確認し、必要な改訂を一式で提出してください。','warning');
 if(checkKind){const e=evalState(checkKind);if(!e.ref||e.storedVerdict!=='PASS'||e.usableForClearance===false)return at('check',!e.ref||e.storedVerdict==='NOT_RUN'?'未実施':e.storedVerdict==='PASS'?'保存PASS・現在利用不可':e.storedVerdict||'判定不明',rows.check.note,e.storedVerdict==='FAIL'?'failure':'warning');}
 if(checkKind){const e=evalState(checkKind);if(e.availability!=='unavailable'&&e.usableForClearance===true)rows.check.tone='done';}
 const review=evalState('independent-review');
 if(!review.ref||review.storedVerdict==='NOT_RUN')return at('review',stage==='plan'?'独立評価待ち':'独立レビュー未実施',rows.review.note);
 if(review.storedVerdict!=='PASS')return at('review',review.storedVerdict||'判定不明',rows.review.note,review.storedVerdict==='FAIL'?'failure':'warning');
 const checks=v.operatorChecks||[],paths=new Set(checks.map(c=>'/conditions/'+c.conditionId));
 const onlyOperator=checks.length>0&&issues.length>0&&issues.every(i=>paths.has(i.path));
 if(onlyOperator){p.canDecide=true;return at('decision','本人の試用・確認待ち','本人：提示された条件を実際に使用して確認してください。その他の承認要件はnativeで再検査します。');}
 if(v.clearance!==true)return at('review','レビュー検証未完了（保存PASS・承認要件未成立）','Reviewer・指定された確認者：記録上のPASSだけでは承認できません。条件・資料・資格・前段所見の不足を確認してください。','warning');
 p.canDecide=true;rows.review={...rows.review,text:stage==='plan'?'PASS':'統合レビューPASS',tone:'done'};
 return at('decision',stage==='plan'?'判断待ち':'本人判断待ち',stage==='implementation'?'本人：実物と提出結果を確認し、結果受理・実装承認を判断してください。最終Completionは別の判断です。':'本人：固定資料と独立レビューを確認して'+(stage==='plan'?'FIX':stage==='completion'?'COMPLETE':'設計承認')+'を判断してください。');
}

export function retainedStage(v,stage){
 const r=v?.retainedCompletion,s=r?.stageDecisions?.[stage];
 return v?.availability==='available'&&!v.withdrawn&&r?.availability==='available'&&r.savedComplete===true&&r.sameCycle===true&&
  r.classification==='assessment-only'&&sameRef(r.completionDecisionRef,r.stageDecisions?.completion?.decisionRef)&&
  sameRef(s?.decisionRef,v.decisionRef)&&sameRef(s?.subjectRef,v.proposalRef)&&sameRef(s?.subjectRef,v.adoptedSubjectRef);
}

export function retainedOutcome(p){
 const plan=p?.stages?.plan;
 return retainedStage(plan,'plan')&&sameRef(plan?.outcomeRef,p?.outcome?.decisionRef);
}

export function sameRef(a,b){
 return !!a && !!b && ['id','kind','revision','digest'].every(k=>a[k]!=null && a[k]===b[k]);
}
function hasRecord(ref,record){
 return !!ref && !!record && typeof ref.id==='string' && Number.isInteger(ref.revision) && typeof ref.digest==='string' &&
  ref.id===record.id && ref.revision===record.revision && record.kind==='plan-'+ref.kind;
}
export function derivePlanPhase(d){
 const rows=Object.fromEntries(stages.map(k=>[k,{text:'未到達',tone:'neutral'}]));
 const state={rows,stage:null,text:'状態不明',subjectRef:null,eligible:false,draft:false,fixed:false,alreadyFixed:false};
 function at(stage,text,tone='current'){
  Object.assign(state,{stage,text});rows[stage]={text,tone};return state;
 }
 if(!d || !Array.isArray(d.issues) || typeof d.clearance!=='boolean' || typeof d.fixedCurrent!=='boolean' ||
    (!d.fixedRef && (d.fixedCurrent||d.fixed)))return state;
 if(d.fixedRef){
  const snapshot=d.fixed?.content,target=snapshot?.request?.proposalRef;
  if(!hasRecord(d.fixedRef,d.fixed)||!hasRecord(target,snapshot?.proposal)||!snapshot?.evaluation)return state;
  state.fixed=true;
 }
 if(!['PROPOSED','WITHDRAWN','NO_PLAN'].includes(d.status))return state;
 if(d.status==='PROPOSED' && (!hasRecord(d.proposalRef,d.proposal)||d.proposalRef.kind!=='proposal'))return state;
 if(d.status==='NO_PLAN' && d.proposalRef)return state;
 const active=d.status==='PROPOSED';
 const same=active && sameRef(d.proposalRef,d.fixed?.content.request.proposalRef);
 state.alreadyFixed=same && d.fixedCurrent===true;
 state.draft=active && !state.alreadyFixed;
 state.subjectRef=active?d.proposalRef:d.fixed?.content.request.proposalRef;
 if(!state.draft){
  if(!state.fixed)return at('plan',d.status==='WITHDRAWN'?'案は撤回済み':'案待ち');
  for(const k of stages)rows[k]={text:'成立（FIX時）',tone:'done'};
  return at('decision',d.fixedCurrent?'FIX済':'正式基礎の再確認',d.fixedCurrent?'done':'warning');
 }
 rows.plan={text:'提案済み',tone:'done'};
 const issue=d.issues[0];
 if(issue && !['A_CHECK_REQUIRED','FEEDBACK_RESPONSE_REQUIRED','INDEPENDENT_PLAN_REQUIRED','PLAN_REVIEW_REQUIRED','REVIEWER_AUTH_STALE','INDEPENDENCE_UNKNOWN','ATTRIBUTION_UNCONFIRMED','CONTRIBUTOR_REVIEW_DENIED'].includes(issue)){
  if(['PLAN_BASIS_STALE','OUTCOME_NOT_CURRENT','ATTRIBUTION_MIGRATION_REQUIRED','EVIDENCE_STALE','EVIDENCE_UNAVAILABLE'].includes(issue))return at('plan',issue,'warning');
  state.text='状態を確認してください：'+issue;return state;
 }
 const check=d.headCheck;
 if(check===undefined || (check && (!sameRef(check.record?.subject,d.proposalRef)||!hasRecord(check.ref,check.record))))return state;
 if(!check)return at('check','未実施');
 const verdict=check.record.content.verdict;
 if(verdict!=='PASS')return at('check',verdict||'判定不明','warning');
 rows.check={text:'PASS',tone:'done'};
 if(issue==='FEEDBACK_RESPONSE_REQUIRED')return at('review','資料準備待ち・応答が必要');
 const req=d.request;
 if(!req || !sameRef(req.proposalRef,d.proposalRef)||!sameRef(req.aCheck?.ref,check.ref))return at('review','評価資料を確認できません','warning');
 const ev=d.headEvaluation;
 if(!ev)return at('review',d.clearance?'評価を確認できません':'独立評価待ち',d.clearance?'warning':'current');
 if(!hasRecord(ev.ref,ev.record)||!sameRef(ev.record.subject,d.proposalRef)||ev.record.content.requestDigest!==req.requestDigest)return state;
 const results=ev.record.content.ruleResults;
 if(!Array.isArray(results)||results.length!==5||new Set(results.map(r=>r.ruleId)).size!==5||
    req.ruleSet?.rules?.length!==5||!req.ruleSet.rules.every(r=>results.some(v=>v.ruleId===r.id)))return at('review','未評価のRuleあり','warning');
 const failed=results.some(r=>r.verdict==='FAIL');
 if(!results.every(r=>r.verdict==='PASS'))return at('review',failed?'FAIL':'要確認','warning');
 if(!d.clearance || issue || !sameRef(ev.ref,d.evaluationRef))return at('review','5 Rules PASS・確定条件未成立','warning');
 rows.review={text:'PASS',tone:'done'};state.eligible=true;
 return at('decision',same?'再FIX待ち':'判断待ち');
}
