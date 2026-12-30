import {progressBoard,assuranceView,reviewedEvaluationView} from './progress-board.js';
import {refreshScheduler} from './refresh-scheduler.js';
import {evidencePanel,observationRefs} from './scan-evidence.js';
import {approvalBreakdown,approvalNotes,derivePlanPhase,deriveCommonPhase,retainedOutcome,sameRef,stageLabels} from './execution-phase.js';
import {deriveCompletionPhase,completionLane,completionLabels,completionProse,resolveCompletionRecord,completionBindingCurrent} from './completion-phase.js';
import {model,display,planObservationRows} from './model.js';
import {clearLocalization,displayText,historySummary,localize,localizedIssue,workflowLabel,workflowText} from './display-text.mjs';
const css=document.createElement('link');css.rel='stylesheet';css.href='project.css';document.head.append(css);
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const textFor=key=>language=>displayText(language,key);
const workflowValue=value=>language=>workflowText(language,value);
const original=(node)=>{node.setAttribute('data-display-original','');return node;};
const field=(parent,label,value,cls,originalLabel)=>{const section=el('section',undefined,cls);
 const content=typeof value==='function'?localize(el('pre'),value):
  value===undefined?localize(el('pre'),'unavailable'):value===''?localize(el('pre'),'emptySavedValue'):original(el('pre',display(value)));
 const title=el('h3');
 if(typeof label==='function')localize(title,label);
 else if(originalLabel===undefined)workflowLabel(title,label);
 else{
  const source=el('span',originalLabel);source.dataset.displayOriginal='';
  title.append(workflowLabel(el('span'),label),document.createTextNode(' — '),source);
 }
 section.append(title,content);parent.append(section);};
function verificationView(parent,conditions){
 if(!conditions)return;
 const ordinary=c=>c.due==='implementation'&&c.performer==='author'&&c.evidence.kind==='recorded-result'&&c.applicability.kind==='required';
 const section=el('section',undefined,'verification-conditions');
 section.append(el('h3','確認する目的と条件'),el('p',conditions.filter(ordinary).length+'件は、作者が実装までに技術試験を行い、独立レビュアーが結果を評価します。'));
 const stages={'plan-review':'Planの審査まで','design-review':'設計の審査まで',implementation:'実装まで',completion:'完了まで'};
 const roles={author:'作者',reviewer:'独立レビュアー',operator:'本人の試用'};
 const uses={'recorded-result':'実行結果の記録','host-current':'現在のファイルを確認','independent-execution':'レビュアー自身の実行','operator-use':'本人による使い勝手の確認'};
 const applicability={required:'必須',conditional:'条件に応じて実施',optional:'任意（理由を示して見送り可。失敗・未確認は未達）',unknown:'適用は未確認'};
 for(const c of conditions.filter(c=>!ordinary(c))){
  const item=el('section');item.append(el('h4',c.text),el('p','合格条件：'+c.passCondition),
   el('p',roles[c.performer]+' ／ '+stages[c.due]+' ／ '+uses[c.evidence.kind]),
   el('p',applicability[c.applicability.kind]+(c.applicability.reason?'：'+c.applicability.reason:'')));
  if(c.evidence.scope)item.append(el('p','対象：'+c.evidence.scope));
  if(c.evidence.environment)item.append(el('p','環境：'+c.evidence.environment));
  section.append(item);
 }
 parent.append(section);
}
document.body.className='project';document.body.replaceChildren();
const header=el('header'),headerRow=el('div',undefined,'project-header-row'),title=el('h1','Projectを選択'),labels=el('p','未選択','project-labels'),toolbar=el('nav',undefined,'project-toolbar'),status=el('p','','project-notice');
const button=(text,fn)=>{const b=el('button',text);b.onclick=fn;toolbar.append(b);return b;};
const freshness=el('p','','project-freshness');header.append(freshness);
const open=localize(button('開く',()=>act('open')),'open'),save=localize(button('保存',()=>act('save')),'save'),refresh=localize(button('更新',()=>load()),'refresh');
const previewBanner=el('p','','project-notice');previewBanner.hidden=true;
localize(toolbar,'matrixActions','aria-label');
headerRow.append(title,labels,toolbar);header.append(headerRow,previewBanner,status);
const completionReceiptNotice=el('p');
completionReceiptNotice.setAttribute('role','status');
completionReceiptNotice.hidden=true;header.append(completionReceiptNotice);
const decisionFeedback=el('p'),limitedButton=el('button');
decisionFeedback.setAttribute('role','status');decisionFeedback.hidden=true;limitedButton.hidden=true;
localize(limitedButton,language=>language==='en'?'Verify current approval target':'現在の承認対象を確認');
header.append(decisionFeedback,limitedButton);
let limitedCandidate=null,previousDisplay=false,decisionSaved=false;
function announceDecision(phase){
 const labels={checking:['承認対象を確認しています','Checking the approval target'],
  recording:['記録中','Saving the decision'],
  saved:['承認を保存しました。表示を更新しています','Decision saved. Updating the display.'],
  done:['承認済みの表示に更新しました','The saved decision is now displayed.']};
 if(!labels[phase])return;
 if(phase==='saved')decisionSaved=true;
 localize(decisionFeedback,language=>labels[phase][language==='en'?1:0]);decisionFeedback.hidden=false;
}
window.kmadProject.onDecisionProgress?.(announceDecision);
limitedButton.onclick=()=>{limitedButton.hidden=true;void limitedCandidate?.();};
let completionReceipt=null;
function clearCompletionReceipt(){
 completionReceipt=null;completionReceiptNotice.hidden=true;
}
function showCompletionReceipt(v,ref,result){
 const receipt=result?.completionDecision;
 if(!receipt||!sameRef(receipt.subjectRef,ref)||receipt.decisionRef?.kind!=='decision'||
    activityPhase==='transition'||viewIdentity!==projectIdentity(v))return;
 completionReceipt={project:projectIdentity(v),subjectRef:ref};
 localize(completionReceiptNotice,language=>language==='en'?
  `Operator COMPLETE saved for Completion r${ref.revision}.`:
  `Completion r${ref.revision} の本人承認を保存しました。`);
 completionReceiptNotice.hidden=false;
}
const activity=el('div',undefined,'project-activity'),activitySpinner=el('span',undefined,'project-activity-spinner'),activityText=el('span');
activity.setAttribute('role','status');activity.setAttribute('aria-live','polite');activity.setAttribute('aria-atomic','true');
activitySpinner.setAttribute('aria-hidden','true');activity.append(activitySpinner,activityText);activity.hidden=true;headerRow.after(activity);
let activityPhase=null;
function showActivity(phase){
 const busy=phase==='transition'||phase==='reading',error=phase==='error';
 const entering=phase==='transition'&&activityPhase!=='transition';
 activityPhase=phase;
 if(busy||error){
  activity.hidden=false;activity.classList.toggle('is-error',error);activitySpinner.hidden=error;
  localize(activityText,error?'projectLoadFailed':phase==='transition'?'projectSwitching':'projectLoading');
 }else if(phase==='idle')activity.hidden=true;
 main.setAttribute('aria-busy',String(busy));
 if(entering)activity.scrollIntoView({block:'nearest',behavior:'instant'});
}
const identity=el('details'),identityText=el('pre');identity.append(localize(el('summary'),'projectInformation'),identityText);
const context=el('details'),contextBody=el('div');context.append(localize(el('summary'),'projectContext'),contextBody);
const counts=el('p','','project-counts'),main=el('main'),scroll=el('section',undefined,'project-scroll'),matrix=el('div',undefined,'project-grid'),aside=el('aside'),detail=el('div');
const detailPanel=el('section'),detailHeading=localize(el('h2'),'cellIntersection');
scroll.append(matrix);detailPanel.append(detailHeading,detail);aside.append(detailPanel);main.append(scroll,aside);
const shell=el('div',undefined,'pmv-shell'),workspace=el('div',undefined,'pmv-workspace'),summary=el('section',undefined,'pmv-summary');
summary.setAttribute('aria-label','Assessment summary');summary.tabIndex=0;
const all=el('section',undefined,'project-review'),footer=localize(el('footer'),'draftAdoption');
const gaps=el('section',undefined,'project-gaps'),gapTitle=el('h2'),gapEmpty=el('p'),gapList=el('ol');
gaps.append(gapTitle,gapEmpty,gapList);gaps.hidden=true;detail.tabIndex=-1;
const projectWorkspace=el('div',undefined,'project-workspace');
projectWorkspace.append(header,counts,main,gaps,all);
document.body.append(projectWorkspace,identity,context,footer);
const decisionPanel=el('section',undefined,'pmv-panel project-decisions');
const tabs=el('nav',undefined,'project-tabs'),matrixView=el('section'),panelView=el('section'),executionView=el('section',undefined,'project-execution');
tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','Project views');
const views={matrix:matrixView,panel:panelView,execution:executionView},tabButtons={};
let activeTab='matrix',viewIdentity=null,definitionIdentity=null,tabbed=false,loading=false;
let positions={};
let viewModes={assessment:'canonical',outcome:'canonical'},proposalVersions={},lastView=null,displayEntries=new Map();
const matrixControls=el('section',undefined,'view-controls');
for(const [key,label] of [['matrix','Matrix'],['panel','Cognitive Update Panel'],['execution','Execution / Decision']]){
 const b=el('button',label);b.id='project-tab-'+key;b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-controls','project-view-'+key);
 const v=views[key];v.id='project-view-'+key;v.setAttribute('role','tabpanel');v.setAttribute('aria-labelledby',b.id);
 b.onclick=()=>{rememberPosition();activeTab=key;showTab();window.scrollTo(0,0);if(key==='matrix')scroll.scrollLeft=positions.matrix?.matrix||0;void refreshFlow.request(false);};
 b.onkeydown=e=>{const keys=Object.keys(views),i=keys.indexOf(key);let next;
  if(e.key==='ArrowRight')next=(i+1)%3;if(e.key==='ArrowLeft')next=(i+2)%3;if(e.key==='Home')next=0;if(e.key==='End')next=2;
  if(next!==undefined){e.preventDefault();Object.values(tabButtons).forEach(x=>x.tabIndex=-1);tabButtons[keys[next]].tabIndex=0;tabButtons[keys[next]].focus();}
 };
 tabButtons[key]=b;tabs.append(b);
}
executionView.append(el('h2','Execution / Decision'),el('p','Projectを選択してください。'));
panelView.append(decisionPanel);main.before(tabs);tabs.hidden=true;
function rememberPosition(){if(tabbed&&!loading)positions[activeTab]={x:scrollX,y:scrollY,matrix:scroll.scrollLeft};}
function restorePosition(){const pos=positions[activeTab]||{x:0,y:0,matrix:0};window.scrollTo(pos.x,pos.y);if(activeTab==='matrix')scroll.scrollLeft=pos.matrix;}
function showTab(){document.body.classList.toggle('exec-active',tabbed&&activeTab==='execution');tabs.hidden=!tabbed;for(const [key,v] of Object.entries(views)){v.hidden=key!==activeTab;tabButtons[key].setAttribute('aria-selected',String(key===activeTab));tabButtons[key].tabIndex=key===activeTab?0:-1;}}
function tabLayout(){tabbed=true;matrixView.replaceChildren(matrixControls,counts,shell);panelView.append(decisionPanel);main.replaceChildren(matrixView,panelView,executionView);showTab();}
function projectIdentity(v){return JSON.stringify([v.expected?.documentId,v.expected?.projectId,v.workData?v.expected?.sessionId:v.cognition?.upstream?.identity?.instanceId,v.documentPath]);}
let generation=0,current=null,selected=null;
new ResizeObserver(()=>{projectWorkspace.style.paddingTop=status.classList.contains('revision-pending')?Math.ceil(status.getBoundingClientRect().height)+'px':'';}).observe(status);
// Governor Strategic Matrix DOM groups, with Project-owned data and selection.
function layout(adopted){
 tabbed=false;tabs.hidden=true;document.body.classList.remove('exec-active');
 document.documentElement.classList.toggle('project-adopted',adopted);
 document.body.classList.toggle('project-adopted',adopted);
 main.className=adopted?'pmv-page':'';
 scroll.className=adopted?'pmv-panel pmv-matrix-wrap':'project-scroll';
 matrix.className=adopted?'pmv-matrix':'project-grid';
 aside.className=adopted?'pmv-aside':'';
 detailPanel.className=adopted?'pmv-panel pmv-detail':'';
 detail.className=adopted?'pmv-detail-content':'';
 gaps.className=adopted?'pmv-panel pmv-gap-panel':'project-gaps';
 gapList.className=adopted?'pmv-gap-list':'';
 if(adopted){workspace.append(scroll,aside);shell.append(summary,workspace,gaps);main.replaceChildren(counts,shell);}
 else{main.replaceChildren(scroll,aside);projectWorkspace.insertBefore(counts,main);main.after(gaps);}
}
function clearView(preserveTabs=false){
 decisionPanel.replaceChildren();decisionPanel.hidden=true;current=null;matrix.replaceChildren();detail.replaceChildren();all.replaceChildren();
 counts.className='project-counts';counts.textContent='—';identityText.textContent='';gapList.replaceChildren();gaps.hidden=true;
 summary.replaceChildren();matrix.style.minWidth='';matrix.style.maxWidth='';matrix.style.gridTemplateColumns='';if(!preserveTabs)layout(false);
 title.textContent='Project';document.title='K-MAD';
}
function selectionIdentity(v){return JSON.stringify([v.expected?.sessionId,v.expected?.routingEpoch,
 v.expected?.documentId,v.expected?.projectId,v.cognition?.upstream?.identity?.instanceId,
 v.workData?.presentation?.definitionDigest??v.cognition?.upstream?.definition?.definitionDigest]);}
function presentationState(content,body){
 if(!body||!Array.isArray(body.definition?.cells)||!Array.isArray(content?.cells)||!body.assessment?.cells||typeof body.assessment.cells!=='object'||Array.isArray(body.assessment.cells))return 'shape';
 const mismatch=body.binding?.mismatch;
 if(!((body.currentness==='CURRENT'&&mismatch==='none')||
 (body.currentness==='NON_CURRENT'&&['DEFINITION_REVIEW_REQUIRED','DEFINITION_SHAPE_MIGRATION_REQUIRED'].includes(mismatch))))return 'unavailable';
 if(mismatch==='DEFINITION_SHAPE_MIGRATION_REQUIRED')return 'shape';
 const keys=body.definition.cells.map(c=>c.key),yes=content.cells.filter(c=>c.applies==='YES').map(c=>c.capabilityId+'×'+c.processId);
 const records=Object.keys(body.assessment.cells);
 if(new Set(keys).size!==keys.length||new Set(yes).size!==yes.length||keys.length!==yes.length||keys.length!==records.length||
 keys.some(k=>!yes.includes(k)||!records.includes(k)||!['achieved','gap','unassessed'].includes(body.assessment.cells[k]?.status)))return 'shape';
 return body.currentness==='CURRENT'?'current':'noncurrent';
}

