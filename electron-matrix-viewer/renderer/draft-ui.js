import {clearLocalization,localize} from './display-text.mjs';
const api=window.kmadDraft;
const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const text=(target,ja,en,attribute)=>localize(target,language=>language==='en'?en:ja,attribute);
const label=(tag,ja,en,cls)=>text(node(tag,undefined,cls),ja,en);
const button=(text,fn)=>{const b=node('button',text);b.type='button';b.onclick=fn;return b;};
let view=null,busy=false,generation=0,good=false,selectedCell=null;
text(document.querySelector('title'),'K-MAD — 未承認Draft','K-MAD — Unadopted draft');
document.body.classList.add('draft-view');
document.body.replaceChildren();
const header=node('header'),title=node('h1','K-MAD'),badge=label('span','未承認Draft','Unadopted draft','badge');
title.append(badge);header.append(title);
const intro=label('p','保存は採用ではありません。正式なInstance成立・Definition採用はこの画面では行いません。新しいProjectには、専用の空のローカルフォルダを作成して選んでください。','Saving a draft does not establish the Instance or adopt the Definition. For a new project choose a dedicated empty local folder.');
const bar=node('nav',undefined,'draft-toolbar'),status=label('p','起動中…','Starting…'),rootLabel=node('pre'),identity=node('pre');
rootLabel.id='draft-root';identity.id='draft-identity';status.id='draft-status';status.setAttribute('role','status');
const panel=node('section'),grid=node('section'),detail=node('aside'),main=node('main'),context=node('details');
grid.id='draft-matrix';detail.id='draft-detail';panel.id='draft-dialog';
context.append(label('summary','目的・制約と出所','Purpose, constraints and sources'));main.append(grid,detail);
const footer=label('p','AIとの形成には外部clientへのMCP登録が別途必要です。GUIを開いただけではAIは接続されません。','To work with an AI, register MCP in the client. Opening this window does not connect the AI.');
document.body.append(header,intro,bar,status,rootLabel,identity,panel,context,main,footer);
const newRoot=localize(button('新しいProject',()=>perform(()=>api.chooseWorkspace('new'))),'newProject');
const openRoot=text(button('保存したDraftを開く',()=>perform(()=>api.chooseWorkspace('open'))),'保存したDraftを開く','Open saved draft');
const reload=localize(button('再取得',()=>perform(()=>api.snapshot(true))),'reload');
const save=button('Save',()=>perform(()=>api.save({expected:expected(true)})));
const sameNew=text(button('',()=>nameForm(false)),'同じ保存場所にNew','New project in this folder');
const sameOpen=text(button('',()=>projectForm(view.snapshot.projects,false)),'同じ保存場所のProject一覧','Projects in this folder');
const connect=text(button('',connection),'AI接続の案内','AI connection instructions');
bar.append(newRoot,openRoot,sameNew,sameOpen,save,reload,connect);
function expected(project=false){
 const s=view.snapshot,p=s.selected;
 return {workspaceId:s.workspaceId,workspaceRevision:s.workspaceRevision,selectionEpoch:s.selectionEpoch,
 projectId:project?p?.projectId??null:null,projectRevision:project?p?.workingRevision??null:null};
}
function controls(){
 for(const b of bar.querySelectorAll('button'))b.disabled=busy;
 const active=good&&view?.mode==='DRAFT'&&!view.candidate&&!view.pending;
 for(const b of [sameNew,sameOpen,save,connect])b.hidden=view?.mode!=='DRAFT';
 for(const b of [sameNew,sameOpen,save])b.disabled=busy||!active;
 if(active&&!view.snapshot?.selected)save.disabled=true;
}
async function perform(fn){
 if(busy)return;busy=true;const gen=++generation;controls();
 try{
  const r=await fn();if(gen!==generation)return;
  if(!r.ok)throw new Error(r.error.code+' — '+r.error.message);
  const unchanged=good&&view?.root===r.value.root&&view?.generation===r.value.generation&&
    view?.snapshot?.workspaceRevision===r.value.snapshot?.workspaceRevision&&!view?.candidate&&!r.value.candidate;
  view=r.value;good=true;if(!unchanged)render();
 }catch(e){
  if(gen!==generation)return;good=false;text(status,e.message+'。再取得/保存場所の再選択で確認してください。',e.message+' Reload or select the folder again.');
  grid.replaceChildren();detail.replaceChildren();text(identity,'現在の内容は未確認です。保存成功とは扱いません。','Current contents and save result are unverified.');
 }finally{if(gen===generation){busy=false;controls();}}
}
function nameForm(candidate){
 panel.replaceChildren(label('h2',candidate?'保存場所とProject名を確認':'新しいProject名',candidate?'Check the folder and project name':'New project name'));
 if(candidate)panel.append(node('pre',view.candidate.root));
 const input=node('input');input.maxLength=200;text(input,'例：読書記録','Example: Reading log','placeholder');text(input,'Project名','Project name','aria-label');input.id='draft-name';
 const ok=button('作成',()=>{
  if(!input.value.trim())return;
  const args=candidate?{generation:view.generation,name:input.value}:{expected:expected(),name:input.value};
  perform(()=>candidate?api.confirmWorkspace(args):api.newProject(args));
 });
 panel.append(input,text(ok,'作成','Create'),localize(button('キャンセル',()=>candidate?perform(()=>api.cancelWorkspace(view.generation)):panel.replaceChildren()),'cancel'));
 input.focus();
}
function projectForm(projects,candidate){
 panel.replaceChildren(label('h2','Projectを選んでOpen','Choose a project to open'));
 if(candidate)panel.append(node('pre',view.candidate.root));
 if(!projects.length)panel.append(label('p','Projectがありません。','No projects in this folder.'));
 for(const p of projects){
  const b=button(`${p.name} · ${p.id} · ${p.savedRevision===null?'未保存の復旧用原稿':'保存 r'+p.savedRevision}${p.dirty?' / 未保存編集あり':''}`,()=>{
   const args=candidate?{generation:view.generation,projectId:p.id}:{expected:expected(),projectId:p.id};
   perform(()=>candidate?api.confirmWorkspace(args):api.openProject(args));
  });
  localize(b,language=>p.name+' · '+p.id+' · '+(p.savedRevision===null
   ?(language==='en'?'Unsaved recovery draft':'未保存の復旧用原稿'):(language==='en'?'Saved r':'保存 r')+p.savedRevision)
   +(p.dirty?(language==='en'?' / Unsaved edits':' / 未保存編集あり'):''));
  panel.append(b);
 }
 panel.append(localize(button('キャンセル',()=>candidate?perform(()=>api.cancelWorkspace(view.generation)):panel.replaceChildren()),'cancel'));
}
function cellDetails(cell,c){
 selectedCell=[cell.capabilityId,cell.processId];
 detail.replaceChildren(node('h2',cell.capabilityId+' × '+cell.processId));
 for(const [label,a] of [['能力',c.capabilities.find(x=>x.id===cell.capabilityId)],['運用過程',c.processes.find(x=>x.id===cell.processId)]])
  detail.append(node('h3',label+' — '+a.name),node('pre',a.meaning));
 for(const [label,value] of [['適用',cell.applies],['意味',cell.meaning],['成立条件',cell.condition],['理由',cell.rationale],
 ['根拠区分',cell.epistemic],['初期status候補（未承認）',cell.initialStatus]]){
  detail.append(node('h3',label),node('pre',value||'—'));
 }
 for(const id of cell.sourceIds){const source=c.sources.find(s=>s.id===id);detail.append(node('pre',JSON.stringify(source,null,2)));}
}
function render(){
 clearLocalization(identity);
 text(rootLabel,view.root?'保存場所（このpathを控えて再開）\n'+view.root:'保存場所は未選択です。',
  view.root?'Storage folder (keep this path for resuming)\n'+view.root:'No storage folder selected.');
 panel.replaceChildren();grid.replaceChildren();detail.replaceChildren();
 context.replaceChildren(label('summary','目的・制約と出所','Purpose, constraints and sources'));
 if(view.candidate){
  text(status,'保存場所を確認してください。切替は確定後に行います。未保存編集は復旧用に保持されます。','Confirm the storage folder before switching. Unsaved edits are retained for recovery.');
  if(view.candidate.kind==='new')nameForm(true);else projectForm(view.candidate.projects,true);
  return;
 }
 const s=view.snapshot,p=s?.selected;
 main.hidden=!p;detail.hidden=!p?.content?.capabilities.length;context.hidden=!p;
 if(view.mode==='ENTRY'){
  text(status,'新しいProjectを作成するか、保存したDraftを開いてください。','Create a project or open a saved draft.');
  identity.textContent='';return;
 }
 if(!p){text(status,'Projectは未選択です。同じ保存場所にNewするか一覧からOpenしてください。','No project selected. Create one in this folder or choose one from the list.');identity.textContent=s?.workspaceId||'';return;}
 const c=p.content;
 text(status,`${c.name} — ${p.dirty?'未保存の編集（復旧用保持）':'保存済み r'+p.savedRevision} · 最終確認 ${view.observedAt}`,
  `${c.name} — ${p.dirty?'Unsaved edits retained for recovery':'Saved r'+p.savedRevision} · Checked ${view.observedAt}`);
 identity.textContent=`workspace ${p.workspaceId}\nProject ${p.projectId}\nworking r${p.workingRevision} / saved ${p.savedRevision??'なし'}\ncontent ${p.contentDigest}`;
 context.append(node('pre',JSON.stringify(c.context,null,2)),node('pre',JSON.stringify(c.sources,null,2)));
 if(!c.capabilities.length){grid.append(label('p','空の原稿です。「AI接続の案内」で外部AIを接続し、目的を伝えてMatrixを形成してください。','Empty draft. Use AI connection instructions to connect an AI and describe the purpose of the Matrix.'));return;}
 const table=node('table'),head=node('tr');head.append(label('th','能力 / 運用過程','Capability / operational process'));
 for(const o of c.processes){const th=node('th',o.name);th.title=o.meaning;th.scope='col';head.append(th);}
 const thead=node('thead');thead.append(head);table.append(thead);const body=node('tbody');
 for(const a of c.capabilities){
  const row=node('tr'),th=node('th',a.name);th.title=a.meaning;th.scope='row';row.append(th);
  for(const o of c.processes){
   const cell=c.cells.find(x=>x.capabilityId===a.id&&x.processId===o.id),td=node('td');
   const b=button(cell.applies,()=>cellDetails(cell,c));b.className=cell.applies==='YES'?'draft-yes':'draft-no';
   b.setAttribute('aria-label',`${a.name} × ${o.name} ${cell.applies}`);td.append(b);row.append(td);
  }body.append(row);
 }table.append(body);grid.append(table);
 const chosen=selectedCell&&c.cells.find(x=>x.capabilityId===selectedCell[0]&&x.processId===selectedCell[1]);
 if(chosen)cellDetails(chosen,c);else detail.append(label('p','Cellを選んで意味・条件・根拠を確認','Choose a cell to read its meaning, conditions and grounds'));
}
async function connection(){
 if(busy)return;
 const r=await api.connectionInfo();if(!r.ok){clearLocalization(status);status.textContent=r.error.message;return;}
 panel.replaceChildren(label('h2','外部AIのMCP登録（手動）','Register the external MCP client'),
  label('p','clientのMCP登録画面/設定fileへcommandとargsを登録し再起動してください。自動接続・自動登録は行いません。','Add the command and args to the client MCP settings and restart that client. Connection and registration are manual.'),
  label('p','GUIの保存場所を切り替えてもAIは旧root接続のままです。workspaceIdとProject IDを必ず照合してください。','Switching the GUI folder does not switch the AI connection. Verify workspaceId and Project ID.'));
 const choice=node('label'),check=node('input');check.type='checkbox';choice.append(check,label('span','このDraftの編集を許可する登録例を表示','Show a configuration that can edit this draft'));
 const output=node('textarea');output.readOnly=true;output.rows=12;text(output,'MCP登録例','MCP configuration example','aria-label');
 const update=()=>{output.value=JSON.stringify(check.checked?r.value.editable:r.value.readOnly,null,2);};
 check.onchange=update;update();panel.append(choice,output,text(button('',()=>{output.focus();output.select();}),'全文を選択','Select all text'),localize(button('閉じる',()=>panel.replaceChildren()),'close'));
}
// A passive refresh cannot resolve a failed selection/save or erase its advice.
// Explicit retry/reselection still uses perform and restores good on success.
document.addEventListener('visibilitychange',()=>{if(good&&!document.hidden&&!busy&&!view?.candidate)perform(()=>api.snapshot(true));});
setInterval(()=>{if(good&&view?.mode==='DRAFT'&&!document.hidden&&!busy&&!view?.candidate&&!panel.childElementCount)perform(()=>api.snapshot(false));},2000);
await perform(()=>api.snapshot(true));
