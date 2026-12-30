import {sameRef,deriveCommonPhase} from './execution-phase.js';
import {evidencePanel,observationRefs} from './scan-evidence.js';
import {clearLocalization,displayText,localize,localizedIssue,workflowLabel,workflowText} from './display-text.mjs';
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const line=(node,key,value)=>localize(node,language=>displayText(language,key)+': '+value(language));
const original=(tag,value)=>{const node=el(tag,value);node.dataset.displayOriginal='';return node;};
function savedLine(node,key,value,fallback){
 if(value==null)return line(node,key,language=>displayText(language,fallback));
 clearLocalization(node);
 node.replaceChildren(localize(el('span'),language=>displayText(language,key)+': '),original('span',value));
}
const text=v=>typeof v==='string'?v:JSON.stringify(v,null,2);
let selectedDetail=null;
export function diagnosticDetails(parent,data){
 for(const [field,label] of [['problem','現在の主因'],['approvedProblem','過去承認の現在性'],['fixedIssue','既存FIXの現在性']]){
  const details=data?.[field+'Details'],context=data?.[field+'Context'];
  if(!Array.isArray(details?.issues)||!details.issues.length)continue;
  const box=el('section');box.append(el('h4',label));
  if(context)box.append(el('p',(context.code||'')+' ／ path基準：'+(context.pathBase||'未指定')));
  details.issues.forEach((row,i)=>{
   box.append(el('p',(i===(details.primaryIssueIndex||0)?'主因：':'')+row.path+' · '+row.condition+' · '+row.expected));
   if(Number.isInteger(row.actualCount))box.append(el('p','件数：'+row.actualCount));
   box.append(el('p','次担当：'+(row.nextActor||'未指定')+' ／ 回復：'+(row.recovery?.operation||'')+' ／ '+(row.recovery?.guide||'')));
  });
  if(details.truncated)box.append(el('p','診断の一部を表示しています。対象工程を再取得してください。'));
  parent.append(box);
 }
 if(data?.retainedDecision)diagnosticDetails(parent,data.retainedDecision);
}
export function implementationDetails(parent,data){
 const a=data?.approvalDetails,q=a?.summary,items=a?.operatorCheck?.items;
 if(!a||!q||!Array.isArray(items)||!Array.isArray(q.executedTests)||!q.technical||!Array.isArray(q.rules)||
    !sameRef(a.claimRef,data.claimRef)||!sameRef(a.evaluationRef,data.evaluationRef)||a.basis?.roundId!==data.roundId||typeof data.previewDigest!=='string')return false;
 if(items.some(x=>!Array.isArray(x.testIds)||['steps','expected'].some(k=>typeof x[k]!=='string')))return false;
 const box=el('details',undefined,'implementation-details');box.append(localize(el('summary',undefined),'actualReviewChecks'));
 box.append(el('p','提出 r'+a.claimRef.revision+' ／ '+q.submittedAt),el('p','独立評価 r'+a.evaluationRef.revision+' ／ '+q.reviewedAt),el('p',q.actual),el('p','限界：'+q.limits));
 if(a.pendingOperatorTests?.length){box.append(el('h4','承認前の試用'));const list=el('ol');
  for(const x of items){const row=el('li');row.append(el('p',x.steps),el('p','期待結果：'+x.expected));list.append(row);}box.append(list);
  box.append(el('p','未確認・不一致の場合は見送り、担当Agentへ結果を伝えてください。'));
 }
 for(const t of q.executedTests)box.append(el('p',t.testId+' · '+t.result+'：'+t.reason+(t.performedAt?' ／ '+t.performedAt:'')));
 box.append(el('h4','独立レビュー'),el('p',q.reviewedScope),el('p','技術評価：'+q.technical.verdict+' ／ '+q.technical.reason));
 q.rules.forEach(r=>box.append(el('p',r.ruleId+'：'+r.verdict+' ／ '+r.reason)));
 box.append(el('p','独立性：'+q.independence.conclusion+' ／ '+q.independence.reason));
 for(const r of q.priorDispositions||[])box.append(el('p','前段所見：'+r.status+' ／ '+r.reason));
 box.append(el('p','原文と証拠は「根拠・詳細」で確認できます。これはこの版の実装承認です。最終Completionは別に判断します。'));
 parent.append(box);return true;
}
export function reviewedEvaluationView(parent,evaluation){
 const box=el('section');box.append(localize(el('h4'),'detailEvidenceScope'));
 box.append(evaluation?original('p',JSON.stringify(evaluation,null,2)):localize(el('p'),'detailNoLinkedEvaluation'));
 parent.append(box);
}
export function assuranceView(parent,groups){
 if(!groups)return;
 const entries=Array.isArray(groups)?[['Plan',groups]]:Object.entries(groups);
 for(const [basis,rows] of entries){
  if(!rows.length)continue;
  const box=el('section');box.append(el('h4','保証の予定・未検証範囲（'+basis+'）'));
  box.append(el('p','工程の判定は後続の実装・運用保証の実証ではありません。'));
  for(const row of rows){
   box.append(el('p',row.assuranceId+'：'+row.scope));
   for(const stage of row.stages)box.append(el('p',stage.stage+' / '+stage.declarationMode+' / '+stage.consumer+' / '+stage.verification));
   box.append(el('p','限界：'+row.limitations));
  }
  parent.append(box);
 }
}
export function reviewVerdict(ev){
 const results=[ev?.technical,...(Array.isArray(ev?.ruleResults)?ev.ruleResults:[])];
 if(!ev?.technical||ev.ruleResults?.length!==5||new Set(ev.ruleResults.map(r=>r.ruleId)).size!==5||
  !['SC-OUTCOME','SC-BOUNDARY','SC-DIRECTNESS','SC-AUTHORITY','SC-PROXY'].every(id=>ev.ruleResults.some(r=>r.ruleId===id)))return '判定不明';
 if(results.some(r=>r.verdict==='FAIL'))return 'FAIL';
 if(results.some(r=>r.verdict==='REVIEW_REQUIRED'))return 'REVIEW_REQUIRED';
 return results.every(r=>r.verdict==='PASS')?'PASS':'判定不明';
}
export function designProjection(d,current){
 const f=d?.progress;
 if(!f)return {submission:'取得不可',review:'取得不可',approval:'取得不可',current:false};
 const ev=f.evaluation,approved=f.approval?.content?.proposalRef;
 const headApproved=sameRef(approved,d.proposalRef);
 const integrated=current===true&&(d.clearance===true||(headApproved&&d.approvedCurrent===true));
 let review='未評価';
 if(f.evaluationError)review='取得不可';
 else if(ev){
  const verdict=reviewVerdict(ev);
  if(verdict!=='PASS')review='済・'+verdict;
  else if(integrated)review='統合レビューPASS';
  else if(current!==true)review='現在性未確認（記録上の技術・5 RulesはPASS）';
  else review='レビュー検証未完了（技術・5 RulesはPASS）';
 }
 let reviewNote=null;
 const dependency=d.blockingDependency;
 if(current===true&&ev&&dependency){
  const instructions={
   'reviewer: verify outstanding dependencies':'Reviewer：未検証の根拠を独立に照合してください。',
   'author/operator/strategy: resolve reported dependency':'Reviewerは未検証と報告済みです。Author・本人・戦略担当で根拠の扱いを判断してください。',
   'author/strategy: resolve evidence method':'Author・戦略担当：この方式の限界を固定Planの要求と照合してください。',
   'author: repair or refresh evidence':'Author：対象の根拠と版を確認してください。',
  };
  const instruction=instructions[d.nextAction];
  if(instruction)reviewNote=instruction+' 対象 '+(dependency.observationId||dependency.dependencyRef)+'（'+dependency.detail+'）';
 }
 return {
  submission:f.submissionError?'取得不可':f.withdrawn?'撤回済み':f.submission?'済・提案 r'+f.submission.ref.revision:'未提出',
  review,reviewNote,
  approval:f.approvalError?'取得不可':approved&&sameRef(approved,d.proposalRef)?'済・提案 r'+approved.revision+'を承認':d.proposalRef?'提案 r'+d.proposalRef.revision+'は未承認':'承認対象なし',
  oldApproval:approved&&!headApproved?'提案 r'+approved.revision+'の承認記録あり／'+(current!==true?'現在利用可否：未確認':d.approvedCurrent===true?'現在利用可':'現在利用不可'):null,
  current:current===true,reviewCurrent:integrated,
  approvedCurrent:current===true&&headApproved&&d.approvedCurrent===true,
 };
}
export function commonStageProjection(value,stage){
 const p=deriveCommonPhase(value,stage);
 if(value?.availability==='available'&&value.proposalRef&&!value.withdrawn&&!p.complete&&value.proposalCurrent!==true){
  const basis=(value.issues||[]).some(i=>/^\/basis(?:\/|$)/.test(i.path||''));
  const documents=(value.issues||[]).some(i=>/^\/documents(?:\/|$)/.test(i.path||''));
  p.text=p.rows.body.text=basis?'現在の基礎と不一致・改訂確認':documents?'参照資料の状態を確認':'提出の現在性を確認';
  p.rows.body.note=basis?'Author・Creator：採用基礎と提出版の対応を確認してください。':documents?'提出は保存されています。参照資料の変更・取得状態を確認してください。基礎の不一致とは別の確認です。':'提出は保存されています。対象版・資料・条件の確認結果を参照してください。';
 }
 const subject=value?.proposalRef,ref=value?.evaluationRef,verdict=value?.evaluationVerdict;
 let submission=p.rows.body.text,review=p.rows.review.text,approval=p.rows.decision.text;
 if(value?.availability==='available'){
  if(stage==='design'){
   submission=value.withdrawn?'撤回済み':subject?'済・提案 r'+subject.revision:'未提出';
   if(!ref)review='未評価';else if(verdict!=='PASS')review='済・'+(verdict||'判定不明');else if(p.canDecide||p.complete)review='統合レビューPASS';
   approval=p.headApproved?'済・提案 r'+subject.revision+'を承認':subject?'提案 r'+subject.revision+'は未承認':'承認対象なし';
  }else{
   submission=value.withdrawn?'撤回済み':subject?'提出 r'+subject.revision:'未提出';
   review=!ref?'未レビュー':verdict==='PASS'&&(p.canDecide||p.complete)?'独立レビュー PASS':p.rows.review.text;
   approval=p.headApproved?(value.current?'結果受理・実装承認済み':'結果受理・実装承認済み／現在利用不可'):'未受理・未承認';
  }
 }
 const approvedReview=reviewAtApproval(value,p);
 if(approvedReview)review='統合レビューPASS（承認時）';
 else if(p.retainedCompletion&&verdict==='PASS')review='保存PASS（完了時の採用評価とは別）';
 return {...p,submission,submissionNote:p.rows.body.note,review,reviewNote:p.rows.review.note,approval,approvalNote:p.rows.decision.note,approvedReview};
}
// Historical display requires the exact review used by this current approval.
// It does not make that review eligible for a new decision.
function reviewAtApproval(value,phase){
 const e=value?.evaluationStates?.['independent-review'];
 return phase.complete&&e?.availability==='available'&&e.storedVerdict==='PASS'&&
  sameRef(e.ref,value.evaluationRef)&&(value.evaluationRefs||[]).some(ref=>sameRef(ref,e.ref));
}
function progressCurrentNote(value,phase,part){
 if(phase.retainedCompletion&&(part!=='review'||phase.approvedReview))return phase.rows[part].note;
 if(part==='body'&&phase.complete)return '承認時の提出を表示しています。';
 if(part==='review'&&phase.approvedReview)return '承認時に用いたレビューを表示しています。新たな判断への利用可否とは別です。';
 const current=part==='body'?value?.proposalCurrent:part==='review'?value?.clearance:value?.current;
 return current?'この読取時点の現在性を確認':'現在利用可否：未成立／未確認';
}
function progressWarning(value,phase,part){
 if(part==='decision'&&phase.historyNote)return phase.historyNote;
 if(part==='body'){
  if(phase.retainedCompletion)return null;
  if(phase.complete&&value?.proposalCurrent!==true)return '現在の提出資料には確認事項があります。承認時の記録とは区別して「根拠・詳細」を確認してください。';
  if(value?.proposalRef&&!value.withdrawn&&value.proposalCurrent!==true)return phase.rows.body.text+'。'+phase.rows.body.note;
 }
 if(part==='review'&&phase.approvedReview&&value?.clearance!==true)return '現在の資料・条件による再利用要件は未成立です。承認時のPASSを新たな承認には流用しません。';
 return null;
}
// Display only: admission and the active part remain owned by the existing projection.
export function progressStatusTone(value,phase,part){
 if(!value||value.availability==='unavailable')return 'neutral';
 const row=phase.rows[part];
 if(row.tone==='failure')return 'failure';
 if(part==='review'){
  const e=value.evaluationStates?.['independent-review'];
  if(phase.approvedReview)return 'done';
  if(phase.retainedCompletion)return e?.storedVerdict==='PASS'?'warning':'neutral';
  if(e?.availability==='unavailable'||e?.usableForClearance===false)return 'warning';
  if((e?.storedVerdict||value.evaluationVerdict)==='PASS'&&(phase.complete||phase.canDecide))return 'done';
 }
 if(part==='body'&&(phase.complete||value.proposalCurrent===true)&&!value.withdrawn&&value.proposalRef)return 'done';
 if(part==='decision'&&phase.historyNote&&row.tone==='warning')return 'warning';
 if(part==='decision'&&phase.complete)return 'done';
 if(row.tone==='warning')return 'warning';
 if(value.parentCurrent===true&&!phase.complete&&phase.currentPart===part)return 'current';
 return 'neutral';
}
export function progressBoard(parent,api,v,{approve,onInvalid=()=>{},onSelect=()=>{},onRead=()=>{},commonDetail,commonHistory,commonDecision,readRecord}={}){
 const section=el('section',undefined,'progress-board'),table=el('table'),header=el('tr');
 for(const name of ['工程','提出（Author）','独立レビュー（Reviewer）','Operator承認'])header.append(workflowLabel(el('th'),name));
 table.append(header);section.append(localize(el('h3',undefined),'stageProgress'),table);
 const common=!!v.workData,stages=v.workData?.presentation?.stages||{},dp=common?commonStageProjection(stages.design,'design'):null,imp=common?commonStageProjection(stages.implementation,'implementation'):null;

 if(v.currentProgress){
  const labels={'not-started':'未開始','in-progress':'進行中','completed':'完了','needs-attention':'確認・修正が必要','unknown':'未確認'};
  const summary=el('p');
  Object.entries(v.currentProgress.stages).forEach(([stage,row],index)=>{if(index)summary.append(document.createTextNode(' ／ '));summary.append(el('span',stage+'：'+labels[row.state],'progress-status '+(row.state==='completed'?'done':row.state==='in-progress'?'current':'neutral')));});
  section.append(summary);
  if(v.progressHistory?.rounds?.length){
   const history=el('details');history.append(el('summary','過去の記録・工程の基礎'));
   for(const row of v.progressHistory.rounds)history.append(el('p',row.roundId+' ／ Plan '+(row.fixedPlanRef?.id||'未確認')+' ／ '+row.availability));
   history.append(el('p','過去の記録は下の履歴から参照できます。現在の工程や承認対象は切り替わりません。'));
   section.append(history);
  }
 }
 const d=v.designData,f=d?.progress,p=common?dp:designProjection(d,v.progressCurrent),row=el('tr');row.append(el('th','Design'));
 const pane=el('section',undefined,'progress-detail');pane.tabIndex=0;pane.hidden=true;
 const identity=JSON.stringify(['sessionId','routingEpoch','documentId','workspaceId','projectId'].map(k=>v.expected?.[k]));
 if(selectedDetail?.identity!==identity)selectedDetail=null;
 let generation=0;
 const alive=g=>g===generation&&section.isConnected;
 function button(label,fn){const b=el('button',label);b.type='button';b.onclick=fn;return b;}
 function field(root,label,value){const block=el('section');block.append(el('h4',label),el('pre',value==null?'未確認':text(value)));root.append(block);}
 function structure(root,record){
  const c=record.content||{};
  field(root,'記録',{kind:record.kind,id:record.id,revision:record.revision,writer:record.writer,at:record.at,identity:record.identity});
  const effective=c.effective;
  if(effective){
   for(const [name,value] of Object.entries(effective.sections||{}))field(root,name,value);
   for(const key of ['base','orderedDelta','effectiveDigest','impact','fixedPlanRef'])if(key in c)field(root,key,c[key]);
   field(root,'Planとの対応',effective.mappings);
  }else if(c.response){
   field(root,'技術判断',c.response.technical);
   for(const result of c.response.ruleResults||[])field(root,result.ruleId,result);
   field(root,'評価範囲・限界',{review:c.response.review,priorDispositions:c.response.priorDispositions,reuse:c.response.reuse});
  }else if(c.payload){for(const k of ['plan','acceptanceCriteria','testPlan'])field(root,k,c.payload[k]);}
  else for(const [key,value] of Object.entries(c))field(root,key,value);
  const raw=el('details');raw.append(el('summary','正規原文の全記録'),el('pre',text(record)));root.append(raw);
  evidencePanel(root,api,v.expected,observationRefs(record));
  if(record.kind==='design-proposal')root.append(el('p','Design内だけにある観測は独立観測読取が未提供の場合があります。その場合は上のDesign原典を参照してください。'));
 }
 async function detail(stage,reference,roundId=null,selection=null){
  if(common){
   pane.hidden=false;onSelect();const g=++generation;
   selectedDetail={identity,stage,reference,roundId,selection};
   const content=el('div'),value=stages[stage]||{};
   pane.replaceChildren(localize(el('h4'),language=>displayText(language,'reviewOriginal')+' / '+stage),content);
   const part=sameRef(reference,value.evaluationRef)?'review':reference?.kind==='decision'?'decision':'body';
   await commonDetail(content,selection||{stage,part,mode:reference?.kind==='decision'?'fixed':'proposal',section:'plan'},()=>alive(g));
   if(alive(g))onRead(stage);
   return;
  }
  pane.hidden=false;onSelect();
  const position=selectedDetail?.identity===identity&&sameRef(selectedDetail.reference,reference)?selectedDetail.scroll:0;
  selectedDetail={identity,stage,reference,roundId,scroll:position};
  const g=++generation;pane.replaceChildren(el('h4',stage+' 原典'),el('p','取得中'));let offset=0,digest=null,parts='',busy=false;
  async function page(){
   if(busy)return;busy=true;
   for(const b of pane.querySelectorAll('button'))b.disabled=true;
   try{
    const r=await api.progressDetail({expected:v.expected,authorization:v.authorization,stage,...(['implementation','completion'].includes(stage)?{roundId:roundId||v.implementationData?.roundId}:{}),reference,readPage:{offset,...(digest?{contentDigest:digest}:{})}});
    if(!alive(g))return;
    if(!r.ok)throw Error(r.error?.code||'READ_FAILED');
    const p=(stage==='plan'?r.executionData:r[stage+'Data'])?.page;
    if(!p||p.offset!==offset||(digest&&digest!==p.contentDigest))throw Error('STALE');
    digest=p.contentDigest;parts+=p.text;
    if(p.complete){pane.replaceChildren(el('h4','原典・'+stage));structure(pane,JSON.parse(parts));pane.scrollTop=position;}
    else{offset=p.nextOffset;pane.replaceChildren(el('p','未完・'+offset+' / '+p.totalBytes+' bytes'),el('pre',parts),button('続きを取得',page));}
   }catch(e){if(alive(g)){pane.replaceChildren(el('p','取得不可：'+e.message),button('再取得',()=>detail(stage,reference,roundId)));onInvalid(e.message);}}
   finally{busy=false;}
  }
  await page();
 }
 async function history(stage,cursor=null,append=false,roundId=null){
  if(common){
   pane.hidden=false;onSelect();const g=++generation;selectedDetail=null;
   const content=el('div');
   pane.replaceChildren(localize(el('h4'),language=>stage+' / '+displayText(language,'historyOrder')),content);
   commonHistory(content,stage,selection=>{if(alive(g))void detail(stage,selection.historyRef,null,selection);});
   onRead(stage);
   return;
  }
  pane.hidden=false;onSelect();
  selectedDetail=null;
  const g=++generation;
  if(!append)pane.replaceChildren(el('h4',stage+' 履歴（kind順・時系列順ではありません）'));
  const busy=el('p','取得中');pane.append(busy);
  try{
   const r=await api.progressHistory({expected:v.expected,authorization:v.authorization,stage,cursor,...(['implementation','completion'].includes(stage)?{roundId:roundId||v.implementationData?.roundId}:{})});
   if(!alive(g))return;
   if(!r.ok)throw Error(r.error?.code||'READ_FAILED');
   busy.remove();const data=stage==='plan'?r.executionData:r[stage+'Data'];
   for(const ref of data.refs||[])pane.append(button(ref.kind+' r'+ref.revision+' · '+ref.id,()=>detail(stage,ref,roundId)));
   if(data.nextCursor!=null){const next=button('次の20件',()=>{next.remove();history(stage,data.nextCursor,true,roundId);});pane.append(next);}
   else pane.append(el('p','履歴の末尾'));
  }catch(e){if(alive(g)){busy.textContent='取得不可：'+e.message;pane.append(button('再取得',()=>history(stage,null,false,roundId)));onInvalid();}}
 }
 if(v.progressHistory?.rounds?.length){
  const historyBox=el('details');historyBox.append(el('summary','過去の実装・Completionを参照'));
  for(const record of v.progressHistory.rounds){
   const line=el('p','過去の記録 '+record.roundId+' ／ Plan '+(record.fixedPlanRef?.id||'未確認'));
   line.append(button('実装履歴',()=>history('implementation',null,false,record.roundId)),
               button('Completion履歴',()=>history('completion',null,false,record.roundId)));
   historyBox.append(line);
  }
  section.append(historyBox);
 }
 let partIndex=0;
 for(const [label,ref,current,note] of (common?[[p.submission,stages.design?.proposalRef,stages.design?.proposalCurrent,null],[p.review,stages.design?.evaluationRef,stages.design?.clearance,p.reasons.length?p.reasons.join(' ／ '):null],[p.approval,stages.design?.decisionRef,stages.design?.current,p.oldApprovalNote]]:[[p.submission,f?.submission?.ref,p.current&&!f?.withdrawn],[p.review,f?.evaluation?.ref,p.reviewCurrent,p.reviewNote],[p.approval,f?.approval?.ref,p.approvedCurrent]])){
  const part=['body','review','decision'][partIndex++];
  const cell=el('td');cell.append(
   workflowLabel(el('strong',undefined,common?'progress-status '+progressStatusTone(stages.design,p,part):undefined),label),
   workflowLabel(el('p',undefined,'progress-current'),common?progressCurrentNote(stages.design,p,part):current?'この読取時点の現在性を確認':'現在利用可否：未成立／未確認'));
  const warning=common?progressWarning(stages.design,p,part):null;
  if(warning)cell.append(workflowLabel(el('p',undefined,'progress-current'),warning));
  if(note&&!(common&&p.approvedReview&&part==='review')){
   if(common&&part==='review'&&stages.design?.issues?.length){
    for(const issue of stages.design.issues)cell.append(localize(el('p'),language=>localizedIssue(language,issue).title));
   }else cell.append(workflowLabel(el('p'),note.trim()));
  }
  if(ref)cell.append(localize(button('根拠・詳細',()=>detail('design',ref)),'details'));row.append(cell);
 }
 table.append(row);const impl=el('tr');impl.append(el('th','Implementation'));
 const iv=v.implementationData,ip=iv?.progress||{},live=v.progressCurrent===true;
 partIndex=0;
 for(const [label,ref] of (common?[[imp.submission,stages.implementation?.proposalRef],[imp.review,stages.implementation?.evaluationRef],[imp.approval,stages.implementation?.decisionRef]]:[[ip.submission?'提出 r'+ip.submission.ref.revision:'未提出',ip.submission?.ref],
  [ip.evaluation?'独立レビュー '+reviewVerdict(ip.evaluation):'未レビュー',ip.evaluation?.ref],
  [iv?.approvalRef?(iv.approvedCurrent&&live?'結果受理・実装承認済み':'結果受理・実装承認済み／現在利用不可'):'未受理・未承認',iv?.approvalRef]])){
  const part=['body','review','decision'][partIndex++];
  const cell=el('td');cell.append(workflowLabel(el('strong',undefined,common?'progress-status '+progressStatusTone(stages.implementation,imp,part):undefined),label));
  const warning=common?progressWarning(stages.implementation,imp,part):null;
  if(warning)cell.append(workflowLabel(el('p',undefined,'progress-current'),warning));
  if(ref)cell.append(localize(button('根拠・詳細',()=>detail('implementation',ref)),'details'));impl.append(cell);
 }
 table.append(impl);

 for(const [label,data] of [['Plan',v.executionData],['Design',v.designData],['Implementation',iv],['Completion',v.completionData]]){
  if(data?.currentDependencyState)section.append(el('p',label+' 保存済み判断とは別の現在の証拠：'+({same:'内容一致',changed:'内容変更あり・次の提出で処置',unavailable:'必要資料を確認できません',unverified:'設定または照合が必要です'}[data.currentDependencyState.state]||'未確認')));
 }
 const implementationReady=common?imp.canDecide&&!imp.headApproved:iv?.ready;
 if(common||iv){
  if(common&&!implementationReady){
   const actual=line(el('p'),'actual',language=>workflowText(language,stages.implementation?.proposalRef?'取得中':'未提出'));
   section.append(actual,line(el('p'),'next',language=>workflowText(language,imp.rows[imp.currentPart].note)));
   if(stages.implementation?.proposalRef){section.append(localize(el('p',undefined),'actualLimitsMissing'));void readRecord(stages.implementation.proposalRef).then(r=>{if(section.isConnected)savedLine(actual,'actual',r.documents?.actual,'missingDocument');}).catch(e=>{if(section.isConnected)line(actual,'actual',language=>displayText(language,'unavailable')+' / '+e.message);});}
   if(stages.implementation?.evaluationRef){const scope=line(el('p'),'scopeOfIndependentReview',language=>displayText(language,'loading'));section.append(scope);void readRecord(stages.implementation.evaluationRef).then(r=>{if(section.isConnected)savedLine(scope,'scopeOfIndependentReview',r.record.detailText?.reviewScope,'notRecorded');}).catch(e=>{if(section.isConnected)line(scope,'scopeOfIndependentReview',language=>displayText(language,'unavailable')+' / '+e.message);});}
   for(const issue of stages.implementation?.issues||[])section.append(localize(el('p'),language=>localizedIssue(language,issue).title));
  }
  if(!common&&!iv.ready)section.append(el('p','実装結果：'+(ip.submission?.actual||'未提出')),el('p','次担当／操作：'+(iv.nextAction||'対象を再取得してください')));
  if(!common&&!iv.ready&&ip.submission?.limits){const limits=ip.submission.limits;if(typeof limits==='string')section.append(el('p','限界（作者の申告）：'+limits));else for(const [k,n] of Object.entries({unimplemented:'未実装',unverified:'未確認',defects:'既知の欠陥',deviations:'逸脱'}))section.append(el('p',n+'（作者の申告）：'+((limits[k]||[]).join('／')||'なし')));}
  if(!common&&!iv.ready&&ip.evaluation)section.append(el('p','独立確認範囲：'+ip.evaluation.reviewedScope));
  if(!common&&(iv.problem||v.implementationError))section.append(el('p','現在利用不可：'+(iv.problem||v.implementationError.code)));
  if(!common&&iv.problemMessage)section.append(el('p',iv.problemMessage));
  if(!common&&!iv.ready&&ip.evaluation?.lineageAssessment)section.append(el('p','保存された独立性判断（現在のclearanceとは別）：'+ip.evaluation.lineageAssessment.conclusion+' ／ '+ip.evaluation.lineageAssessment.reason));
  if(!common&&iv.rounds?.length){
   const select=el('select');select.setAttribute('aria-label','実装の対象ラウンド');
   const blank=el('option','対象ラウンドを選択');blank.value='';select.append(blank);
   iv.rounds.forEach((rid,index)=>{const option=el('option','対象 '+(index+1)+' · '+rid);option.value=rid;select.append(option);});select.value=iv.roundId||'';
   select.onchange=async()=>{if(!select.value)return;select.disabled=true;try{const result=await api.implementationRound({expected:v.expected,roundId:select.value});if(!result.ok)throw Error(result.error?.code);}catch(e){section.append(el('p','対象選択失敗：'+e.message));onInvalid();}};
   section.append(select);
  }
  const detailHost=el('div');
  let detailsAvailable=false;
  if(common&&implementationReady){
   const details=el('details',undefined,'implementation-details');details.append(localize(el('summary',undefined),'actualReviewChecks'));const target=el('div');details.append(target);detailHost.append(details);detailsAvailable=true;let loaded=false;
   details.ontoggle=async()=>{if(!details.open||loaded)return;loaded=true;await commonDetail(target,{stage:'implementation',part:'body',mode:'proposal',section:'plan'},()=>section.isConnected);await commonDetail(target,{stage:'implementation',part:'review',mode:'proposal',section:'plan'},()=>section.isConnected);};
  }else if(!common)detailsAvailable=iv.ready&&implementationDetails(detailHost,iv);
  if(detailsAvailable){
   if(!common||stages.implementation?.operatorChecks?.some(c=>c.evidenceMode==='operator-use'))section.append(localize(el('p',undefined,'implementation-guidance'),'operatorUseBeforeApproval'));
   section.append(localize(el('p',undefined),'implementationApprovalMeaning'));
   section.append(...detailHost.childNodes);
  }
  if(implementationReady&&!detailsAvailable)section.append(localize(el('p',undefined),'approvalDetailsUnavailable'));
  if(common&&implementationReady&&detailsAvailable){const b=commonDecision(section,'implementation','実物を確認して結果を受理・実装承認…',()=>section.isConnected);b.id='exec-approve-implementation';}
  if(!common&&iv.ready&&live&&detailsAvailable&&api.implementation){const b=button('実物を確認して結果を受理・実装承認…',async()=>{
   b.disabled=true;try{const result=await api.implementation({roundId:iv.roundId,claimRef:iv.claimRef,evaluationRef:iv.evaluationRef,previewDigest:iv.previewDigest});if(!result.ok)throw Error(result.error?.code);}catch(e){section.append(el('p','承認できません：'+e.message));onInvalid();}finally{b.disabled=false;}});b.id='exec-approve-implementation';section.append(b);}
  if(ip.approval){const oc=ip.approval.content.operatorConfirmation;
   section.append(el('p',('method' in oc?'保存された本人確認方法：'+oc.method+'（R5の本人確認契約に対応した記録ではありません）':
    '保存された本人確認：指定された必須項目の確認を本人が申告。確認内容は提出版を参照してください。')+'。受理と実装承認は同じ本人意思による別記録です。Completionではありません。'));}
  if(!detailsAvailable&&ip.submission?.operatorCheck)ip.submission.operatorCheck.items.forEach(x=>section.append(el('p',(ip.approval?'保存された確認内容：':'承認前の確認：')+(x.steps??x.action)+' ／ 期待結果：'+(x.expected??x.expectedResult))));
  if(!detailsAvailable&&ip.evaluation?.operatorCheckAssessment)section.append(el('p','本人確認内容の独立評価：'+ip.evaluation.operatorCheckAssessment.verdict+' ／ '+ip.evaluation.operatorCheckAssessment.reason));
  if(!detailsAvailable&&ip.submission?.operatorCheck?.displaySummary){const s=ip.submission.operatorCheck.displaySummary;section.append(el('p','作者の要約：'+s.implementation+' ／ 残余：'+s.remaining));}
  if(!detailsAvailable&&ip.evaluation?.operatorCheckAssessment?.displaySummary){const s=ip.evaluation.operatorCheckAssessment.displaySummary;section.append(el('p','Rの要約：範囲 '+s.scope+' ／ 限界 '+s.limits+' ／ 独立性 '+s.independence+' ／ 所見 '+s.findings+' ／ 帰属事項 '+s.issues));}
  section.append(localize(el('p',undefined),'readGroundsBeforeApproval'));
 }

 for(const data of [v.executionData,d,iv,v.completionData])diagnosticDetails(section,data);
 assuranceView(section,d?.assuranceConsumers||d?.summary?.assuranceConsumers);
 if(d?.summary?.assuranceConsumers)reviewedEvaluationView(section,d.summary.reviewedEvaluation);
 if(p.oldApproval)section.append(el('p',p.oldApproval));
 section.append(
  line(el('p'),'next',language=>workflowText(language,common?dp.rows[dp.currentPart].note:d?.nextAction||'資料を再取得してください')),
  common?workflowLabel(el('p'),dp.oldApprovalNote?.trim()||''):el('p',d?.problem||d?.approvedProblem||v.designError?.code||''));
 if(f||common){section.append(common?localize(el('p'),'reviewTotalMissing'):el('p','この提案の評価記録 '+f.evaluationCount+'件。保存日時は各原典に表示。'));
  const rounds=el('details');rounds.append(common?localize(el('summary'),'savedRoundBasis'):el('summary','round・basis参照（'+f.rounds.length+'件）'));
  if(common){rounds.append(line(el('p'),'round',language=>stages.design?.roundId||displayText(language,'notRecorded')),localize(el('p',undefined),'basisAndHistory'));section.append(rounds);}
  else{
  let count=0;const list=el('div');const more=button('次の20件',()=>showRounds());
  function showRounds(){for(const [id,ref] of f.rounds.slice(count,count+20))list.append(button(id+' · binding r'+ref.revision,()=>detail('design',ref)));count+=20;more.hidden=count>=f.rounds.length;}
  rounds.append(list,more);showRounds();section.append(rounds);
  }
 }
 if(common&&dp.canDecide&&!dp.headApproved){const b=commonDecision(section,'design','設計を確認して承認…',()=>section.isConnected);b.id='exec-approve-design';}
 if(d?.clearance&&v.progressCurrent&&approve){const b=button('設計を確認して承認…',approve);b.id='exec-approve-design';section.append(b);}
 const nav=el('nav');nav.append(workflowLabel(button('Design履歴',()=>history('design')),'Design履歴'),workflowLabel(button('Plan履歴',()=>history('plan')),'Plan履歴'),...((common||v.implementationData?.roundId)?[workflowLabel(button('Implementation履歴',()=>history('implementation')),'Implementation履歴')]:[]));section.append(nav,pane);
 section.append(localize(el('p',undefined),'productionAcUnverified'));
 pane.onscroll=()=>{if(selectedDetail?.identity===identity)selectedDetail.scroll=pane.scrollTop;};
 if(selectedDetail){
  const previous=selectedDetail;pane.hidden=false;onSelect();
  const source=localize(el('p'),language=>displayText(language,'detailSourceSelected')+': '+previous.stage+' '+previous.reference.kind+' r'+previous.reference.revision+' / '+displayText(language,'detailRefreshSource'));
  pane.append(source,localize(button(undefined,()=>detail(previous.stage,previous.reference,previous.roundId,previous.selection)),'detailReloadSource'));
 }
 parent.append(section);
}