function detailContent(parent,c,content,body){
 if(body&&c.applies==='YES'){
  const a=body.assessment.cells[c.capabilityId+'×'+c.processId];
  const cap=content.capabilities.find(x=>x.id===c.capabilityId),proc=content.processes.find(x=>x.id===c.processId);
  const heading=el('h2',c.capabilityId+' × '+c.processId+' — '+cap.name+' × '+proc.name);
  heading.dataset.displayOriginal='';
  const assessment=displayEntries.has(c.capabilityId+'×'+c.processId);
  const note=viewModes.assessment==='proposal'?(assessment?'matrixProposedCell':'matrixUnchangedCell'):
   body.currentness==='NON_CURRENT'?'matrixOfficialNonCurrent':'matrixOfficialAssessment';
  parent.append(heading,localize(el('p'),note));
  if(!assessment)parent.append(localize(el('p',undefined,'pmv-detail-meta'),language=>
   'revision '+display(a?.revision)+' · '+display(a?.updatedAt)+' · '+display(a?.actor)+' ('+displayText(language,'matrixActorAttribution')+')'));
  const status=el('p');status.append(el('span',a?.status??'未取得','pmv-status-label pmv-status-'+a?.status));parent.append(assessment?localize(el('h3'),'matrixProposedAssessment'):el('h3','Current assessment'),status);
  field(parent,displayEntries.has(c.capabilityId+'×'+c.processId)?'案のGap':'Material gap',a?.gap);field(parent,displayEntries.has(c.capabilityId+'×'+c.processId)?'案の評価理由':'Assessment reason',a?.reason);field(parent,'Normative rationale (Definition)',c.rationale);
  const entry=displayEntries.get(c.capabilityId+'×'+c.processId);if(entry)observations(parent,entry);
 }
 const cap=content.capabilities.find(a=>a.id===c.capabilityId),proc=content.processes.find(a=>a.id===c.processId);
 field(parent,'Capability',cap.meaning,undefined,cap.id+' '+cap.name);
 field(parent,'Operational Process',proc.meaning,undefined,proc.id+' '+proc.name);
 field(parent,c.applies==='YES'?'Cellの意味':'Not a Cell — NOの理由',c.applies==='YES'?c.meaning:c.rationale);
 if(c.applies==='YES')field(parent,'成立条件',c.condition,'project-condition');
 if(!body||c.applies==='NO')field(parent,'採用source / Draftの根拠',c.rationale);
 field(parent,'根拠の区分',c.epistemic);
 field(parent,'Draftでの初期候補（正式評価ではない）',c.initialStatus);
 const sources=content.sources.filter(s=>c.sourceIds.includes(s.id));
 if(sources.length)field(parent,'参照した出所',sources);
 else parent.append(workflowLabel(el('h3'),'参照した出所'),localize(el('p'),'matrixNoSources'));
}
function choose(c,navigate=false){
 if(!current)return;
 const key=c.capabilityId+'×'+c.processId;selected={identity:current.identity,key};detail.replaceChildren();detailContent(detail,c,current.content,current.body);
 for(const b of matrix.querySelectorAll('button'))b.classList.toggle(current.body?'pmv-selected':'selected',b.dataset.key===selected.key);
 if(navigate){const tile=[...matrix.querySelectorAll('button')].find(b=>b.dataset.key===key);tile?.scrollIntoView({block:'nearest',inline:'nearest'});detail.focus({preventScroll:true});const r=detail.getBoundingClientRect();if(r.top<0||r.top>=innerHeight)(detail.firstElementChild||detail).scrollIntoView({block:'nearest'});}
}
let auxiliaryRoute=null,contextContent=null;
function updateAuxiliary(v){
 const route=JSON.stringify([v.expected?.sessionId,v.expected?.routingEpoch,v.documentPath]);
 if(route!==auxiliaryRoute){identity.open=context.open=false;auxiliaryRoute=route;}
 const content=v.ok?(v.presentation||v.content):null;
 const next=content?JSON.stringify([content.context,content.sources]):null;
 if(next===contextContent)return;
 const focused=contextBody.contains(document.activeElement),label=focused?document.activeElement.closest('section')?.querySelector('h3')?.textContent:null;
 contextBody.replaceChildren();contextContent=next;
 if(content){for(const [k,value] of Object.entries(content.context))field(contextBody,k,value);field(contextBody,'出所の一覧',content.sources);}
 if(focused){const target=[...contextBody.querySelectorAll('section')].find(s=>s.querySelector('h3')?.textContent===label)?.querySelector('pre');
  if(target){target.tabIndex=-1;target.focus({preventScroll:true});}else context.querySelector('summary').focus({preventScroll:true});}
}
function render(v){
 if(completionReceipt&&v.ok&&projectIdentity(v)!==completionReceipt.project)clearCompletionReceipt();
 clearLocalization(title);clearLocalization(labels);
 previewBanner.hidden=!v.preview;
 if(v.preview){
  const preview=v.preview;
  localize(previewBanner,language=>{
   const english=language==='en';let ends=preview.expiresUtc;
   if(ends){try{ends=new Intl.DateTimeFormat(english?'en':'ja',{dateStyle:'long',timeStyle:'long',timeZone:preview.timeZone}).format(new Date(ends));}catch{}}
   if(english)return `${ends?`Preview ends ${ends} (${preview.timeZone}).`:'Preview end time unverified.'} ${preview.active?'After the preview, you can still view and export your projects.':'Development is disabled. You can view and export your projects.'} Update to the full version to continue development.`;
   return `${ends?`プレビュー終了日時 ${ends}（${preview.timeZone}）。`:'終了日時を確認できません。'} ${preview.active?'期限後も既存Projectの閲覧・取り出しができます。':'開発操作は停止しています。既存Projectの閲覧・取り出しができます。'} 開発を続けるには正式版への更新が必要です。`;
  });
 }
 const common=!!v.workData,domain=v.workData?.presentation;
 if(v.ok&&v.workData?.upgradeRequired){lastView=v;clearView(false);title.textContent='Project';labels.textContent=v.documentPath||'';save.disabled=true;open.disabled=refresh.disabled=false;detail.append(el('p','履歴を保持したまま新しい共通業務形式へ移行する準備が必要です。担当AIが現在の資料と未解決の仕事を確認します。移行前の承認状態を現在の進捗として表示しません。'));return;}
 updateAuxiliary(v);
 lastView=v;displayEntries=new Map();matrixControls.replaceChildren();
 const keep=tabbed&&!v.ok;clearView(keep);
 save.disabled=!v.ok||v.mode!=='draft'||v.review||v.preview?.active===false;
 open.disabled=refresh.disabled=!!v.review;
 identityText.textContent=JSON.stringify({documentPath:v.documentPath,dataPath:v.dataPath,targetCode:v.targetCode,expected:v.expected,
  identity:v.cognition?.upstream?.identity,binding:v.cognition?.upstream?.binding},null,2);
 const notices=[v.preferenceNotice,v.sharingNotice].filter(Boolean);
 status.textContent=notices.join(' ');
 if(v.targetCode?.currentness?.state==='confirmation-required'){
  if(notices.length)status.append(' ');
  status.append(localize(el('span'),'projectMoved'));
 }
 status.classList.toggle('revision-pending',!!(v.revisionPreview||v.revisionReview));
 if(v.review)status.textContent='全内容を確認し、上の「レビュー」メニューから採用確認へ進むか中止してください。';
 if(!v.ok){selected=null;if(keep){for(const x of [matrixView,panelView,executionView])x.replaceChildren(el('p',v.decisionRecovery||'現在値を取得できません。更新または再接続を確認してください。'));showTab();}if(v.decisionRecovery){labels.textContent=v.decisionRecovery;detail.textContent='決定は保存されています。表示は自動的に再取得します。';return;}if(v.error?.code==='PROJECT_TRANSITION'){labels.textContent='切替中';return;}title.textContent=v.mode==='adopted'?'採用済みProject':'Projectを確認できません';labels.textContent=(v.mode==='adopted'?'OFFLINE':'BLOCKED')+' — '+(v.error?.code||'REFRESH_REQUIRED');detail.textContent=common?'現在値は表示できません。更新または再接続を確認してください。':'現在値は表示できません。更新またはProjectメニューの復旧を確認してください。';return;}
 if(v.mode==='none'){
  localize(footer,'draftAdoption');
  viewIdentity=null;definitionIdentity=null;activeTab='matrix';positions={};selected=null;
  localize(title,'selectProject');localize(labels,'unselected');
  detail.append(localize(el('p'),'projectStart'),localize(el('p'),'projectConnect'));
  return;
 }
 const content=common?domain?.matrix:v.presentation||v.content;let body=v.cognition?.upstream;
 if(common&&content){const digest=domain.definitionDigest,bound=domain.assessment?.boundDefinitionDigest;body={definition:{definitionDigest:digest,cells:(Array.isArray(content.cells)?content.cells:[]).filter(c=>c.applies==='YES').map(c=>({key:c.capabilityId+'×'+c.processId}))},assessment:domain.assessment,currentness:digest&&bound===digest?'CURRENT':'NON_CURRENT',binding:{mismatch:digest&&bound===digest?'none':'DEFINITION_REVIEW_REQUIRED'}};}
 const canonicalBody=body;
 if(common&&!content){layout(true);selected=null;title.textContent='Project';labels.textContent=v.documentPath||'';matrixControls.append(el('p',domain?.matrixAvailability?.availability==='unavailable'?'Matrixを取得できません。参照原本を確認して再取得してください。':'Matrixはまだ採用されていません。'));}
 if(content){
 if(!content){selected=null;labels.textContent='REFRESH_REQUIRED';return;}
 const nextIdentity=projectIdentity(v),nextDefinition=body?.definition?.definitionDigest;
 if(nextIdentity!==viewIdentity){activeTab='matrix';positions={};selected=null;viewModes={assessment:'canonical',outcome:'canonical'};proposalVersions={};}else if(nextDefinition!==definitionIdentity){selected=null;delete positions.matrix;}
 viewIdentity=nextIdentity;definitionIdentity=nextDefinition;
 const identityKey=selectionIdentity(v);
 if(selected?.identity!==identityKey)selected=null;
 if(common&&body&&!v.review){
  const proposals=(domain.comparisons||[]).filter(x=>['assessment','feedback'].includes(x.stage));
  if(proposals.some((q,i)=>proposals.findIndex(x=>x.stage===q.stage)!==i))throw Error('REVIEW_PROJECTION_INVALID');
  const prior=proposalVersions.matrixStage;
  let stage=prior|| (proposals.some(q=>q.stage==='assessment')?'assessment':'feedback');
  let q=proposals.find(q=>q.stage===stage);
  if(prior&&!q){viewModes.assessment='canonical';stage=proposals.some(q=>q.stage==='assessment')?'assessment':'feedback';q=proposals.find(q=>q.stage===stage);}
  proposalVersions.matrixStage=stage;
  if(proposals.length>1){const select=el('select');select.setAttribute('aria-label','評価案／成果の反映案');for(const [value,label] of [['assessment','評価案'],['feedback','成果の反映案']]){const o=el('option',label);o.value=value;select.append(o);}select.value=stage;select.onchange=()=>{proposalVersions.matrixStage=select.value;generation++;render(v);};matrixControls.append(select);}
  const proposalLabel=q?(stage==='assessment'?'評価案':'成果反映案'):'評価案・成果反映案';
  modeControl(matrixControls,'assessment',q?.subjectRef,!!q?.valid,proposalLabel);
  const revision=domain.comparisons?.find(x=>x.stage==='matrix-revision');
  if(revision){
   const revisionState=revision.valid?'提出済み':'基礎や資料の再確認が必要';
   const pendingConditions=revision.valid&&revision.issues?.length?' 確認・採用に必要な条件が残っています。':'';
   matrixControls.append(el('p','Matrix改訂案 r'+revision.subjectRef.revision+'（'+revisionState+'）。Projectメニューの「Matrix改訂を確認…」が確認先です。'+pendingConditions));
  }
  if(q){matrixControls.append(el('p','対象 '+(Array.isArray(q.entries)?q.entries.length:'未確認')+' / 全 '+Object.keys(body.assessment?.cells||{}).length+' Cell · 案 r'+q.subjectRef.revision+' · 参照基礎：'+(q.valid?'最新':'再確認が必要')+(q.valid?'':' · 案プレビュー停止（基礎・対応を再確認）')));
   if(viewModes.assessment==='proposal'&&q.valid&&Array.isArray(q.entries)&&q.after?.cells){body={...body,assessment:q.after};displayEntries=new Map(q.entries.map(e=>[e.key,e]));matrixControls.append(el('p',stage==='feedback'?'成果の反映案の集計・未反映':'案の集計・未反映。輪郭のあるCellが案の対象、対象外は正本の値です。'));proposalDetails(matrixControls,null,{ref:q.subjectRef,v});commonDecision(matrixControls,q.subjectRef,v,stage==='feedback'?'成果の反映の確認…':'一括承認の確認…');}
  }
  if(viewModes.assessment!=='proposal')matrixControls.append(localize(el('p'),'matrixOfficialView'));
 }
 if(body&&v.decisionView&&!v.review&&!v.revisionPreview){
  const q=v.decisionView.assessmentProposal;
  const preview=assessmentOverlay(v,body);
  if(viewModes.assessment==='proposal'&&!preview) viewModes.assessment='canonical';
  modeControl(matrixControls,'assessment',q?.status==='PROPOSED'?q.proposalRef:null,!!preview);
  if(q?.status==='PROPOSED'){
   matrixControls.append(el('p','対象 '+q.proposal.content.entries.length+' / 全 '+Object.keys(body.assessment.cells).length+' Cell · 案 r'+q.proposalRef.revision+' · 参照基礎：'+(q.basis==='CURRENT'?'最新':'再確認が必要')+(preview?'':' · 案プレビュー停止（基礎・対応を再確認）')));
  }
  if(viewModes.assessment==='proposal'&&preview){
   body=preview.body;displayEntries=preview.entries;
   matrixControls.append(el('p','案の集計・未反映。輪郭のあるCellが案の対象、対象外は正本の値です。'));
   proposalDetails(matrixControls,q);invoke(matrixControls,'一括承認の確認…','assessment',q.proposalRef);
  }else matrixControls.append(localize(el('p'),'matrixOfficialView'));
 }
 current={content,body,identity:identityKey};
 if(body)layout(true);title.textContent=content.name;document.title=content.name+' — K-MAD';
 if(body)localize(labels,language=>displayText(language,'matrixAdopted')+' · '+body.currentness+
  (body.currentness==='NON_CURRENT'?' — '+body.binding.mismatch:''));
 else localize(labels,language=>{
  const text=key=>displayText(language,key);
  const draftStatus=v.review?text('matrixDraftReview'):v.dirty?
   text('matrixDraftUnsaved')+' r'+v.workingRevision+' / '+text('matrixDraftSaved')+' '+(v.savedRevision??text('none')):
   text('matrixDraftSaved')+' r'+v.savedRevision;
  return text('matrixDraft')+' · '+draftStatus;
 });
 const yes=content.cells.filter(c=>c.applies==='YES').length;
 counts.textContent='C '+content.capabilities.length+' × O '+content.processes.length+' · Cell '+yes+' · Not a Cell '+(content.cells.length-yes);
 if(body){
  const state=presentationState(content,body);
  if(state==='unavailable'){clearView();selected=null;localize(labels,'matrixUnavailable');return;}
  if(state==='shape'){
   current=null;selected=null;counts.textContent='—';
   localize(labels,language=>'NON_CURRENT — '+displayText(language,'matrixBindingMismatch')+' ('+body.binding.mismatch+')');
   detail.append(localize(el('span'),'matrixCountsSuspended'));return;
  }
  const m=model(body);counts.className='pmv-binding-line';
  for(const [label,value] of [['Active Cells',m.cells.size],['Achieved',m.counts.achieved],['Gap',m.counts.gap],['Unassessed',m.counts.unassessed]]){
   const item=el('div',undefined,'pmv-panel pmv-metric');item.append(el('strong',String(value)),el('span',label));summary.append(item);
  }
  if(state==='noncurrent')counts.append(localize(el('span'),language=>' · '+displayText(language,'matrixNonCurrent')));
  gaps.hidden=false;localize(gapTitle,viewModes.assessment==='proposal'?'matrixProposedGaps':state==='current'?'matrixCurrentGaps':'matrixStoredGaps');
  const gapCells=content.cells.filter(c=>c.applies==='YES'&&(body.assessment.cells[c.capabilityId+'×'+c.processId]?.status==='gap'||displayEntries.has(c.capabilityId+'×'+c.processId)));
  localize(gapEmpty,'matrixNoGaps');gapEmpty.hidden=gapCells.length>0;
  for(const c of gapCells){const key=c.capabilityId+'×'+c.processId,li=el('li'),b=el('button',key+': '+(displayEntries.has(key)&&body.assessment.cells[key].status!=='gap'?'例外 '+body.assessment.cells[key].status+' — '+body.assessment.cells[key].reason:display(body.assessment.cells[key].gap)),'pmv-gap-link');b.onclick=()=>choose(c,true);li.append(b);gapList.append(li);}
 }
 matrix.style.gridTemplateColumns=body?`190px repeat(${content.processes.length}, minmax(105px, 1fr))`:`minmax(150px, 1.1fr) repeat(${content.processes.length}, minmax(130px, 1fr))`;
 if(body){
  const n=content.processes.length,wmin=190+112*n,wpref=190+118*n,p=wpref+30;
  matrix.style.minWidth=wmin+'px';matrix.style.maxWidth=wpref+'px';
  shell.style.setProperty('--pmv-shell-max',(p+Math.max(340,.425*p)+16)+'px');
  scroll.style.setProperty('--pmv-panel-max',p+'px');
 }else{matrix.style.minWidth='';matrix.style.maxWidth='';}
 const axis=(id,name,row=false)=>{
  const node=el('div',id,body?(row?'pmv-row-label':'pmv-axis'):(row?'project-axis project-row-label':'project-axis'));
  const label=el(body?'small':'span',body?name:'\n'+name);label.dataset.displayOriginal='';node.append(label);return node;
 };
 matrix.append(body?axis('Capability Element ↓','Operational Process →'):el('div','Capability / Operational Process','project-axis'));
 for(const o of content.processes)matrix.append(axis(o.id,o.name));
 const cells=new Map(content.cells.map(c=>[c.capabilityId+'×'+c.processId,c]));
 for(const cap of content.capabilities){
  matrix.append(axis(cap.id,cap.name,true));
  for(const proc of content.processes){
   const key=cap.id+'×'+proc.id,c=cells.get(key),record=body?.assessment.cells[key];
   if(!c){matrix.append(el('div','未取得','project-tile'));continue;}
   const kind=c.applies==='NO'?'not-cell':body?(record?.status||'missing'):'draft-cell';
   const text=c.applies==='NO'?'Not a Cell':body?(record?.status||'Assessmentなし'):'Cell・未承認';
   const tile=el('button',undefined,body?'pmv-cell pmv-'+kind:'project-tile '+kind);tile.append(el('span',key,body?'pmv-cell-key':'project-cell-key'),el('span',text,body?'pmv-cell-status':'project-cell-status'));tile.dataset.key=key;if(displayEntries.has(key))tile.classList.add('pmv-proposed');
   tile.setAttribute('aria-label',key+' '+text);tile.onclick=()=>choose(c,true);matrix.append(tile);
  }
 }
 if(selected&&cells.has(selected.key))choose(cells.get(selected.key));else detail.append(localize(el('span'),'matrixCellHelp'));
 if(v.review){
  all.append(el('h2','レビュー対象の全交点'));
  for(const c of content.cells){const section=el('details');section.open=true;section.append(el('summary',c.capabilityId+' × '+c.processId+' — '+c.applies));detailContent(section,c,content,null);all.append(section);}
 }
 if(v.revisionPreview||v.revisionReview){
  const p=v.revisionPreview,m=p?.materials,c=v.revisionReview,source=c?.comparison;
  const revision=c?c.subject.ref.revision:m.proposal.revision,digest=c?c.subject.ref.digest:p.previewDigest;
  const before=c?source.beforeMatrix:m.current.source.content,after=c?source.afterMatrix:m.proposal.content,mapping=c?source.mapping:m.proposal.mapping,assessment=c?source.before:m.current.assessments;
  const rules=c?c.subject.ruleSet:m.ruleSet;
  status.textContent='native採用確認が開いています。比較面はそのまま閲覧できます。確認を中止して再確認する場合は、改訂確認メニューの「確認を中止」を選んでください。';
  labels.textContent='未採用の改訂案 r'+revision+' / '+digest.slice(0,16);
  const review=el('section');review.append(el('h2','採用前の比較と独立レビュー'));
  field(review,'経路観測（独立性の認証ではありません）',c?'未記録。保存された帰属・非寄与の申告を確認してください。':p.routeNotice);
  field(review,'Reviewer / 関連する寄与者（会話・担当の申告ラベル）',c?c.evaluations.map(e=>commonText(e.record.body.writer)).join(', ')+' / '+commonText(c.subject.body.contributors):p.reviewer+' / '+p.contributors.join(', '));
  field(review,'ラベル照合と本人確認の区別',p?.labelNotice || 'ラベル・接続は独立性の認証ではありません。');
  for(const rule of rules.rules)field(review,rule.id+' — '+rule.title,rule.definition);
  field(review,'製品Rule-set',rules.id+'@'+rules.revision+' / '+(c?c.subject.body.ruleSetRef:m.ruleSetDigest));
  matrixComparison(review,before,after,mapping,assessment);
  field(review,'旧軸・背景・出所',before);
  field(review,'新軸・背景・出所',after);
  field(review,'関連/除外の根拠',c?c.subject.body.contributors:m.proposal.lineage);
  if(m?.predecessor){field(review,'直前案の原資料',m.predecessor.content);field(review,'直前案の寄与者・保存経路',m.predecessor.saveProvenance);}
  field(review,'保存側の寄与・経路（自己申告と観測）',c?c.subject.body.provenance||'未記録':m.proposal.saveProvenance);
  for(const r of m?.reviews||[]){
   const item=el('details');item.append(el('summary',r.response.reviewer+' — '+r.response.semanticReview.result));
   field(item,'Rule判定',r.response.ruleResults);field(item,'意味判定',r.response.semanticReview);
   field(item,'系譜判定',r.response.lineageAssessment);field(item,'非寄与の自己申告',r.response.independenceDeclaration);
   field(item,'指摘 / 処置', {findings:r.response.findings,resolutions:r.response.resolutions});
   field(item,'結果記録側の観測',r.observedRoute);
   for(const ev of r.response.evidence){let text;try{text=new TextDecoder('utf-8',{fatal:true}).decode(Uint8Array.from(atob(ev.bytesBase64),c=>c.charCodeAt(0)));}catch{text='証拠を表示できません。採用せず再確認してください。';}field(item,ev.label+' / '+ev.sha256,text);}
   review.append(item);
  }
  if(c){for(const e of c.evaluations){const item=el('details');item.append(el('summary',commonText(e.record.body.writer)+' — '+e.record.body.verdict));field(item,'Rule判定',e.record.ruleText);field(item,'意味判定',e.record.judgmentText);field(item,'系譜判定',e.record.detailText?.nonContribution||'未記録');field(item,'非寄与の自己申告',e.record.detailText?.nonContribution||'未記録');field(item,'指摘 / 処置',e.record.detailText?.priorDisposition||'未記録');field(item,'結果記録側の観測',e.record.body.provenance||'未記録');conditionReviewDetail(item,e.record);technical(item,e.record.body);review.append(item);}if(c.operatorChecks.length){status.textContent='比較と条件を確認し、確認領域から採用確認へ進んでください。';commonDecision(review,c.subject.ref,v,'内容を確認して承認',()=>lastView===v&&review.isConnected);}}
  all.prepend(review);
 }
 }
 if((body||common)&&!v.review&&!v.revisionPreview&&!v.revisionReview){
  renderExecution(v);
  panelView.replaceChildren(decisionPanel);
  if(v.decisionView||common)renderDecisions(v.decisionView,content,canonicalBody,common?v:null);
  else{decisionPanel.hidden=false;decisionPanel.append(el('p','Panelの現在値を取得できません。'));}
  tabButtons.panel.textContent='Cognitive Update Panel';
  tabLayout();
 }
 localize(footer,body||common?'projectFileAndData':'workingDraft');
}
function sameIdentity(a,b){return !!a&&!!b&&['documentId','projectId','instanceId','documentPath'].every(k=>a[k]===b[k]);}
function assessmentOverlay(v,body){
 const q=v.decisionView?.assessmentProposal,p=q?.proposal;
 if(q?.status!=='PROPOSED'||q.basis!=='CURRENT'||body.currentness!=='CURRENT'||!sameIdentity(p?.identity,v.decisionView.identity)||p?.base?.definitionDigest!==body.definition.definitionDigest)return null;
 if(p.identity.documentId!==v.expected.documentId||p.identity.projectId!==v.expected.projectId||p.identity.instanceId!==body.identity.instanceId)return null;
 const entries=new Map(),cells={...body.assessment.cells};
 for(const e of p.content.entries){const key=e.cell.key,old=cells[key];
  if(!old||entries.has(key)||display(old.revision)!==String(e.expectedRevision)||!body.definition.cells.some(c=>c.key===key))return null;
  entries.set(key,e);cells[key]={...old,status:e.status,gap:e.gap,reason:e.reason};
 }
 return {entries,body:{...body,assessment:{...body.assessment,cells}}};
}
function modeControl(parent,kind,ref,available,proposalLabel='案'){
 const bar=el('div',undefined,'display-mode');bar.setAttribute('role','group');localize(bar,kind==='assessment'?'matrixViewLabel':'outcomeViewLabel','aria-label');
 const pending=!!ref;if(!pending)viewModes[kind]='canonical';
 const version=pending?JSON.stringify(ref):null,prior=proposalVersions[kind];proposalVersions[kind]=version;
 for(const [mode,label] of [['canonical','承認済'],['proposal',pending?proposalLabel+' r'+ref.revision:proposalLabel+'なし']]){
  const b=workflowLabel(el('button'),label);b.id='mode-'+kind+'-'+mode;b.type='button';b.setAttribute('aria-pressed',String(viewModes[kind]===mode));b.disabled=mode==='proposal'&&(!pending||!available);
  b.onclick=()=>{if(loading)return;rememberPosition();viewModes[kind]=mode;render(lastView);restorePosition();document.getElementById(b.id)?.focus({preventScroll:true});};bar.append(b);
 }
 parent.append(bar);if(prior&&version&&prior!==version&&viewModes[kind]==='proposal')parent.append(el('p','新版 r'+ref.revision+' を表示'));
}
function technical(parent,value){const d=el('details',undefined,'decision-technical');d.append(localize(el('summary',undefined),'identityAndSource'));field(d,'識別情報',value);parent.append(d);}
function observations(parent,entry){for(const o of entry.observations||[]){const d=el('details',undefined,'decision-observation');d.append(el('summary','観測：'+o.subject));for(const [k,name] of [['subject','観測対象'],['source','出所'],['observedAt','観測時刻'],['method','確認方法'],['claim','観測からの主張'],['uncertainty','不確実性・限界'],['excerpt','記録した内容']])field(d,name,o[k]);technical(d,{id:o.id,contentDigest:o.contentDigest,supersedesObservation:o.supersedesObservation});parent.append(d);}}
function proposalDetails(parent,q,common){
 if(common){const d=el('details',undefined,'proposal-evidence');d.append(localize(el('summary'),'proposalGrounds'));let loaded=false;d.ontoggle=async()=>{if(!d.open||loaded)return;loaded=true;try{await commonDetail(d,common.ref,common.v);}catch(e){field(d,'取得できません',e.message);loaded=false;}};parent.append(d);return;}const d=el('details',undefined,'proposal-evidence');d.append(localize(el('summary'),'proposalGrounds'));const c=q.proposal.content;field(d,'全体の理由',c.rationale);
 for(const r of c.ruleConsiderations.considerations){field(d,r.ruleId+' — 理由',r.reason);field(d,'限界',r.limitations);}
 field(d,'作成者（帰属）',q.proposal.declaredAuthor);field(d,'保存時刻',q.proposal.savedAt);technical(d,{identity:q.proposal.identity,proposalRef:q.proposalRef,previousRef:q.proposal.previousRef});parent.append(d);
}
function invoke(parent,label,method,ref){const b=workflowLabel(el('button'),label);b.dataset.decisionAction=method;b.dataset.proposalRef=JSON.stringify(ref??null);b.onclick=async()=>{b.disabled=true;try{await window.kmadProject[method](...(ref?[ref]:[]));}finally{await refreshFlow.request(false);}};parent.append(b);}
function outcomeProse(parent,p,content,body){for(const [k,name] of [['outcome','Outcome — 成果'],['route','Route — 経路'],['scope','Scope — 対象範囲'],['deferred','Deferred — 今回見送るもの']])field(parent,name,p&&typeof p==='object'?p[k]:undefined,'decision-prose');
  if(typeof p!=='object')field(parent,'保存された全文',p);
  const origin=el('details');origin.append(localize(el('summary',undefined),'outcomeSource'));if(!p?.origin||p.origin.type==='direct')origin.append(localize(el('p',undefined),'noSelectedCell'));for(const [name,refs] of [['主な対象',[p?.origin?.lead]],['関連する対象',p?.origin?.supporting||[]]])for(const r of refs.filter(Boolean)){const [cap,proc]=r.key.split('×');const row=el('p'),cell=el('span',(content?.capabilities.find(x=>x.id===cap)?.name||cap)+' × '+(content?.processes.find(x=>x.id===proc)?.name||proc));cell.dataset.displayOriginal='';
   row.append(workflowLabel(el('span'),name),document.createTextNode(': '),cell,document.createTextNode(' / '),
    localize(el('span'),language=>body?.assessment?.cells[r.key]?.status||displayText(language,'noCurrentMatrixCell')));origin.append(row);}technical(origin,p?.origin);parent.append(origin);
}
function renderDecisions(v,content,body,commonView){
 const domain=commonView?.workData.presentation,a=v?.authority,q=v?.outcomeProposal,outcome=domain?.outcome;
 if(commonView&&(!outcome||outcome.availability==='unavailable')){decisionPanel.hidden=false;decisionPanel.append(workflowLabel(el('p'),'Panelの現在値を取得できません。'));return;}
 const row=commonView?.workData.submissions.items.find(x=>(x.body?.stage||x.stage)==='outcome');
 const validProposal=commonView?!!row&&!row.approvalRecorded&&!row.approvedCurrent&&(row.body?.action||row.action)!=='withdraw':q?.status==='PROPOSED'&&sameIdentity(q.proposal.identity,v.identity);
 const proposalRef=commonView?row?.ref:q?.proposalRef,active=commonView?outcome?.lifecycle==='ACTIVE':a.validity==='ACTIVE';
 const validity=commonView?outcome?.lifecycle||'NONE':a.validity,currentRef=commonView?outcome?.outcomeRef:a.currentRef;
 const currentBasis=commonView?outcome?.basisState:a.basis,proposalBasis=commonView?(row?.clearance?'CURRENT':'REVIEW_REQUIRED'):q?.basis;
 decisionPanel.hidden=false;const heading=el('div',undefined,'outcome-heading');heading.append(el('h2','Cognitive Update Panel'));decisionPanel.append(heading);
 if(!validProposal)viewModes.outcome='canonical';modeControl(heading,'outcome',validProposal?proposalRef:null,validProposal);
 const proposed=viewModes.outcome==='proposal',payload=proposed?(commonView?null:q.proposal.content):active?(commonView?outcome.content:a.payload):null;
 const metadata=el('section',undefined,'decision-metadata'),values=el('dl');localize(metadata,'panelStatus','aria-label');
 const feedbackGuidance=retainedOutcome(domain);
 const retained=!proposed&&feedbackGuidance;
 for(const [name,value] of [['Target / Project',content?.name||commonView?.documentPath],['表示',proposed?'案 r'+proposalRef.revision+'（未反映）':'承認済の記録'],['Current Outcome',active?'あり':'なし'],['Authority',validity],[proposed?'案の参照基礎':'Currentの参照基礎',retained?'評価更新後／当時の周回は完了。次Outcome判断へ':(proposed?proposalBasis:currentBasis)==='CURRENT'?'最新':(proposed?proposalBasis:currentBasis)==='REVIEW_REQUIRED'?'再確認が必要':'対象なし'],['Current版',active?'r'+currentRef?.revision:'—']]){
  const pair=el('div',undefined,'metadata-pair'),data=el('dd',value);
  if(name!=='Target / Project')workflowLabel(data,value);
  pair.append(workflowLabel(el('dt'),name),data);values.append(pair);
 }
 metadata.append(values);technical(metadata,commonView?{outcomeRef:currentRef,decisionRef:outcome?.decisionRef,subjectRef:outcome?.subjectRef,displayedProposalRef:proposed?proposalRef:null,...(retained?{basisState:outcome.basisState,current:outcome.current}:{})}:{identity:v.identity,stateRef:v.stateRef,currentRef:a.currentRef,displayedProposalRef:proposed?proposalRef:null});decisionPanel.append(metadata);
 const card=el('section');card.id='decision-current';
 card.append(workflowLabel(el('h3'),proposed?'Outcome案（未確定）':active?'Current Outcome（正式）':'Current Outcomeなし'));
 const prose=(parent,p)=>outcomeProse(parent,p,content,body);
 if(payload)prose(card,payload);
 if(proposed){
  if(commonView){const value=document.createComment('Outcome本文');card.append(value);const token=generation;void commonRead(proposalRef).then(r=>{if(lastView!==commonView||generation!==token||!value.isConnected)return;let payload=r.documents?.outcome;try{payload=JSON.parse(payload);}catch{}const fragment=document.createDocumentFragment();prose(fragment,payload);value.replaceWith(fragment);}).catch(e=>{if(value.isConnected){const fragment=document.createDocumentFragment();field(fragment,'取得できません',e.message);value.replaceWith(fragment);}});proposalDetails(card,null,{ref:proposalRef,v:commonView});commonDecision(card,proposalRef,commonView,'承認の確認…');}
  else{proposalDetails(card,q);if(q.basis==='CURRENT')invoke(card,'承認の確認…','outcome',proposalRef);else card.append(el('p','案の参照基礎を再確認してください。承認できません。'));}
 }
 else if(active){if(commonView){for(const [action,label] of [['reaffirm','Outcomeを再確認…'],['cancel','Outcomeを取り消す…']]){const b=workflowLabel(el('button'),label);b.disabled=action==='reaffirm'&&outcome.contentState!=='structured';b.onclick=async()=>{b.disabled=true;try{await window.kmadProject.outcomeLifecycle(action,currentRef);}finally{await load();}};card.append(b);}}else{invoke(card,'Outcomeを再確認…','reaffirm');invoke(card,'Outcomeを取り消す…','cancelOutcome');}}
 else if(validity==='CANCELLED'){card.append(localize(el('p',undefined),'outcomeCancelled'));if(commonView?outcome.content:a.payload){const history=el('details',undefined,'decision-cancelled');history.append(localize(el('summary',undefined),'cancelledOutcome'));prose(history,commonView?outcome.content:a.payload);card.append(history);}}
 const cards=el('div',undefined,'decision-cards');cards.append(card);decisionPanel.append(cards);
 // The list row has no proposal diagnostics. Keep the ordinary Outcome reasons.
 const reasons=commonView?(proposed&&feedbackGuidance?[]:outcome?.reasons||[]):v.issues;
 for(const issue of reasons)decisionPanel.append(el('p',issue));
 if(commonView)commonHistory(metadata.querySelector('.decision-technical'),commonView,{stage:'outcome'});
}
let savedFocus=null,executionScroll=null;
function invalidateDisplay(mode='discard'){
 if(mode==='retain'&&lastView?.workData?.presentation&&lastView.ok){
  if(!loading)rememberPosition();
  generation++;loading=true;previousDisplay=true;
  for(const button of main.querySelectorAll('[data-decision-action],[data-governed-decision]'))button.disabled=true;
  save.disabled=true;
  return;
 }
 previousDisplay=false;limitedButton.hidden=true;limitedCandidate=null;
 decisionSaved=false;decisionFeedback.hidden=true;clearCompletionReceipt();

 if(!loading){rememberPosition();const n=document.activeElement;savedFocus={id:n?.id,action:n?.dataset?.decisionAction,ref:n?.dataset?.proposalRef};}
 if(!loading&&executionSelection)executionScroll={state:executionSelection,outer:executionView.scrollTop,inner:executionView.querySelector('.exec-content')?.scrollTop};
 generation++;loading=true;refresh.disabled=false;localize(labels,'roleStageNotCurrent');
 clearView(tabbed);
 if(tabbed){
  for(const [key,x] of Object.entries(views)){
   if(key==='execution'&&x.querySelector('.exec-cards')){
    const phase=x.querySelector('.exec-phase strong');if(phase)localize(phase,'reloadCurrentStage');
    for(const status of x.querySelectorAll('.exec-status')){localize(status,'roleStageNotCurrent');status.className='exec-status warning';}
    for(const button of x.querySelectorAll('button'))button.disabled=true;
    x.querySelector('.exec-content')?.replaceChildren(localize(el('p'),'refreshCurrentValues'));
    x.querySelector('.progress-board')?.remove();
   }else x.replaceChildren(localize(el('p'),'refreshCurrentValues'));
  }
  showTab();
 }
}
const previewRecoveryPending=new Set();
const refreshFlow=refreshScheduler({
 read:()=>window.kmadProject.view(),check:expected=>window.kmadProject.currentnessCheck({expected}),
 visible:()=>document.visibilityState!=='hidden',invalidate:invalidateDisplay,
 apply:v=>{loading=false;previousDisplay=false;limitedButton.hidden=true;limitedCandidate=null;
  if(previewRecoveryPending.size)return;
  const retained=lastView&&projectIdentity(lastView)===projectIdentity(v);
  render(v);
  if(decisionSaved&&retained&&v.progressCurrent!==false){announceDecision('done');decisionSaved=false;}
  requestAnimationFrame(()=>{
  if(loading)return;
  if(executionScroll?.state===executionSelection){
   executionView.scrollTop=executionScroll.outer;
   const content=executionView.querySelector('.exec-content');if(content&&executionScroll.inner!==undefined)content.scrollTop=executionScroll.inner;
  }
  executionScroll=null;restorePosition();
  const target=savedFocus?.id?document.getElementById(savedFocus.id):null;
  if(target&&!target.closest('[hidden]'))target.focus({preventScroll:true});
 });},
 state:s=>{
  showActivity(s.phase);
  localize(freshness,language=>{
   const en=language==='en',checked=s.lastFull||displayText(language,'incomplete'),version=s.lastCheck||displayText(language,'incomplete');
   const error=s.error===displayText('ja','projectLoadTimeout')?displayText(language,'projectLoadTimeout'):s.error;
   const phases=en?{transition:'Switching project',reading:'Loading',checking:'Checking revision',error:'Load failed / current status unverified: '+error}
    :{transition:'切替中',reading:'取得中',checking:'版確認中',error:'取得失敗／現在未確認：'+error};
   phases.available=en?'New information is available. Select Refresh.':'新しい情報があります。［更新］を選んでください。';
   return [phases[s.phase],previousDisplay?(en?'Showing the previous read':'前回取得の表示'):'',(en?'Last loaded: ':'最終取得確認：')+checked,(en?'Revision checked: ':'版確認：')+version].filter(Boolean).join(' / ');
  });
  if(s.phase==='error'||s.phase==='idle'||s.phase==='available'){
   loading=previousDisplay;refresh.disabled=false;
   limitedButton.hidden=!(s.phase==='error'&&previousDisplay&&limitedCandidate);
  }
  if(s.phase==='transition')refresh.disabled=false;
 }
});
function load(){return refreshFlow.request(true,true);}
window.addEventListener('focus',()=>{if(!lastView?.review)void refreshFlow.request(false);});
document.addEventListener('visibilitychange',()=>{if(document.hidden)refreshFlow.hidden();else if(!lastView?.review)void refreshFlow.request(false);});
window.addEventListener('pagehide',()=>refreshFlow.close());

const planSections={plan:'本文',acceptanceCriteria:'AC',testPlan:'試験',structure:'構造',related:'関連資料'};
let executionSelection=null,fixPending=false,completionPending=false;
function executionButton(label,id,handler){
 const button=workflowLabel(el('button'),label);button.type='button';button.id='exec-'+id;
 if(handler)button.onclick=handler;else button.disabled=true;
 return button;
}
function executionCard(card,label){
 const heading=el('div',undefined,'exec-heading'),switches=el('div'),rows=el('div',undefined,'exec-rows');
 heading.append(el('h3',label),switches);card.append(heading,rows);return {switches,rows};
}
function executionRow(button,status,current=false){
 const row=el('div',undefined,'exec-row');row.append(button,workflowLabel(el('span',undefined,'exec-status '+(status.text==='FAIL'?'failure':status.tone)),status.text));
 if(current){row.classList.add('is-current');row.setAttribute('aria-current','step');}return row;
}
function renderExecution(v){
 executionView.replaceChildren();
 const renderedGeneration=generation;
 const common=!!v.workData,stages=v.workData?.presentation?.stages||{},d=v.executionData||{};
 const phases=common?Object.fromEntries(['plan','design','implementation','completion'].map(k=>[k,deriveCommonPhase(stages[k],k)])):null;
 const cp=phases?.completion,pp=phases?.plan;
 const completionPhase=common?{stage:({body:'actual',check:'bcheck'})[cp.currentPart]||cp.currentPart,text:cp.text,rows:Object.fromEntries(Object.entries(completionLabels).map(([k])=>[k,{...cp.rows[({actual:'body',bcheck:'check'})[k]||k],current:cp.currentPart===(({actual:'body',bcheck:'check'})[k]||k)}]))}:deriveCompletionPhase(v);
 if(common){const value=stages.completion,row=completionPhase.rows.actual;row.text=value?.availability==='unavailable'?'取得不能・再取得':cp.retainedCompletion||value?.proposalCurrent?'受理済み':value?.parentCurrent?'成果確認の提出待ち':'Waiting（Implementation受理）';
  if(value?.availability==='available'&&!value.proposalRef){for(const [k,text] of [['bcheck',value.parentCurrent?'Waiting（未提出）':'Waiting（Actual待ち）'],['review','Waiting（B-check待ち）'],['decision','Waiting（SC待ち）']])completionPhase.rows[k].text=text;}
  if(completionPhase.rows.review.text==='統合レビューPASS')completionPhase.rows.review.text='PASS';
  if(cp.complete)completionPhase.rows.decision.text='最終Completion確定済み';else if(cp.canDecide)completionPhase.rows.decision.text=value.operatorChecks?.length?'Waiting（本人確認・COMPLETE判断）':'Waiting（COMPLETE判断）';
 }
 const phase=common?{draft:!!stages.plan?.proposalRef&&!stages.plan.withdrawn&&!pp.headApproved,fixed:!!stages.plan?.decisionRef,subjectRef:stages.plan?.proposalRef,eligible:pp.canDecide,stage:pp.currentPart==='body'?'plan':pp.currentPart,text:pp.text,rows:{plan:pp.rows.body,check:pp.rows.check,review:pp.rows.review,decision:pp.rows.decision}}:derivePlanPhase(d),project=projectIdentity(v);
 const head=(common?stages.plan?.proposalRef:d.proposalRef)?.digest,fixed=(common?stages.plan?.decisionRef:d.fixedRef)?.digest;
 const preferred=phase.draft?'proposal':phase.fixed?'fixed':null;
 let state=executionSelection;
 if(!state||state.project!==project){
  state=executionSelection={project,mode:preferred,stage:'plan',section:'plan',scroll:0};
 }else if((fixed && fixed!==state.fixed)||(head && head!==state.head)||
          !(state.mode==='proposal'?phase.draft:state.mode==='fixed'&&phase.fixed)){
  state.mode=fixed && fixed!==state.fixed?'fixed':preferred;state.scroll=0;
 }
 Object.assign(state,{head,fixed});
 const completionContext=JSON.stringify([project,common?stages.completion?.outcomeRef:v.executionData?.planExpected?.outcomeRef,common?stages.completion?.roundId:v.completionData?.roundId||v.implementationData?.roundId,common?stages.completion?.proposalRef:null]);
 if(state.completionContext!==completionContext){
  state.completionContext=completionContext;state.completionStage=completionPhase.stage||(v.completionData?.completedCurrent?'decision':'actual');
 }
 const current=()=>lastView===v&&executionSelection===state&&renderedGeneration===generation&&!loading;

 const approved=state.mode==='fixed',ref=common?(approved?stages.plan?.adoptedSubjectRef:stages.plan?.proposalRef):approved?d.fixed?.content.request.proposalRef:d.proposalRef;
 const retainedPlan=approved&&pp?.retainedCompletion===true;
 const record=approved?d.fixed?.content.proposal:d.proposal;
 const req=approved?d.fixed?.content.request:d.request;
 const check=approved?req?.aCheck?.content:d.headCheck?.record;
 const evaluation=approved?d.fixed?.content.evaluation:d.headEvaluation?.record;
 const version=ref?(approved?'承認済':'案')+' r'+ref.revision:'版なし';
 function select(update,id){
  if(loading||fixPending||renderedGeneration!==generation)return;
  Object.assign(state,update,{scroll:0});renderExecution(v);
  document.getElementById('exec-'+id)?.focus({preventScroll:true});
 }
 const lane=common?Object.keys(phases).find(k=>!phases[k].complete)||'completion':completionLane(v);
 const banner=el('div',undefined,'exec-phase');banner.setAttribute('aria-live','polite');
 const phaseName={plan:'Plan',design:'Design',implementation:'Implementation',completion:'Completion'};
 const status=localize(el('strong'),language=>{
  const label=value=>workflowText(language,value);
  const workingVersion=phase.subjectRef?' / '+label((phase.draft?'案':'承認済')+' r'+phase.subjectRef.revision):'';
  if(lane==='unknown')return label('現在工程を確認できません・再取得');
  if(lane==='plan')return 'Plan — '+label(stageLabels[phase.stage]||'現在の工程')+' · '+label(phase.text)+workingVersion;
  if(common)return phaseName[lane]+' — '+label(phases[lane].text);
  return 'Completion — '+(completionLabels[completionPhase.stage]||'COMPLETE')+' · '+label(completionPhase.text);
 });
 banner.append(el('small','CURRENT PHASE'),status,
               el('span',title.textContent+(d.planExpected?.outcomeRef?' / Outcome r'+d.planExpected.outcomeRef.revision:'')+(v.completionData?.roundId?' / round '+v.completionData.roundId:'')));
 const cards=el('div',undefined,'exec-cards'),left=el('section'),right=el('section');
 function heading(card,label,completion){
  const {switches}=executionCard(card,label);
  if(completion){switches.append(localize(el('span',undefined),'currentTarget'));return;}
  for(const [mode,name,enabled] of [['fixed','承認済',phase.fixed],['proposal','案',phase.draft]]){
   const id=(completion?'completion-':'mode-')+mode;
   const btn=executionButton(name,id,!completion&&enabled?()=>select({mode,stage:state.stage==='completion'?'plan':state.stage},id):null);
   btn.setAttribute('aria-pressed',String(!completion && enabled && mode===state.mode));switches.append(btn);
  }
 }
 heading(left,'Plan',false);heading(right,'Completion',true);
 const planRows=left.querySelector('.exec-rows'),completionRows=right.querySelector('.exec-rows');
 for(const [key,label] of Object.entries(stageLabels)){
  const id='stage-'+key;
  const btn=executionButton(label,id,()=>select({stage:key},id));btn.setAttribute('aria-pressed',String(key===state.stage));
  let status=phase.rows[key];
  if(approved&&!common)status={text:key==='plan'?'承認済 r'+ref.revision:key==='decision'?(d.fixedCurrent?'FIXED':'NON_CURRENT'):key==='check'?(check?.content?.verdict||'記録なし'):(evaluation?.content?.ruleResults?.length===5 && evaluation.content.ruleResults.every(r=>r.verdict==='PASS')?'PASS（FIX時）':'要確認'),
                      tone:d.fixedCurrent?'done':'warning'};
  if(approved&&common)status={text:key==='plan'?'承認済 r'+ref.revision:key==='decision'?(retainedPlan?'FIXED（完了時）':stages.plan.current===true?'FIXED':stages.plan.current===false?'NON_CURRENT':'取得不能・再取得'):'採用時の記録',tone:retainedPlan?(['check','review'].includes(key)?'waiting':'done'):stages.plan.current?'done':'warning'};
  if(common&&key==='decision'&&pp.historyNote)status={...status,tone:pp.rows.decision.tone};
  const row=executionRow(btn,status);
  if(common&&approved&&['check','review'].includes(key)){
   void (async()=>{
    let text='当時の記録なし',verdict;
    try{
     const decision=(await commonRead(stages.plan.decisionRef,'snapshot')).record;
     if(retainedPlan&&(!sameRef(decision.ref,stages.plan.decisionRef)||!sameRef(decision.body.subjectRef,ref)))throw Error('Plan snapshot mismatch');
     for(const er of decision.body.evaluationRefs||[]){
      const evaluation=(await commonRead(er,'snapshot')).record;
      if(retainedPlan&&(!sameRef(evaluation.ref,er)||!sameRef(evaluation.body.subjectRef,ref)))throw Error('Plan evaluation snapshot mismatch');
      if(evaluation.body.evaluationKind===(key==='check'?'a-check':'independent-review')){
       verdict=evaluation.body.verdict;text=verdict+(key==='review'?'（FIX時）':'');
      }
     }
    }catch(e){text='当時の記録を取得できません';verdict=undefined;}
    if(!current()||!row.isConnected)return;
    const cell=row.querySelector('.exec-status');workflowLabel(cell,text);
    if(retainedPlan)cell.className='exec-status '+(verdict==='PASS'?'done':verdict==='FAIL'?'failure':'warning');
   })();
  }
  if(key==='decision'&&!approved && phase.eligible && phase.draft && v.progressCurrent!==false){
   const again=!common&&sameRef(ref,d.fixed?.content?.request?.proposalRef);
   if(common){commonDecision(row,ref,v,'FIXを確認…',current);}
   else{
   const action=executionButton(again?'この版の再FIXを確認…':'FIXを確認…','fix',async()=>{
   if(loading||fixPending||state.mode!=='proposal'||executionSelection!==state||!action.isConnected)return;
    fixPending=true;action.disabled=true;
    try{await window.kmadProject.plan(ref);}finally{fixPending=false;await refreshFlow.request(false);}
   });action.disabled=fixPending;row.append(action);
   }
  }
  if(lane==='plan'&&phase.stage===key){row.classList.add('is-current');row.setAttribute('aria-current','step');}
  planRows.append(row);
 }
 for(const [key,label] of Object.entries(completionLabels)){
  const id='completion-'+key;
  const btn=executionButton(label,id,()=>select({stage:'completion',completionStage:key},id));
  btn.setAttribute('aria-pressed',String(state.stage==='completion'&&state.completionStage===key));
  const row=executionRow(btn,completionPhase.rows[key]);
  if(lane==='completion'&&completionPhase.rows[key].current){row.classList.add('is-current');row.setAttribute('aria-current','step');}
  completionRows.append(row);
 }
 if(!common&&!v.executionData)left.append(el('p','PLAN取得不可：'+(v.executionError?.code||'更新してください')));
 if(common)for(const [box,key,stage] of [[left,'plan',pp],[right,'completion',cp]]){
  if(stage.historyNote)box.append(localize(el('p',undefined,'exec-status '+stage.rows.decision.tone),language=>approvalNotes(stages[key],key,language)));
 }
 cards.append(left,right);
 const pane=el('section',undefined,'exec-pane'),scrollArea=el('div',undefined,'exec-content');
 scrollArea.id='exec-content';scrollArea.tabIndex=0;
 const sectionTitle=state.stage==='completion'?'Completion':stageLabels[state.stage];
 pane.append(workflowLabel(el('h3'),state.stage==='completion'?'Completion ／ '+completionLabels[state.completionStage]:version+' ／ '+sectionTitle));
 if(state.stage==='completion'){
  if(common){const target={stage:'completion',part:({actual:'body',bcheck:'check'})[state.completionStage]||state.completionStage,mode:phases.completion.headApproved?'fixed':'proposal',section:'plan'};void commonPane(scrollArea,v,target,()=>current()&&scrollArea.isConnected);}
  else{
  const c=v.completionData;
  if(!c){scrollArea.append(el('p',v.completionError?'Completionを確認できません。再読してください。':'Implementationで対象roundを選択してください。'));}
  else{
   const key=state.completionStage,stage=c.presentation?.stages?.[key];
   completionProse(scrollArea,'現在の状態',completionPhase.rows[key].text);
   completionProse(scrollArea,'次の担当・操作',c.nextAction);
   if(c.problem)completionProse(scrollArea,'確認事項',{code:c.problem,reason:c.problemMessage});
   if(stage?.issues?.length)completionProse(scrollArea,'この欄の確認事項',stage.issues);
   const detailsCurrent=()=>current()&&scrollArea.isConnected&&state.stage==='completion'&&state.completionStage===key;
   const raw=(parent,record)=>{const more=el('details');more.append(el('summary','原記録（補助）'));field(more,'全文',record);parent.append(more);};
   function showRecord(parent,record){
    completionProse(parent,'記録者・日時・参照',{writer:record.writer,at:record.at,id:record.id,revision:record.revision});
    const content=record.content;
    if(key==='actual'){
     for(const name of ['actual','executedTests','coverage','limits','limitations','implementation','sourceRefs'])if(name in content)completionProse(parent,name,content[name]);
     // Preserve additional claim fields as readable prose, not hidden raw JSON.
     for(const [name,value] of Object.entries(content))if(!['actual','executedTests','coverage','limits','limitations','implementation','sourceRefs'].includes(name))completionProse(parent,name,value);
    }else if(key==='bcheck'){
     for(const name of ['summary','verdict','acChecks','findings','priorDispositions','limitations','criticalCandidates','subject'])completionProse(parent,name,content[name]);
    }else if(key==='review'){
     const rules=c.presentation?.ruleSet;
     if(rules)completionProse(parent,'適用する5 Rulesの原文',rules.rules);
     else completionProse(parent,'適用原文','対象Rule Setを確認できません。同梱原文をこの評価の原文として表示しません。');
     for(const [name,value] of Object.entries(content.response||{}))completionProse(parent,name,value);
     completionProse(parent,'対象と参照',{bcheckRef:content.bcheckRef,subjectDigest:content.subjectDigest,requestDigest:content.requestDigest});
    }else completionProse(parent,'決定記録',content);
    const refs=observationRefs(record);
    if(refs.length)evidencePanel(parent,window.kmadProject,v.expected,refs);
    raw(parent,record);
   }
   if(key==='actual'){
    if(c.subject){
     const body=el('div');body.append(el('p','受理済みActualを取得中…'));scrollArea.append(body);
     void (async()=>{try{
      await Promise.resolve(); // The new pane must be attached before checking its binding.
      const record=await resolveCompletionRecord(window.kmadProject,v,'implementation',c.subject.implementationClaimRef,detailsCurrent);
      if(!record)return;body.replaceChildren();showRecord(body,record);
      for(const [name,ref] of [['独立Implementation評価',c.subject.implementationEvaluationRef],['admission（当時の受理）',c.subject.implementationAdmissionRef],['approval（当時の受理・最終Completionとは別）',c.subject.implementationApprovalRef]]){
       const detail=el('details');detail.append(el('summary',name));completionProse(detail,'参照',ref);
       let fetched=false;detail.addEventListener('toggle',async()=>{if(!detail.open||fetched||!detailsCurrent())return;fetched=true;
        try{const r=await resolveCompletionRecord(window.kmadProject,v,'implementation',ref,detailsCurrent);if(r){completionProse(detail,'内容',r);raw(detail,r);}}
        catch(e){fetched=false;if(detailsCurrent())completionProse(detail,'取得失敗',e.message);}
       });body.append(detail);
      }
     }catch(e){if(detailsCurrent()){body.replaceChildren();completionProse(body,'取得失敗・再取得してください',e.message);}}})();
    }else completionProse(scrollArea,'Actual','現在利用できる受理済みActualを確認できません。Implementationの受理記録・履歴を確認してください。');
   }else if(key==='bcheck'&&c.bcheck)showRecord(scrollArea,c.bcheck);
   else if(key==='review'&&c.evaluation)showRecord(scrollArea,c.evaluation);
   else if(key==='decision'){
    completionProse(scrollArea,'今回の対象',c.subject);
    completionProse(scrollArea,'達成内容',c.bcheck?.content.summary);
    completionProse(scrollArea,'独立評価',c.evaluation?.content.response.review?.report??c.evaluation?.content.response.summary);
    completionProse(scrollArea,'重要な制約',c.bcheck?.content.limitations||'');
    if(c.approvalDetails?.pendingOperatorTests?.length)completionProse(scrollArea,'本人の試用',c.approvalDetails.operatorCheck);
    completionProse(scrollArea,'決定の意味','この対象版を最終完了とします。保存後に取り消す操作はありません。');
    if(c.decision){completionProse(scrollArea,c.completedCurrent?'現在の決定':'過去の決定（現在の完了ではありません）',c.decision);}
    const action=executionButton('COMPLETEを確認する','complete-confirm',async()=>{
     if(!detailsCurrent()||completionPending||!c.ready||!completionBindingCurrent(v))return;
     completionPending=true;action.disabled=true;
     try{await window.kmadProject.completion({roundId:c.roundId,bcheckRef:c.bcheckRef,evaluationRef:c.evaluationRef,previewDigest:c.previewDigest});}
     finally{completionPending=false;await refreshFlow.request(false);}
    });action.disabled=completionPending||loading||!c.ready||!completionBindingCurrent(v);scrollArea.append(action);
    if(action.disabled)completionProse(scrollArea,'決定できない理由',c.completedCurrent?'同じ対象は決定済みです':c.problemMessage||c.nextAction||'現在の対象と前提を確認してください');
   }
   const history=el('details');history.append(el('summary','Completion履歴'));
   let cursor=null;
   const historyButton=executionButton('履歴を読む','completion-history',async()=>{
    const result=await window.kmadProject.progressHistory({expected:v.expected,authorization:v.authorization,stage:'completion',roundId:c.roundId,cursor});
    if(!detailsCurrent())return;
    if(!result.ok){field(history,'取得失敗',result.error);return;}
    for(const ref of result.completionData.refs){
     const part=el('section');field(part,'参照',ref);
     const readButton=executionButton('内容を読む','completion-record-'+ref.id+'-'+ref.revision,async()=>{
      readButton.disabled=true;
      try{const record=await resolveCompletionRecord(window.kmadProject,v,'completion',ref,detailsCurrent);
       if(record){completionProse(part,'履歴／現在の判定ではありません',record);raw(part,record);}}
      catch(e){if(detailsCurrent()){completionProse(part,'取得失敗',e.message);readButton.disabled=false;}}
     });part.append(readButton);history.append(part);
    }
    cursor=result.completionData.nextCursor;historyButton.disabled=cursor===null;historyButton.textContent='次の履歴を読む';
   });history.append(historyButton);scrollArea.append(history);
  }
 }
 }
 else if(!state.mode||(!common&&!record)){scrollArea.append(el('p',phase.text));}
 else if(state.stage==='plan'){
  const tabs=el('div',undefined,'exec-tabs');tabs.setAttribute('role','tablist');localize(tabs,'planDetails','aria-label');
  const keys=Object.keys(planSections);
  for(const [i,k] of keys.entries()){
   const id='tab-'+k,selected=k===state.section,btn=executionButton(planSections[k],id,()=>select({section:k},id));
   btn.setAttribute('role','tab');btn.setAttribute('aria-selected',String(selected));btn.setAttribute('aria-controls',scrollArea.id);btn.tabIndex=selected?0:-1;
   btn.onkeydown=e=>{const next={ArrowLeft:(i+keys.length-1)%keys.length,ArrowRight:(i+1)%keys.length,Home:0,End:keys.length-1}[e.key];if(next!==undefined){e.preventDefault();select({section:keys[next]},'tab-'+keys[next]);}};
   tabs.append(btn);
  }
  pane.append(tabs);scrollArea.setAttribute('role','tabpanel');scrollArea.setAttribute('aria-labelledby','exec-tab-'+state.section);
  if(common){void commonPane(scrollArea,v,{...state,stage:'plan',part:'body'},()=>current()&&scrollArea.isConnected);}
  else if(state.section==='related'){
   field(scrollArea,'対象版',ref);field(scrollArea,'根拠',record.content.payload.sourceRefs??record.content.payload.evidenceRefs);
   field(scrollArea,'戦略所見と処置',approved?req.reviewScope:d.feedback);
   if(!approved)field(scrollArea,'評価履歴（参照と判断）',d.evaluations);
  }else if(state.section==='structure'){
   const structure=record.content.payload.structure,table=el('table'),head=el('tr');
   for(const label of ['担当・処理','入力 → 出力','必要性','AC / TP'])head.append(el('th',label));
   table.append(head);
   for(const a of structure.actions){
    const row=el('tr');
    for(const value of (structure.contractVersion===5?[a.actor+' ／ '+a.work,a.effect,a.failure?.recovery||'',a.acIds.join(', ')]:[a.actorRef+' ／ '+a.transformation,(a.inputRefs||[]).join(', ')+' → '+(a.outputRefs||[]).join(', '),a.necessity,(a.acRefs||[]).join(', ')+' / '+(a.tpRefs||[]).join(', ')]))row.append(el('td',value));
    table.append(row);
   }
   scrollArea.append(table);
   field(scrollArea,'構造契約',structure.contractVersion===5?'v5':'履歴専用 — 新しいPlanへ改訂が必要');
   const projection=approved?req:d.structureView;
   if(projection){
    verificationView(scrollArea,projection.verificationConditions);
    assuranceView(scrollArea,projection.assuranceConsumers);
    if(structure.contractVersion===5)reviewedEvaluationView(scrollArea,approved?d.fixed.content.evaluation.content:d.reviewedEvaluation);
    field(scrollArea,'仕事と検証の対応',projection.derivedRelations);
    field(scrollArea,'Rule別の照合対象',projection.ruleViews);
    field(scrollArea,'重要な未確認',projection.unresolved);
    if(projection.diagnostic)field(scrollArea,'構造診断',projection.diagnostic);
    if(projection.knownRelations)field(scrollArea,'旧依存（required順序を推定しません）',projection.knownRelations);
   }
   field(scrollArea,'構造の全記録',structure);
  }else field(scrollArea,planSections[state.section],record.content.payload[state.section]);
 }else if(common){void commonPane(scrollArea,v,{...state,stage:'plan',part:state.stage},()=>current()&&scrollArea.isConnected);
 }else if(state.stage==='check'){
  if(check){field(scrollArea,'作者の判定',check.content.verdict);field(scrollArea,'理由',check.content.reason);
   field(scrollArea,'限界',check.content.limitations);field(scrollArea,'記録時刻・対象・参照',{at:check.at,subject:check.subject,ref:approved?req.aCheck.ref:d.headCheck.ref});}
  else field(scrollArea,'作者のA-check',approved?'この版には記録がありません':d.headCheck===null?'この版は未実施':'取得できません');
 }else if(state.stage==='review'){
  field(scrollArea,'独立評価',approved?'FIX時の評価':phase.rows.review.text);
  const rules=req?.ruleSet||d.ruleSet;
  for(const rule of rules.rules){
   const result=evaluation?.content.ruleResults.find(r=>r.ruleId===rule.id);
   const part=el('section');part.append(el('h3',rule.id+' ／ '+(result?.verdict||'未確認')),el('p',rule.definition));
   if(result){
    field(part,'判断理由',result.reason);
    for(const [label,value] of planObservationRows(result.observations,req))field(part,label,value);
    field(part,'反例・未確認',result.counterexamples+'\n'+result.unknowns);
   }
   scrollArea.append(part);
  }
  if(evaluation){
   const more=el('details');more.append(el('summary','評価・規範・観測の全記録'));
   field(more,'評価記録',evaluation);field(more,'適用規範',rules);field(more,'評価対象の根拠',req?.evidence);
   scrollArea.append(more);
   if(evaluation.content.structureAssessment)field(scrollArea,'本文忠実性・未capture義務',evaluation.content.structureAssessment);
   if(evaluation.content.evidenceAssessment)field(scrollArea,'根拠判断',evaluation.content.evidenceAssessment);
   if(evaluation.content.lineageAssessment)field(scrollArea,'独立性判断',evaluation.content.lineageAssessment);
  }
  else if(!approved)field(scrollArea,'過去の評価（現在の判定には使いません）',d.evaluations);
  if(!approved)field(scrollArea,'現行clearance',d.clearance);
 }else{
  field(scrollArea,'決定',approved?d.fixed.content.decision:phase.eligible?'本人判断待ち':'未確定');
  field(scrollArea,'対象',ref);
  if(approved)field(scrollArea,'決定記録',{ref:d.fixedRef,at:d.fixed.at,writer:d.fixed.writer,evaluation:d.fixed.content.request.requestDigest,fixedCurrent:d.fixedCurrent});
 }
 if(!common&&state.stage!=='completion'){
  if(approved && d.fixedIssue)field(scrollArea,'正式基礎の再確認',d.fixedIssue);
  if(!approved && d.issues?.length)field(scrollArea,'FIX前に必要な確認',d.issues);
  for(const issue of d.attributionIssues||[]){if(!approved||issue.affectsFixed)field(scrollArea,'帰属の確認事項 '+issue.issueRef,{対象:issue.target?((issue.name||'名称未確認')+' / '+issue.target):'対象不明（全評価担当に適用）',理由:issue.reason,発生元:issue.origin,処置候補:issue.candidate});}
 }
 pane.append(scrollArea);executionView.append(banner,cards);
 if(state.stage==='completion')executionView.append(pane);
 const completionAction=common&&(state.stage==='completion'||stages.implementation?.proposalRef||stages.completion?.proposalRef)
  ?el('section',undefined,'completion-action'):null;
 let completionRequest=0;
 async function renderCurrentCompletion(refresh=false){
  if(!completionAction?.isConnected||!current())return;
  const request=++completionRequest;
  const active=()=>current()&&completionAction.isConnected&&request===completionRequest;
  completionAction.replaceChildren(localize(el('h3',undefined),'currentCompletion'));
  if(refresh)completionAction.append(localize(el('p',undefined),'completionTargetLoading'));
  try{
   const live=refresh?await window.kmadProject.view():v;
   if(!active())return;
   const keys=['sessionId','routingEpoch','documentId','workspaceId','projectId'];
   if(!live?.ok||keys.some(k=>live.expected?.[k]!==v.expected?.[k]))throw Error('対象を再取得してください。');
   const completion=live.workData?.presentation?.stages?.completion;
   const phase=deriveCommonPhase(completion,'completion');
   completionAction.replaceChildren(localize(el('h3',undefined),'currentCompletion'));
   const ref=completion?.proposalRef;
   if(!ref||phase.retainedCompletion||phase.complete){
    completionAction.append(workflowLabel(el('p'),phase.text),workflowLabel(el('p'),phase.rows[phase.currentPart].note));
    for(const issue of completion?.issues||[])completionAction.append(localize(el('p'),language=>localizedIssue(language,issue).title));
    return;
   }
   commonDecision(completionAction,ref,v,'COMPLETEを確認する',active,{showStatus:true});
  }catch(e){
   if(active())completionAction.replaceChildren(localize(el('h3'),'currentCompletion'),localize(el('p'),'reloadTarget'));
  }
 }
 if(completionAction){
  executionView.append(completionAction);
  queueMicrotask(()=>void renderCurrentCompletion());
 }
 progressBoard(executionView,window.kmadProject,v,{
  approve:async()=>{await window.kmadProject.design(v.designData.proposalRef);await refreshFlow.request(false);},
  readRecord:commonRead,
  commonDetail:(parent,selection,alive)=>commonPane(parent,v,selection,alive),
  commonHistory:(parent,stage,onPick)=>commonHistory(parent,v,{stage},onPick),
  commonDecision:(parent,stage,label,alive)=>commonDecision(parent,stages[stage]?.proposalRef,v,label,alive,{showStatus:stage==='implementation'}),
  onInvalid:()=>{void refreshFlow.request(true);},
  onSelect:()=>{if(!common||state.stage!=='completion')pane.hidden=true;},
  onRead:stage=>{if(common&&stage==='implementation')void renderCurrentCompletion(true);}
 });
 if(state.stage!=='completion'){
  executionView.append(pane);
  if(common){
   const evidence=el('details');evidence.append(localize(el('summary',undefined),'openObservationEvidence'));const links=el('div'),viewer=el('section'),history=el('div');evidence.append(links,viewer,history);pane.append(evidence);let loaded=false;
   evidence.ontoggle=async()=>{if(!evidence.open||loaded)return;loaded=true;try{
    const found=new Map();for(const [target,decisionRef] of [[ref,approved?stages.plan?.decisionRef:null],[stages.design?.proposalRef,phases.design.headApproved?stages.design?.decisionRef:null]].filter(([ref])=>ref)){
     const decision=decisionRef?(await commonRead(decisionRef,'snapshot')).record.body:null;const r=(await commonRead(decision?.subjectRef||target,decision?'snapshot':undefined)).record;for(const er of decision?.evaluationRefs||r.evaluationRefs||[]){const e=(await commonRead(er,'snapshot')).record;for(const x of [...(e.body.observationRefs||[]),...(e.body.evidenceRefs||[])])found.set(x.digest,x);}
    }
    if(!current()||!evidence.isConnected)return;
    if(!found.size)links.append(localize(el('p'),'detailNoObservations'));
    for(const x of found.values()){const b=el('button',x.id+' r'+x.revision);b.onclick=async()=>{viewer.replaceChildren();try{await commonDetail(viewer,x,v,{readOnly:true});}catch(e){if(viewer.isConnected)field(viewer,'読取失敗',e.message);}};links.append(b);}
   }catch(e){if(evidence.isConnected)field(viewer,'読取失敗',e.message);loaded=false;}};
   const more=localize(el('button'),'detailObservationHistory');more.onclick=()=>{more.disabled=true;commonHistory(history,v,{kind:'material'});};history.append(more);
  }
  if(!common&&v.expected)evidencePanel(pane,window.kmadProject,v.expected,observationRefs([record,d.request,d.fixed,v.designData]));
 }
 if(common){const auxiliary=el('details');auxiliary.open=!!state.auxOpen;auxiliary.ontoggle=()=>{if(auxiliary.isConnected)state.auxOpen=auxiliary.open;};auxiliary.append(localize(el('summary',undefined),'submissionsWorkMessages'));for(const row of v.workData.submissions.items.filter(x=>!Object.hasOwn(commonLabels,x.body?.stage||x.stage)))commonSubmission(auxiliary,row,v);commonMessagesWorks(auxiliary,v,'work',v.workData.works);commonMessagesWorks(auxiliary,v,'message',v.workData.messages);executionView.append(auxiliary);}
 scrollArea.scrollTop=state.scroll;scrollArea.onscroll=()=>{if(scrollArea.isConnected&&!loading)state.scroll=scrollArea.scrollTop;};
}
async function act(op){try{await window.kmadProject[op]();}finally{if(op!=='open')await refreshFlow.request(false);}}
window.kmadProject.onChanged(notice=>{
 if(notice?.reason==='transition-start')clearCompletionReceipt();
 void refreshFlow.notice(notice);
});


const commonLabels={'matrix-revision':'Matrix改訂',assessment:'評価',outcome:'Outcome',plan:'Plan',design:'設計',implementation:'実装',completion:'完了',feedback:'成果の反映'};
const commonText=x=>typeof x==='string'?x:JSON.stringify(x,null,2);
async function commonList(operation,query){
 let value=await window.kmadProject.workList(operation,query),text='';
 while(value.page){const p=value.page;text+=p.text;if(p.complete)return JSON.parse(text);value=await window.kmadProject.workList(operation,{...query,readPage:{offset:p.nextOffset,contentDigest:p.contentDigest}});}
 return value;
}
function matrixComparison(parent,before,after,mapping,assessment){
 const filter=el('input');filter.type='search';filter.placeholder='交点を絞り込み（キー・処置・理由）';filter.setAttribute('aria-label','改訂差分の絞り込み');parent.append(filter);
 const oldCells=activeDefinitionCount(before),newCells=activeDefinitionCount(after);
 parent.append(localize(el('p'),language=>{
  const oldCount=oldCells??displayText(language,'incomplete'),newCount=newCells??displayText(language,'incomplete');
  return language==='en'?'Active cells by Definition: before '+oldCount+' / proposed '+newCount:
   'Definitionごとの有効Cell数：変更前 '+oldCount+' / 改訂案 '+newCount;
 }));
 const changes=[];filter.oninput=()=>{const q=filter.value.toLowerCase();for(const item of changes)item.hidden=!item.dataset.search.includes(q);};
 const rows=mapping?.length?mapping:(after?.cells||[]).map(c=>({key:c.capabilityId+'×'+c.processId,assessmentAction:'new',reason:'新しい交点'}));
 for(const row of rows){
  const item=el('details');item.append(el('summary',row.key+' — '+row.assessmentAction+' — '+row.reason));
  item.dataset.search=(row.key+' '+row.assessmentAction+' '+row.reason).toLowerCase();changes.push(item);
  const old=before?.cells.find(c=>c.capabilityId+'×'+c.processId===row.key),next=after?.cells.find(c=>c.capabilityId+'×'+c.processId===row.key);
  item.append(el('h3','変更前'));if(old)detailContent(item,old,before,null);else item.append(el('p','新しい交点'));
  item.append(el('h3','変更後'));if(next)detailContent(item,next,after,null);else item.append(el('p','廃止'));
  field(item,'旧Assessment',assessment?.cells[row.key]??'NO / 存在なし');field(item,'履歴参照',row.oldRef);parent.append(item);
 }
}
function activeDefinitionCount(definition){
 if(!Array.isArray(definition?.cells))return null;
 const keys=new Set();
 for(const field of definition.cells){
  if(!field?.capabilityId||!field.processId||!['YES','NO'].includes(field.applies))return null;
  const key=field.capabilityId+'×'+field.processId;
  if(keys.has(key))return null;
  keys.add(key);
 }
 return definition.cells.filter(field=>field.applies==='YES').length;
}
async function commonRead(ref,view){
 let value=await window.kmadProject.workRead(ref,undefined,view),text='';
 while(value.page){
  const p=value.page;text+=p.text;
  if(p.complete)return JSON.parse(text);
  value=await window.kmadProject.workRead(ref,{offset:p.nextOffset,contentDigest:p.contentDigest},view);
 }
 return value;
}
function conditionReviewDetail(parent,record,{historical=false}={}){
 const eligibility=record.eligibility,review=eligibility?.conditionDefinitionReview||record.conditionDefinitionReview;
 if(!historical&&!review?.required)return;
 if(historical){
  if(!record.body?.evaluationKind)return; // Subject projection is current; use the decision-bound evaluation below.
  field(parent,'条件定義のレビュー',record.body?.conditionDefinitionReview?.verdict||textFor('detailHistoricalConditionMissing'));
  field(parent,textFor('detailApprovalContract'),textFor('detailHistoricalApprovalContract'));
  if(record.detailText?.['conditionDefinitionReview.reason']!==undefined)field(parent,'条件定義のレビュー理由',record.detailText['conditionDefinitionReview.reason']);
  return;
 }
 field(parent,'条件定義のレビュー',review.satisfied?'PASS':review.declaredVerdict===null?workflowValue('未実施'):language=>displayText(language,'detailEligibilityMissing')+' ('+review.declaredVerdict+')');
 if(eligibility)field(parent,textFor('detailCurrentQualification'),textFor(eligibility.usableForClearance?'detailEligibilityMet':'detailEligibilityMissing'));
 if(record.detailText?.['conditionDefinitionReview.reason']!==undefined)field(parent,'条件定義のレビュー理由',record.detailText['conditionDefinitionReview.reason']);
 const guidance=new Set();
 for(const issue of eligibility?.issues||review.issues||[]){
  const path=issue.path||'';
  guidance.add(path.startsWith('/conditionDefinitionReview')?'detailReviewerConditions':
   path.startsWith('/priorDisposition')?'detailReviewerPrior':
   path.startsWith('/conditions')||path.startsWith('/basis')||path.startsWith('/subjectRef')?'detailAuthorBasis':
   path.startsWith('/documents')||path.startsWith('/evidenceRefs')?'detailAuthorEvidence':
   path.startsWith('/writer')||path.startsWith('/crossInstallationDeclaration')||path.startsWith('/nonContribution')?'detailReviewerIndependence':
   path.startsWith('/rule')?'detailReviewerRules':
   path.startsWith('/observationRefs')?'detailReviewerObservations':
   path.startsWith('/conditionResults')?'detailReviewerDue':
   path.startsWith('/technical')?'detailReviewerTechnical':
   'detailReviewerScope');
 }
 for(const key of guidance)field(parent,textFor('detailNextCheck'),textFor(key));
}
function changeImpactDetail(parent,impact){
 if(!impact)return;
 const states={unanswered:['未回答','Unanswered'],'no-comparison':['比較対象なし','No comparison basis'],'no-impact':['影響なし','No impact'],impact:['影響あり','Impact identified'],unknown:['不明・未解決','Unresolved or unknown']};
 const section=el('section');
 section.append(localize(el('h3'),'changeImpact'),localize(el('pre'),language=>{
  const en=language==='en',state=states[impact.state]?.[en?1:0]||displayText(language,'incomplete');
  if(typeof impact.satisfied!=='boolean')return state+(en?' (saved assessment)':'（保存当時の回答）');
  return state+' / '+(impact.satisfied?(en?'Record and grounds verified':'記録・根拠の照合済み'):(en?'Insufficient record or grounds':'記録・根拠の照合に不足'));
 }));
 parent.append(section);
}
function decisionIssue(parent,issue){
 const block=el('section');
 block.append(localize(el('h3'),'insufficientReason'),
  localize(el('p'),language=>localizedIssue(language,issue).title));
 const source=localizedIssue('ja',issue).original;
 if(source){const raw=el('details');raw.append(localize(el('summary'),'originalReason'),original(el('pre',source)));block.append(raw);}
 parent.append(block);
}
function decisionTarget(parent,ref){
 const section=el('section');
 section.append(workflowLabel(el('h3'),'判断対象'),workflowLabel(el('pre'),'第'+ref.revision+'版'));
 parent.append(section);
}
async function approvalDetail(parent,ref,v,record){
 if(ref.kind!=='subject'||!['plan','design','implementation','completion'].includes(record.body.stage))return;
 const section=el('section',undefined,'verification-conditions'),token=generation;
 parent.append(section);
 const current=()=>lastView===v&&generation===token&&section.isConnected;
 const unavailable=textFor('detailPriorRecordUnavailable');
 let live=record;
 try{
  if(record.view==='snapshot')live=(await commonRead(ref)).record;
  if(!current())return;
  if(!sameRef(ref,live.ref)||(v.expected?.documentRevision!=null&&live.readRevision!==v.expected.documentRevision))throw Error();
 }catch{
  if(current())field(section,textFor('detailAfterApproval'),unavailable);
  return;
 }
 const notes=approvalNotes(live,record.body.stage);
 if(!notes&&!live.postApproval){section.remove();return;}
 if(notes){
  const summary=el('section');
  summary.append(localize(el('h3'),'liveRecordsAfterApproval'),localize(el('p'),language=>approvalNotes(live,record.body.stage,language)));
  section.append(summary);
 }
 const open=(box,text,target)=>{
  const button=localize(el('button'),language=>text(language)+' r'+target.revision);
  box.append(button);
  button.onclick=async()=>{
   button.disabled=true;
   const panel=el('section');box.append(panel);
   try{await commonDetail(panel,target,v,{readOnly:true});}
   catch{if(current())localize(panel,unavailable);}
  };
 };
 for(const prior of [live.priorApproval,live.priorBasis]){
  if(!prior)continue;
  technical(section,prior);
  open(section,textFor('detailEarlierApproval'),prior.subjectRef);
 }
 const a=live.postApproval;
 if(!a)return;
 const entries=el('details',undefined,'fail-entries');
 const available=a.counts&&a.state!=='unavailable';
 const container=available?entries:section;
 if(available){
  section.append(entries);
  entries.append(localize(el('summary'),'conditionFailEntries'),localize(el('p'),'conditionFailCount'));
  if(a.state!=='complete')entries.append(localize(el('strong'),'verifiedEntriesOnly'));
  approvalBreakdown(a).forEach((_,index)=>entries.append(localize(el('p'),language=>approvalBreakdown(a,language)[index])));
  if(a.conditions?.length)entries.append(localize(el('p'),'followUpCondition'));
 }
 technical(container,{subjectRef:a.subjectRef,decisionRef:a.decisionRef,evaluationRefs:a.evaluationRefs,errors:a.errors});
 for(const c of a.conditions||[]){
  const box=el('section',undefined,'verification-conditions');container.append(box);
  field(box,c.conditionId,language=>(c.beforeDue?displayText(language,'detailRecordedBeforeDue')+' · ':'')+displayText(language,'detailDue')+' '+c.due);
  technical(box,{conditionDigest:c.conditionDigest});
  field(box,textFor('detailResultAtApproval'),c.atApproval.map(r=>r.role+' '+r.result).join(', ')||textFor('detailNoEntry'));
  for(const kind of ['a-check','strategy-feedback','independent-review','b-check']){
   const e=c.latest[kind];
   field(box,language=>displayText(language,'detailLatest')+' · '+kind,e?e.result??textFor('detailNoLatestResult'):a.errors?.includes(kind)?unavailable:textFor('detailNoEvaluation'));
   if(e)technical(box,{ref:e.ref});
  }
  for(const s of c.sources){
   const item=el('details');
   const name={confirmed:'detailFailThisRevision',other:'detailOtherRevision',pending:'detailTargetUnverified'}[s.bucket];
   const target=s.bucket!=='pending'&&s.candidates?.length===1?s.candidates[0]:null;
   item.append(localize(el('summary'),language=>{
    const targetLabel=target?' · '+workflowText(language,commonLabels[target.stage])+' r'+target.subjectRef.revision:'';
    return [displayText(language,'detailReadSource'),displayText(language,name)+targetLabel,s.role,c.conditionId].join(' · ');
   }));
   const originalReason=el('div');item.append(originalReason);
   field(item,textFor('detailSource'),(s.evaluationKind||s.registeredStage)+' · '+s.field+' #'+(s.index+1));
   box.append(item);
   const reason={multiple:'detailMultipleCandidates','no-target':'detailNoCandidate',incomplete:'detailIncompleteEvidence',applicability:'detailApplicabilityUnknown'}[s.uncertain];
   if(reason)field(item,textFor('detailUncertainty'),textFor(reason));
   technical(item,s);
   for(const candidate of s.candidates)if(!sameRef(candidate.subjectRef,ref))open(item,language=>candidate.stage+' · '+displayText(language,'detailTargetRevision'),candidate.subjectRef);
   let loaded=false;
   item.ontoggle=async()=>{
    if(!item.open||loaded)return;
    loaded=true;
    let text=textFor('notRecorded');
    try{
     const original=(await commonRead(s.ref,'snapshot')).record;
     const row=(s.field==='conditionResults'?original.conditionResults:original[s.field])?.[s.index];
     if(!sameRef(s.ref,original.ref)||row?.conditionDigest!==c.conditionDigest||row?.conditionId!==c.conditionId||row.result!=='FAIL')throw Error();
     if(s.reasonPresent)text=row.reasonText??row.reason?.text??unavailable;
    }catch{text=unavailable;}
    if(current())field(originalReason,textFor('detailOriginalReason'),text);
   };
  }
 }
}
async function commonDetail(parent,ref,v,{decision=null,readOnly=false}={}){
 const snapshot=!!decision||readOnly;
 const r=await commonRead(ref,snapshot?'snapshot':undefined);if(lastView!==v||!parent.isConnected)return null;
 const record=r.record,body=record.body;
 await approvalDetail(parent,ref,v,record);
 if(lastView!==v||!parent.isConnected)return null;
 if(record.approvalRecorded)field(parent,'当時の承認',textFor('detailApprovalExists'));
 conditionReviewDetail(parent,record,{historical:snapshot});
 if(!snapshot)changeImpactDetail(parent,record.changeImpact);
 for(const [name,text] of Object.entries(r.documents||{})){
  if(name==='outcome'){let value=text;try{if(typeof value==='string')value=JSON.parse(value);}catch{}outcomeProse(parent,value,v.workData.presentation?.matrix,{assessment:v.workData.presentation?.assessment});}
  else field(parent,({ac:'成立条件',testPlan:'試験計画',actual:'実施結果',completion:'成果確認'})[name]||commonLabels[name]||name,text,'decision-prose');
 }
 if(record.displayContent!==undefined)field(parent,'本文',record.displayContent);
 if(record.answerText!==undefined)field(parent,'回答',record.answerText);
 if(body.kind==='message'||ref.kind==='message')technical(parent,{writer:body.writer,replyTo:body.replyTo,relatedRefs:body.relatedRefs});
 const evaluationRefs=decision?decision.evaluationRefs||[]:record.evaluationRefs||[];
 if(decision)parent.append(decision.evaluationMeaning?original(el('p',decision.evaluationMeaning)):localize(el('p'),'detailEvaluationMeaning'));
 for(const evaluationRef of evaluationRefs){
  const e=await commonRead(evaluationRef,snapshot?'snapshot':undefined);if(lastView!==v||!parent.isConnected)return null;
  const b=e.record.body;field(parent,language=>displayText(language,'detailEvaluation')+' '+(b.evaluationKind||'')+' / '+(b.verdict||displayText(language,'incomplete')),e.record.judgmentText);
  conditionReviewDetail(parent,e.record,{historical:snapshot});
  if(snapshot)changeImpactDetail(parent,b.changeImpact);
  commonAttribution(parent,b);
  for(const rule of e.record.ruleText||[])field(parent,rule.ruleId+' / '+rule.verdict,rule.reason);
  for(const [key,label] of [['reviewScope','確認範囲'],['limits','限界'],['nonContribution','非寄与の申告'],['priorDisposition','前段所見の処置']])if(e.record.detailText?.[key]!==undefined)field(parent,label,e.record.detailText[key]);
  reviewedEvaluationView(parent,{technical:b.technical,observationRefs:b.observationRefs,evidenceRefs:b.evidenceRefs,provenance:b.writer,subjectRef:b.subjectRef});
 }
 commonConditions(parent,record,decision);
 commonAttribution(parent,body);
 technical(parent,{ref,roundId:body.roundId,outcomeRef:body.outcomeRef,basis:body.basis,contributors:body.contributors,documents:body.documents,decisionRef:decision?decision.previousDecisionRef:record.decisionRef,requiredPriorEvaluationRef:record.requiredPriorEvaluationRef});
 return record;
}
function commonConditions(parent,record,decision){
 const rows=decision?.conditionResults||record.conditionResults||[];
 if(!(record.conditionText?.length||rows.length))return;
 const source=decision?'detailConditionAtDecision':record.view==='snapshot'?'detailConditionAtRecord':
  record.conditionResultsSource==='live-clearance-with-approved-operator-results'?'detailConditionCurrentAndApproval':'detailConditionCurrentProposal';
 field(parent,textFor('detailConditionResultsSource'),textFor(source));
 if(record.ref?.kind==='subject')field(parent,textFor('detailFormalAggregate'),textFor('detailSubsequentFindings'));
 for(const c of record.conditionText||[]){
  const box=el('section',undefined,'verification-conditions');
  field(box,language=>displayText(language,'detailConditionRequirement')+' / '+c.conditionId,c.text);
  field(box,textFor('detailConditionAssessor'),language=>{
   const missing=displayText(language,'detailUnspecified');
   return [c.assessor||missing,workflowText(language,commonLabels[c.due]||c.due)||missing,c.evidenceMode||missing].join(' / ');
  });
  field(box,language=>displayText(language,'detailConditionApplicability')+' / '+(c.applicability?.state||displayText(language,'incomplete')),
   c.applicability?.reasonText??textFor('detailNoReason'));
  field(box,textFor('detailConditionTarget'),c.scope||textFor('detailConditionScopeMissing'));
  const results=rows.filter(r=>(typeof r.result==='object'?r.result:r).conditionId===c.conditionId);
  for(const r of results){const value=typeof r.result==='object'?r.result:r;field(box,language=>displayText(language,'detailConditionResult')+' / '+(value.result||displayText(language,'incomplete')),value.reasonText??value.reason??textFor('detailNoReason'));technical(box,{conditionDigest:value.conditionDigest,matching:value.conditionDigest===c.conditionDigest,performer:r.performer,evidenceRefs:value.evidenceRefs});}
  if(!results.length)field(box,textFor('detailConditionResult'),textFor((record.pendingFuture||[]).some(x=>x===c.conditionId||x.conditionId===c.conditionId)?'detailConditionDueLater':'detailConditionNoResult'));
  technical(box,{conditionDigest:c.conditionDigest,workRef:c.workRef,sourceRef:c.sourceRef,applicabilitySource:c.applicability?.sourceRef});parent.append(box);
 }
}
function commonAttribution(parent,body){
 if(body.contributors)field(parent,'保存された寄与者',body.contributors);
 if(body.lineageUnknown)field(parent,textFor('detailLineage'),textFor('detailLineageUnknown'));
 if(body.crossInstallationDeclaration)field(parent,'設置をまたぐ非寄与の自己宣言（本人の申告）',body.crossInstallationDeclaration);
}
function keepPreviewChecks(area,v,ref,checks){
 if(!v.preview)return;
 let state=area.querySelector('.preview-recovery-retry');
 if(!state){state=el('button','','preview-recovery-retry');area.append(state);}
 state.hidden=true;
 const failed=()=>{state.hidden=false;localize(state,language=>language==='en'?
  'Recovery could not be saved. Retry before exporting or closing.':'復旧入力を保存できませんでした。取り出しや終了の前に再試行してください。');};
 const snapshot=checks.map(([c,box])=>({conditionId:c.conditionId,conditionDigest:c.conditionDigest,checked:box.checked}));
 const attempt={};
 state.previewAttempt=attempt;
 previewRecoveryPending.add(state);
 state.onclick=()=>keepPreviewChecks(area,v,ref,checks);
 void window.kmadProject.preservePreviewChecks(v.expected,ref,snapshot).then(()=>{
  if(state.previewAttempt!==attempt)return;
  previewRecoveryPending.delete(state);
  if(!v.review)void refreshFlow.request(false);
 },()=>{if(state.previewAttempt===attempt)failed();});
}
function commonDecision(parent,ref,v,label,isCurrent=()=>lastView===v&&parent.isConnected&&!loading,{showStatus=false}={}){
 const area=el('div'),button=workflowLabel(el('button'),label),checks=[];
 let record=null,limitedAt=null;button.disabled=true;button.dataset.governedDecision='';
 const sameScreen=()=>lastView===v&&parent.isConnected&&activityPhase!=='transition';
 const eligible=()=>sameScreen()&&(limitedAt===generation||isCurrent());
 const update=()=>{
  const paths=new Set(checks.map(([c])=>'/conditions/'+c.conditionId));
  button.disabled=v.preview?.active===false||!eligible()||!record||record.approvalRecorded||
   (completionReceipt?.project===projectIdentity(v)&&sameRef(completionReceipt.subjectRef,ref))||
   record.body.action==='withdraw'||(record.issues||[]).some(x=>!paths.has(x.path))||checks.some(([,box])=>!box.checked);
 };
 const showRecord=recordValue=>{
  record=recordValue;area.replaceChildren();checks.length=0;
  if(showStatus||limitedAt!==null){
   decisionTarget(area,ref);
   changeImpactDetail(area,record.changeImpact);
   for(const issue of record.issues||[])decisionIssue(area,issue);
  }
  if(v.preview?.active!==false)for(const c of record.operatorChecks||[]){
   const condition=record.body.conditions.find(x=>x.conditionId===c.conditionId&&x.conditionDigest===c.conditionDigest);
   if(!condition)throw Error('INVALID_CONFIRMATION_CHECK');
   const label=el('label'),box=el('input');box.type='checkbox';const requirement=el('span',commonText(c.requirement));
   requirement.dataset.displayOriginal='';label.append(box,localize(el('span'),condition.evidenceMode==='operator-use'?'operatorUseCheck':'operatorRequirementCheck'),requirement);
   area.append(label);checks.push([c,box,condition.evidenceMode]);
   box.onchange=()=>{update();keepPreviewChecks(area,v,ref,checks);};
  }
  update();
 };
 parent.append(area,button);
 if(v.expected&&v.authorization&&v.preview?.active!==false)limitedCandidate=async()=>{
  if(!sameScreen())return;
  announceDecision('checking');
  const requested=generation;
  limitedAt=null;button.disabled=true;
  try{
   const snapshot=(await commonRead(ref,'snapshot')).record;
   const {preview}=await window.kmadProject.workEligibility(v.expected,v.authorization,ref);
   if(!sameScreen()||generation!==requested||!sameRef(snapshot.ref,ref)||!sameRef(preview.subjectRef,ref))return;
   limitedAt=generation;decisionFeedback.hidden=true;
   showRecord({...snapshot,issues:preview.issues,operatorChecks:preview.operatorChecks,changeImpact:preview.changeImpact});
  }catch(e){
   if(!sameScreen()||generation!==requested)return;
   decisionFeedback.hidden=true;
   if(/AUTHORIZATION_STALE|ROUTE_STALE/.test(e.message)){invalidateDisplay('discard');return;}
   field(area,'現在の承認対象を確認できません',e.message);limitedButton.hidden=false;
  }
 };
 void commonRead(ref).then(r=>{if(isCurrent())showRecord(r.record);}).catch(e=>{
  if(isCurrent()){field(area,'取得できません',e.message);limitedButton.hidden=!limitedCandidate;}
 });
 button.onclick=async()=>{
  if(button.disabled||!eligible())return;
  button.disabled=true;announceDecision('checking');
  try{
   const saved=await window.kmadProject.workDecision(ref,checks.map(([c,,mode])=>({
    conditionId:c.conditionId,conditionDigest:c.conditionDigest,result:'PASS',
    reason:{text:mode==='operator-use'?'本人が画面で実使用の確認結果を回答':'本人が画面で要件の確認結果を回答'},
   })),{expected:v.expected,authorization:v.authorization});
   if(saved.cancelled){decisionFeedback.hidden=true;update();return;}
   showCompletionReceipt(v,ref,saved);
   await load();
  }catch(e){
   decisionFeedback.hidden=true;limitedAt=null;
   if(sameScreen())field(area,'確認できませんでした',e.message);
   void refreshFlow.request(false);
  }
 };
 return button;
}
function commonSubmission(parent,row,v,{readOnly=false,decision=null,label=null,approvalLabel='内容を確認して承認'}={}){
 readOnly=readOnly||v.preview?.active===false||!!row.approvalRecorded||!!row.approvedCurrent||row.availability==='unavailable';
 const stage=row.body?.stage||row.stage,card=el('section',undefined,'common-submission');
 card.append(label?el('h3',label):localize(el('h3'),language=>workflowText(language,commonLabels[stage]||stage)+' / '+workflowText(language,'第'+row.ref.revision+'版')));
 card.append(localize(el('p'),row.approvalRecorded||row.approvedCurrent?'revisionAlreadyApproved':'openSubmissionToReview'));
 const docs=el('details');docs.append(localize(el('summary'),'reviewSubmission'));let loaded=false,checked=null;
 const checks=[],checkArea=el('div'),button=workflowLabel(el('button'),approvalLabel);button.dataset.governedDecision='';
 const update=()=>{const ids=new Set(checks.map(([c])=>'/conditions/'+c.conditionId));button.disabled=loading||readOnly||!checked||checked.approvalRecorded||checked.body?.action==='withdraw'||(checked.issues||[]).some(x=>!ids.has(x.path))||checks.some(([,box])=>!box.checked);};update();
 docs.ontoggle=async()=>{if(!docs.open||loaded)return;loaded=true;try{
  checked=await commonDetail(docs,row.ref,v,{decision,readOnly});if(!checked)return;
  checkArea.replaceChildren();checks.length=0;
  if(!readOnly&&!checked.approvedCurrent)for(const issue of checked.issues||[])decisionIssue(checkArea,issue);
  if(!readOnly)for(const c of checked.operatorChecks||[]){const label=el('label'),box=el('input');box.type='checkbox';const requirement=el('span',commonText(c.requirement));requirement.dataset.displayOriginal='';label.append(box,localize(el('span'),'operatorUseCheck'),requirement);checkArea.append(label);checks.push([c,box]);box.onchange=()=>{update();keepPreviewChecks(checkArea,v,row.ref,checks);};}
  update();
 }catch(e){field(docs,'取得できません',e.message);loaded=false;checked=null;update();}};
 card.append(docs,checkArea);
 if(!readOnly){
  button.onclick=async()=>{
   if(button.disabled||loading||lastView!==v)return;
   button.disabled=true;announceDecision('checking');
   try{
    const saved=await window.kmadProject.workDecision(row.ref,checks.map(([c])=>({
     conditionId:c.conditionId,conditionDigest:c.conditionDigest,result:'PASS',reason:{text:'本人が画面で実使用の確認結果を回答'},
    })),{expected:v.expected,authorization:v.authorization});
    if(saved.cancelled){decisionFeedback.hidden=true;update();return;}
    showCompletionReceipt(v,row.ref,saved);await load();
   }catch(e){decisionFeedback.hidden=true;field(card,'確認できませんでした',e.message);update();}
  };
  card.append(button);
 }
 parent.append(card);return card;
}
function commonHistory(parent,v,initialFilter,onPick){
 const box=el('details');box.append(localize(el('summary'),'pastRecords'));
 const controls=el('div'),round=el('select'),outcome=el('select'),stage=el('select'),body=el('div'),more=localize(el('button'),'loadHistory');
 for(const [select,label] of [[stage,'filterStage'],[round,'filterRound'],[outcome,'filterOutcome']]){localize(select,label,'aria-label');controls.append(select);}
 const option=(select,value,label)=>{const o=workflowLabel(el('option'),label);o.value=value;select.append(o);};
 option(stage,'','全工程');for(const name of ['plan','design','implementation','completion','outcome','matrix-revision','assessment','feedback'])option(stage,name,commonLabels[name]||name);
 stage.value=initialFilter.stage||'';option(round,'','全round（取得済候補から選択）');option(round,'__none__','round未指定（取得済範囲）');option(outcome,'','全Outcome');
 const countLine=el('p');countLine.hidden=true;
 box.append(controls,countLine,body,more);parent.append(box);
 let cursor=null,started=false,epoch=0,compareFrom=null;const rounds=new Set(),outcomes=new Map();
 const loadedRefs=new Set();
 let matchUnknown=false;
 function updateCount(complete){
  countLine.hidden=false;
  localize(countLine,language=>{
   const count=loadedRefs.size;
   if(complete&&!matchUnknown)return language==='en'?'History records matching these filters: '+count:'絞込み条件に一致した履歴記録：'+count+'件';
   return language==='en'?'Loaded history records matching these filters: '+count+' / Total unverified':
    '取得済みで絞込み条件に一致した履歴記録：'+count+'件 / 総件数は未確認';
  });
 }
 const alive=n=>lastView===v&&box.isConnected&&epoch===n;
 const filter=()=>({...initialFilter,...(stage.value?{stage:stage.value}:{}),...(round.value&&round.value!=='__none__'?{roundId:round.value}:{}),...(outcome.value?{outcomeRef:outcomes.get(outcome.value)}:{})});
 const reset=()=>{epoch++;cursor=null;compareFrom=null;loadedRefs.clear();matchUnknown=false;countLine.hidden=true;body.replaceChildren();more.disabled=false;localize(more,'loadHistory');more.click();};
 for(const select of [stage,round,outcome])select.onchange=reset;
 more.onclick=async()=>{const n=epoch;more.disabled=true;try{
  const f=filter();if(!stage.value)delete f.stage;
  const r=await commonList('history_read',{filter:f,...(cursor?{cursor}:{}),limit:20});if(!alive(n))return;
  for(const row of r.record.items){
   if(row.roundId&&!rounds.has(row.roundId)){rounds.add(row.roundId);option(round,row.roundId,row.roundId);}
   const target=row.body?.outcomeRef||row.body?.basis?.outcome;
   if(target&&!outcomes.has(target.digest)){outcomes.set(target.digest,target);option(outcome,target.digest,target.id+' r'+target.revision);}
   if(round.value==='__none__'&&row.roundId)continue;
   const key=JSON.stringify([row.ref.kind,row.ref.id,row.ref.revision,row.ref.digest]);
   if(loadedRefs.has(key))continue;
   loadedRefs.add(key);
   const item=el('details'),summary=el('summary');
   item.append(localize(summary,language=>historySummary(language,row)));
   if(row.availability==='unavailable')field(item,'参照を取得できません',row.issues||{code:row.code,path:row.path,ref:row.ref});
   let read=false;
   item.ontoggle=async()=>{if(!item.open||read)return;read=true;try{
    const detail=await commonRead(row.ref,'snapshot');if(!alive(n)||!item.isConnected)return;
    const b=detail.record.body;
    localize(summary,language=>historySummary(language,{...row,body:b}));
    if(row.ref.kind==='decision')await commonDetail(item,b.subjectRef,v,{decision:{...b,conditionResults:detail.record.conditionResults},readOnly:true});
    else await commonDetail(item,row.ref,v,{readOnly:true});
    if(!alive(n)||!item.isConnected)return;
    if(onPick&&['subject','decision'].includes(row.ref.kind)&&['plan','design','implementation','completion'].includes(b.stage)){
     const pick=localize(el('button',undefined),'historyPick');pick.onclick=()=>{
      onPick({stage:b.stage,part:'body',mode:'history',historyRef:row.ref,section:'plan'});
     };item.append(pick);
    }
    const from=localize(el('button',undefined),'historySource'),diff=localize(el('button',undefined),'historyCompare');
    from.onclick=()=>{compareFrom={ref:row.ref,body:b};localize(from,'historySelected');};
    diff.onclick=async()=>{const a=compareFrom;
     const related=a&&(a.ref.id===row.ref.id||sameRef(b.previousSubjectRef,a.ref)||sameRef(b.previousEvaluationRef,a.ref)||sameRef(b.previousDecisionRef,a.ref)||sameRef(b.parentRef,a.ref));
     if(!a||a.ref.kind!==row.ref.kind||a.body.stage!==b.stage||!related){field(item,'比較対象を確認','同種・同工程・同系統の比較元を明示して選んでください。');return;}
     try{const d=await commonList('history_diff',{before:a.ref,after:row.ref});if(alive(n)&&item.isConnected)field(item,'保存値の差分',d.record.diff);}catch(e){if(alive(n))field(item,'差分を取得できません',e.message);}
    };item.append(from,diff);technical(item,{ref:row.ref,record:b});
   }catch(e){if(alive(n))field(item,'履歴を取得できません',e.message);read=false;}};
   body.append(item);
  }
  for(const row of r.record.unavailableRows||[]){matchUnknown=true;field(body,'履歴行を取得できません・絞込み判定不能',row);}
  cursor=r.record.nextCursor;localize(more,cursor?'nextHistory':'endHistory');more.disabled=!cursor;
  updateCount(!cursor);
  if(!r.record.items.length)body.append(localize(el('p'),cursor?'historyNoMatchYet':'historyNoMatch'));
 }catch(e){if(alive(n)){updateCount(false);field(body,'履歴を取得できません',e.message);more.disabled=false;const retry=localize(el('button',undefined),'historyRetry');retry.onclick=reset;body.append(retry);}}};
 box.ontoggle=()=>{if(box.open&&!started){started=true;more.click();}};
}
function commonMessagesWorks(parent,v,kind,initial){
 const box=el('section'),rows=el('div'),more=localize(el('button'),'detailReadMore');box.append(localize(el('h2'),kind==='work'?'detailWork':'detailMessages'),rows);parent.append(box);
 const states={pending:'detailWorkPending',accepted:'detailWorkAccepted',reported:'detailWorkReported',confirmed:'detailWorkConfirmed',blocked:'detailWorkBlocked',withdrawn:'detailWorkWithdrawn'};
 const append=items=>{for(const row of items){const body=row.body||row,card=el('section');const title=body.title||body.content?.text;
  card.append(title?original(el('h3',title)):localize(el('h3'),kind==='work'?'detailReferencedWork':'detailLinkedMessage'));
  if(row.availability==='unavailable'){field(card,textFor('detailReferenceReload'),{ref:row.ref,code:row.code,path:row.path});rows.append(card);continue;}
  if(kind==='work'){
   const assignment=localize(el('span'),language=>(states[body.state]?displayText(language,states[body.state]):body.state||'')+' / '+displayText(language,'detailAssignedTo')+': ');
   card.append(el('p'));card.lastChild.append(assignment,body.assignee?original(el('span',body.assignee)):localize(el('span'),'detailUnassigned'));
  }
  if(body.answer?.text)card.append(original(el('p',body.answer.text)));const b=localize(el('button'),'detailReadContentHistory');
  b.onclick=async()=>{b.disabled=true;try{await commonDetail(card,row.ref,v);if(lastView===v)commonHistory(card,v,{kind,id:row.ref.id});}catch(e){field(card,'取得できません',e.message);b.disabled=false;}};card.append(b);rows.append(card);
 }};append(initial.items||[]);let cursor=initial.nextCursor;
 if(!initial.items?.length)rows.append(localize(el('p'),kind==='work'?'detailNoWork':'detailNoMessages'));
 if(cursor)box.append(more);
 more.onclick=async()=>{more.disabled=true;try{const r=await commonList(kind==='work'?'work_read':'message_read',{cursor,limit:20});if(lastView!==v)return;append(r.record.items);cursor=r.record.nextCursor;more.disabled=!cursor;if(!cursor)more.remove();}catch(e){field(box,textFor('detailReadMoreFailed'),e.message);more.disabled=false;}};
}
async function commonPane(scrollArea,v,state,isCurrent){
 const stages=v.workData.presentation?.stages||{},stage=state.stage,value=stages[stage]||{},historical=state.mode==='history',fixed=state.mode==='fixed'||(!historical&&deriveCommonPhase(value,stage).retainedCompletion===true);
 const show=(label,value)=>stage==='completion'?completionProse(scrollArea,label,value):field(scrollArea,label,value);
 const phases=Object.fromEntries(['plan','design','implementation','completion'].map(k=>[k,deriveCommonPhase(stages[k],k)]));
 try{
   let decision=null,ref=value.proposalRef;
   if(historical){ref=state.historyRef;if(ref.kind==='decision'){const d=(await commonRead(ref,'snapshot')).record;decision={...d.body,conditionResults:d.conditionResults};ref=decision.subjectRef;}}
   if(fixed){if(!value.decisionRef){show('採用済み資料',textFor('notAdopted'));return;}const d=(await commonRead(value.decisionRef,'snapshot')).record;decision={...d.body,conditionResults:d.conditionResults};ref=decision.subjectRef;}
   if(!ref){const phase=phases[stage];
    scrollArea.append(workflowLabel(el('h3'),'現在の状態'),workflowLabel(el('p'),phase.text),
     workflowLabel(el('h3'),'次の担当・操作'),workflowLabel(el('p'),phase.rows[phase.currentPart].note));return;}
   const r=await commonRead(ref,fixed||historical?'snapshot':undefined);if(!isCurrent())return;
   if(historical&&ref.kind==='evaluation'){show('保存された評価',r.record);return;}
   const record=r.record,body=record.body,evaluationRefs=decision?.evaluationRefs||record.evaluationRefs||[];
   show('閲覧対象',textFor(historical?'recordedHistoryReadOnly':fixed?'fixedAtApproval':'currentProposal'));
   if(!historical&&phases[stage].retainedCompletion)scrollArea.append(localize(el('h3'),'guidanceAfterCompletion'),workflowLabel(el('p'),phases[stage].rows.decision.note));
   if(!fixed&&!historical){
    const phase=phases[stage],section=el('section');
    section.append(workflowLabel(el('h3'),'現在の状態・次担当'),
     localize(el('p'),language=>workflowText(language,phase.text)+' / '+workflowText(language,phase.rows[phase.currentPart].note)));
    scrollArea.append(section);
   }
   if(state.part==='body'){
    if(stage==='plan'){
     const key={plan:'plan',acceptanceCriteria:'ac',testPlan:'testPlan',structure:'structure'}[state.section];
     if(state.section==='related'){technical(scrollArea,{subjectRef:ref,basis:body.basis,documents:body.documents,adoptedMaterials:body.adoptedMaterials});
      const feedback=value.evaluations?.['strategy-feedback'];if(feedback&&!fixed&&!historical){const e=await commonRead(feedback);if(!isCurrent())return;show('戦略所見',e.record.judgmentText);}}
     else show(planSections[state.section],r.documents[key]??textFor('missingDocument'));
    }else if(stage==='completion'){
     const implementation=body.basis?.implementation;
     if(!implementation)show('Actual',textFor('actualNotRecorded'));
     else{const d=(await commonRead(implementation,'snapshot')).record;if(!isCurrent())return;const actual=await commonRead(d.body.subjectRef,'snapshot');if(!isCurrent())return;show('Actual',actual.documents.actual??textFor('missingDocument'));technical(scrollArea,{implementationDecisionRef:implementation,subjectRef:d.body.subjectRef});}
     show('成果確認',r.documents.completion??textFor('missingDocument'));
    }else for(const [name,text] of Object.entries(r.documents))show(({actual:'実施結果',completion:'成果確認',design:'設計'})[name]||name,text);
    technical(scrollArea,{subjectRef:ref,roundId:body.roundId,outcomeRef:body.outcomeRef,basis:body.basis,provenance:body.provenance});
   }else if(state.part==='check'||state.part==='review'){
    const wanted=state.part==='review'?'independent-review':stage==='plan'?'a-check':'b-check';let found=false;
    for(const evaluationRef of evaluationRefs){const e=await commonRead(evaluationRef,fixed||historical?'snapshot':undefined);if(!isCurrent())return;if(e.record.body.evaluationKind!==wanted)continue;found=true;
     show(fixed?'採用時の判定':'この版の判定',e.record.body.verdict);show('判断理由',e.record.judgmentText);
     if(fixed)show('当時の承認',textFor('approvalEvaluation'));
     conditionReviewDetail(scrollArea,e.record,{historical:fixed||historical});
     commonAttribution(scrollArea,e.record.body);
     if(wanted==='independent-review'&&!record.ruleSet?.rules)show('5 Rules原文',textFor('detailRulesUnavailable'));
     if(wanted==='independent-review')for(const rule of record.ruleSet?.rules||[]){const judged=(e.record.ruleText||[]).find(x=>x.ruleId===rule.id);show(language=>rule.id+' / '+(judged?.verdict||displayText(language,'incomplete')),rule.definition);if(judged)show('判断理由',judged.reason);}
     for(const [key,label] of [['reviewScope','確認範囲'],['limits','限界'],['nonContribution','非寄与の申告'],['priorDisposition','前段所見の処置']])if(e.record.detailText?.[key]!==undefined)show(label,e.record.detailText[key]);
     technical(scrollArea,{evaluationRef,record:e.record.body});
    }
    if(!found)show(wanted,textFor(fixed?'unrecordedAtDecision':'detailNoCheckThisRevision'));
   }else{
    if(historical&&!decision){await commonDetail(scrollArea,ref,v,{readOnly:true});}
    else if(fixed||decision){show(textFor('detailDecision'),decision);show('現在利用可否',textFor(phases[stage].retainedCompletion?'detailRetainedCheckBasis':value.current===true?'detailCurrentBasisMatches':value.current===false?'detailCurrentBasisRecheck':'detailCurrentEligibilityUnknown'));await commonDetail(scrollArea,ref,v,{decision,readOnly:true});}
    else{
     decisionTarget(scrollArea,ref);
     changeImpactDetail(scrollArea,record.changeImpact);
     for(const issue of record.changeImpact?.issues||[])decisionIssue(scrollArea,issue);
     await commonDetail(scrollArea,ref,v,{readOnly:true});
     if(!isCurrent())return;
     show('決定の意味',textFor(stage==='implementation'?'detailImplementationMeaning':stage==='completion'?'detailCompletionMeaning':stage==='plan'?'detailFixMeaning':'detailDesignMeaning'));
    }
   }
   if(state.part!=='decision')await approvalDetail(scrollArea,ref,v,record);
   if(!isCurrent())return;
   commonConditions(scrollArea,record,decision);commonAttribution(scrollArea,body);
   for(const [name,basisRef] of Object.entries(body.basis||{})){const b=localize(el('button'),language=>displayText(language,'detailReadBasis')+': '+workflowText(language,commonLabels[name]||name));b.onclick=async()=>{const target=el('section');scrollArea.append(target);try{const x=await commonRead(basisRef,'snapshot');if(!target.isConnected||lastView!==v)return;if(x.record.body.subjectRef)await commonDetail(target,x.record.body.subjectRef,v,{decision:x.record.body,readOnly:true});else await commonDetail(target,basisRef,v,{readOnly:true});}catch(e){if(target.isConnected)field(target,'基礎を取得できません',e.message);}};scrollArea.append(b);}
   if(stage==='completion')commonHistory(scrollArea,v,{stage});

 }catch(e){if(isCurrent())show('取得できません・再取得してください',e.message);}
}

await load();
