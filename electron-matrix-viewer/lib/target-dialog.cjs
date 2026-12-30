'use strict';
const {isDeepStrictEqual:equal}=require('node:util');
const {win32}=require('node:path');
const title='開発対象フォルダ / Development folder';
const choices={
 read:'読み取りのみ（推奨） / Read only (recommended)',
 both:'読み取り・書き込み / Read and write',
 authors:'書き込みは戦略・実装のみ / Only strategy and author agents can write',
 reports:'書き込みはレビューの所見のみ / Only reviewers can write, and only to their own reports.'
};
const accessFor=key=>({targetAuthors:key==='authors'||key==='both',reviewerReports:key==='reports'||key==='both'});
function keyFor(a){
 if(typeof a?.targetAuthors!=='boolean'||typeof a.reviewerReports!=='boolean')return null;
 return a.targetAuthors?(a.reviewerReports?'both':'authors'):(a.reviewerReports?'reports':'read');
}
// Match pathlib's ordinary absolute paths conservatively. Do not expand aliases,
// fold directory names, resolve '..', or treat a device path as a drive/UNC path.
function pathKey(p){
 if(typeof p!=='string'||/[\x00-\x1f]/.test(p))return null;
 p=p.replaceAll('/','\\');
 if(!/^(?:[a-z]:\\|\\\\(?![?.]\\)[^\\]+\\[^\\]+(?:\\|$))/i.test(p)||p.split('\\').some(part=>part==='..'||part==='.'))return null;
 return win32.normalize(p).replace(/\\+$/,'').replace(/^[a-z]:/i,s=>s.toUpperCase());
}
const samePath=(a,b)=>!!pathKey(a)&&pathKey(a)===pathKey(b);
const identity=x=>!!x&&typeof x.volumeId==='string'&&typeof x.fileId==='string';
const label=x=>String(x??'—').replace(/[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/g,' ');
const status={
 read:'読み取りのみ / Read only',
 both:'読み取り・書き込み（戦略・実装、レビューは自分の所見のみ） / Read and write (strategy and author, reviewers only for their own reports)',
 authors:'書き込みは戦略・実装のみ / Only strategy and author agents can write',
 reports:'書き込みはレビューの自己所見のみ / Only reviewers can write their own reports'
};
const stale='設定または候補が変わりました。現在の設定を確認し、選び直してください。\nSettings changed or preview expired. Check the current settings and choose again.';
function current(v){
 const t=v.targetCode,mode=t?.binding?.mode,key=keyFor(t?.fileAccess);
 const unset=mode==='unset',legacy=mode==='legacy-parent';
 const valid=!!(key&&mode==='explicit'&&t.currentness?.state==='current'&&pathKey(t.root?.path)&&identity(t.root.identity));
 const editable=!!(key&&t.projectId===v.expected.projectId&&['explicit','unset','legacy-parent'].includes(mode));
 const note=!editable?'設定を確認できません。再取得してください。 / Settings unknown. Refresh before editing.':
  legacy?'旧方式・明示共有なし / Legacy location · Not explicitly shared':
  unset||valid?'':'再確認が必要 / Check again · '+label(t.currentness?.reason||t.currentness?.state);
 return {project:label(t?.projectId??v.expected.projectId),path:unset?'未設定 / No folder selected':label(t?.root?.path),
  key,valid,editable,unset,legacy,note,
  permission:!key?'不明 / Unknown':valid?status[key]:unset||legacy?'':'保存値 / Saved settings · '+status[key]};
}
function candidate(now,p){
 const clear=!p.selection,key=keyFor(p.fileAccess),changes=[];
 if(!clear&&!now.unset&&!now.legacy&&!samePath(now.path,p.selection.rootPath))
  changes.push('現在のフォルダの共有は終了します。 / Sharing of the previous folder will stop.');
 const added=[],removed=[];
 for(const [field,who] of [['targetAuthors','戦略・実装 / Strategy and author'],['reviewerReports','レビュー所見 / Own review reports']]){
  if(accessFor(now.key)[field]!==p.fileAccess[field])(p.fileAccess[field]?added:removed).push(who);
 }
 if(!clear){
  if(added.length)changes.push('書き込みを許可 / Allow writes · '+added.join(' ＋ '));
  if(removed.length)changes.push('書き込みを解除 / Remove writes · '+removed.join(' ＋ '));
 }
 return {kind:'confirm',now,clear,key,project:label(p.projectName),path:label(p.selection?.rootPath),changes,
  permission:clear?'未設定 / No folder selected':key==='both'?'読み取り・書き込み / Read and write':status[key],git:!!p.selection?.gitMetadata};
}
function sameContext(a,b){
 return ['sessionId','routingEpoch','documentId','workspaceId','selectionEpoch','projectId'].every(k=>a.expected[k]===b.expected[k])&&
  ['binding','root','currentness','fileAccess','projectId'].every(k=>equal(a.targetCode?.[k],b.targetCode?.[k]));
}
function matches(t,path,access){
 return equal(t?.fileAccess,access)&&(path===null?
  t.binding?.mode==='unset'&&t.root===null&&t.currentness?.state==='unset':
  t.binding?.mode==='explicit'&&t.currentness?.state==='current'&&samePath(t.root?.path,path.rootPath)&&equal(t.root.identity,path.rootIdentity));
}
async function configure(s,dialog,provided){
 const generation=s.generation;
 const view=async()=>{
  const v=s.check(await s.view());
  if(!v.expected)throw Object.assign(Error(),{code:'NO_PROJECT'});
  return v;
 };
 let v=await view(),warning='';
 const panel=provided||await openPanel(s.window);
 const active=()=>s.alive&&!s.shuttingDown&&s.generation===generation&&!panel.closed;
 try{
  while(active()){
   const now=current(v),t=v.targetCode;
   let path=now.valid?t.root.path:null,key=now.valid?now.key:'read',action;
   while(active()){
    const edit=await panel.ask({kind:'edit',now,choices,key,path,warning,stable:s.instance?.slot==='stable'});
    if(!active()||!now.editable||typeof edit?.key!=='string'||!Object.hasOwn(choices,edit.key))return;
    key=edit.key;action=edit.action;
    if(action!=='pick')break;
    const r=await dialog.showOpenDialog(panel.window,{title,properties:['openDirectory']});
    if(!active())return;
    if(r.canceled||!r.filePaths?.length)continue;
    const selected=r.filePaths[0];
    if(!pathKey(selected)){warning='パスを確認してください。 / Check the selected path.';continue;}
    if(!samePath(selected,path))key=now.valid&&samePath(selected,t.root.path)?now.key:'read';
    path=now.valid&&samePath(selected,t.root.path)?t.root.path:selected;warning='';
   }
   if(!active())return;
   const clear=action==='clear';
   if(clear){if(now.unset)return;path=null;key='read';}
   else if(action!=='review'||!path||(now.valid&&samePath(path,t.root.path)&&key===now.key))return;
   const fileAccess=accessFor(key);
   // An AI may have saved work while the editor was open. Keep edits only
   // across unrelated revisions and never rebase an issued preview.
   const fresh=await view();
   if(!active())return;
   if(!sameContext(v,fresh)){v=fresh;warning=stale;continue;}
   let p;
   try{
    const {expected}=fresh;
    p=s.check(await s.host.call('target-root-preview',{expected,path,fileAccess})).preview;
    if(!active())return;
    const x=p?.selection;
    if(typeof p?.previewRef!=='string'||!p.previewRef||!equal(p.expected,expected)||!equal(p.fileAccess,fileAccess)||
       (clear?x!==null:!samePath(x?.rootPath,path)||!identity(x.rootIdentity)||
       (now.valid&&samePath(path,t.root.path)&&!equal(x.rootIdentity,t.root.identity))))
     throw Object.assign(Error(),{code:'TARGET_ROOT_STALE'});
    const answer=await panel.ask(candidate(now,p));
    if(!active()||!equal(answer,{action:'apply'}))return;
    s.check(await s.host.call('target-root-confirm',{expected:p.expected,previewRef:p.previewRef,fileAccess:{...p.fileAccess}}));
   }catch(e){
    if(!['STALE','REVIEW_STALE','TARGET_ROOT_STALE'].includes(e.code))throw e;
    warning=stale;p=null;
   }finally{s.check(await s.host.call('target-root-abort'));}
   if(!p){if(!active())return;v=await view();continue;}
   s.invalidate();s.notify('saved');
   const saved=await view();
   if(saved.targetCode?.projectId!==p.expected.projectId||saved.expected.projectId!==p.expected.projectId||saved.expected.documentId!==p.expected.documentId||
      !matches(saved.targetCode,p.selection,fileAccess))
    await dialog.showMessageBox(panel.window,{type:'warning',message:'保存結果を確認できません。再設定せず現在の設定を確認してください。 / Save result unknown. Check the current settings before trying again.',buttons:['閉じる / Close']});
   return;
  }
 }finally{panel.close();}
}

// One sandboxed modal for the entire edit. Only trusted local actions leave
// the isolated world. The selected path and the preview stay in main.
async function openPanel(parent){
 const {BrowserWindow,screen}=require('electron');
 const {width,height}=screen.getDisplayMatching(parent.getBounds()).workAreaSize;
 const window=new BrowserWindow({parent,title,modal:true,show:false,width:Math.min(width,810),height:Math.min(height,785),
  webPreferences:{sandbox:true,contextIsolation:true,nodeIntegration:false,webSecurity:true,
   partition:'target-'+require('node:crypto').randomUUID()}});
 window.setMenu(null);
 const wc=window.webContents;
 wc.setWindowOpenHandler(()=>({action:'deny'}));
 wc.on('will-navigate',e=>e.preventDefault());
 wc.session.setPermissionRequestHandler((_w,_p,cb)=>cb(false));
 wc.session.setPermissionCheckHandler(()=>false);
 wc.session.on('will-download',e=>e.preventDefault());
 const close=()=>{if(!window.isDestroyed())window.destroy();};
 const closed=new Promise(resolve=>window.once('closed',()=>resolve(null)));
 wc.once('render-process-gone',close);
 wc.on('before-input-event',(_,input)=>{if(input.key==='Escape')close();});
 const html=`<!doctype html><meta charset="UTF-8">
 <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
 <title>${title}</title><style>
 *{box-sizing:border-box}
 body{margin:0;padding:22px 26px;font:15px/1.5 system-ui;color:#182f44;overflow-wrap:anywhere}
 h1{font-size:1.32rem;margin:0}h2,legend{font-weight:650;font-size:1.07rem;margin:0 0 .35rem}
 code{display:block;white-space:pre-wrap;font-size:1rem;font-weight:600}
 fieldset{border:0;padding:0;min-width:0;margin:1rem 0}
 section{background:#eef4f9;border-radius:8px;padding:12px 16px;margin:.65rem 0}
 .new{background:#e4f5f0}.alert{color:#68370e;background:#fff3dd}.muted,small{color:#526678;font-size:.89rem}
 p{margin:.45rem 0;white-space:pre-wrap}ul{padding-left:1.3rem}li{margin:.55rem 0;white-space:pre-wrap}
 label{display:flex;gap:.55rem;align-items:baseline;padding:.48rem;cursor:pointer;border-radius:6px}
 label:has(:checked){background:#e4f2ff}input{accent-color:#0a598e}
 details{margin:.6rem 0}summary{cursor:pointer;color:#135585;font-weight:600;padding:.3rem 0}
 button{font:inherit;cursor:pointer;color:#15537d;border:1px solid #94b2c6;border-radius:6px;background:white;max-width:100%;white-space:normal;padding:.5rem .75rem}
 button:hover{background:#e7f3fc}button:disabled{opacity:.5;cursor:default}
 :focus-visible{outline:3px solid #2381c7;outline-offset:2px}
 .primary{background:#085a8a;color:white;border-color:#085a8a}.primary:hover{background:#064569}
 .row,footer{display:flex;align-items:center;gap:.7rem;flex-wrap:wrap}.row code{flex:1;min-width:min(12rem,100%)}
 footer{justify-content:flex-end;border-top:1px solid #d6e2ea;padding-top:1rem;margin-top:.8rem}
 [data-action=clear]{margin-right:auto;color:#8a3a27}
 </style><body></body>`;
 try{await window.loadURL('data:text/html;charset=UTF-8,'+encodeURIComponent(html));}
 catch(e){close();throw e;}
 return {window,close,get closed(){return window.isDestroyed();},async ask(options){
  if(window.isDestroyed())return null;
  const reply=wc.executeJavaScriptInIsolatedWorld(1001,[{code:'('+renderOptions.toString()+')('+JSON.stringify({title,...options})+')'}]);
  if(!window.isVisible())window.show();
  return Promise.race([closed,reply]);
 }};
}

function renderOptions(o){
 const body=document.body,now=o.now;
 body.replaceChildren();
 body.dataset.screen=o.kind;
 function put(parent,tag,text,cls){
  const e=document.createElement(tag);
  if(text)e.textContent=text;
  if(cls)e.className=cls;
  parent.append(e);
  return e;
 }
 put(body,'h1',o.title);
 put(body,'small','Project · '+(o.project||now.project));
 const main=put(body,'main'),footer=put(body,'footer');
 const p=(parent,text,cls)=>put(parent,'p',text,cls);
 function precautions(parent){
  put(parent,'h2','許可する前にご確認ください / Before you allow writing');
  const list=put(parent,'ul');
  for(const line of [
   '共有先を絞り、秘密情報を除きましたか。\nHave you limited the scope and excluded secrets?',
   '復元できるバックアップはありますか。K-MADでは上書きを取り消せません。\nDo you have a restorable backup? K-MAD cannot undo an overwrite.',
   '設定やスクリプトの変更で、開発ツール・監視・テスト・別のAIが自動で処理を実行することがあります。自動実行を点検し、必要なものは停止を確認しましたか。\nChanges to settings or scripts may trigger an IDE, watcher, test or another AI to run code. Have you checked automation and verified any necessary stops?'
  ])put(list,'li',line);
  put(parent,'strong','準備が必要な場合や不明な点があれば、キャンセルしてください。 / Cancel if you need time to prepare or are unsure.');
 }
 function writing(parent,key){
  p(parent,['both','authors'].includes(key)?
   '戦略・実装担当AIは共有範囲でファイルを作成・上書きできます。\nStrategy and author agents can create and overwrite files in scope.':
   '戦略・実装担当AIに作成・上書きは許可しません。\nStrategy and author agents cannot create or overwrite files.');
  p(parent,['both','reports'].includes(key)?
   'レビュー担当AIは自分の所見ファイルだけを作成・更新できます。\nReviewers can create and update only their own reports.':
   'レビュー担当AIは所見を含め書き込めません。\nReviewers cannot write files, including reports.');
  p(parent,'認可済みの担当AIは共有範囲を読めます。許可後の書き込みは個別確認なしで行われます。読み取りだけでも共有できます。\nAuthorized agents can read files in scope. Allowed writes need no further confirmation. You can also share for reading only.');
  p(parent,'この機能はファイルの実行・削除や本人の決定の代行をしません。\nThis feature cannot run or delete files or make decisions for you.');
  precautions(put(parent,'section',null,'alert'));
 }
 return new Promise(resolve=>{
  let key=o.key,done=false;
  function button(parent,action,text,cls){
   const b=put(parent,'button',text,cls);
   b.dataset.action=action;
   b.onclick=e=>{
    if(done||!e.isTrusted||!b.getClientRects().length||b.disabled)return;
    done=true;body.inert=true;
    resolve(o.kind==='edit'?{action,key}:{action});
   };
   return b;
  }
  if(o.warning)p(main,o.warning,'alert');
  const box=put(main,'section');
  put(box,'strong','現在のフォルダ / Current folder');
  const row=put(box,'div',null,'row');
  put(row,'code',now.path);
  if(now.note)p(box,now.note,'alert');
  if(now.permission)p(box,(now.valid?'現在の許可 / Current access · ':'')+now.permission);
  if(o.kind==='edit'){
   button(row,'pick',now.unset?'選択 / Choose':'変更 / Change').disabled=!now.editable;
   const changed=o.path&&(!now.valid||now.path!==o.path);
   if(changed){
    const next=put(main,'section',null,'new');
    put(next,'strong','変更先（未保存） / New folder (not saved)');
    put(next,'code',o.path);
   }
   if(o.stable)p(main,'開発ルートか許可された作業木を選択してください。 / Choose the development root or an authorized worktree.','muted');
   const group=put(main,'fieldset');
   group.disabled=!now.editable;
   put(group,'legend','K-MAD経由でAIに許可する操作 / What can AI agents do through K-MAD?');
   const note=put(group,'strong','変更後（未保存） / Proposed access (not saved)');
   function radio(parent,id){
    const label=put(parent,'label'),r=put(label,'input');
    r.type='radio';r.name='access';r.value=id;r.checked=id===key;
    put(label,'span',o.choices[id]);
    r.onchange=()=>{if(r.checked){key=id;update();}};
   }
   radio(group,'read');radio(group,'both');
   p(group,'AIアプリ自身がファイルを編集できる場合は、通常「読み取りのみ」で十分です。\nIf your AI app can edit files directly, read-only access is usually enough.');
   const scope=p(group,'戦略・実装は作成・上書き、レビューは自分の所見のみ。\nStrategy and author can create and overwrite files. Reviewers can write only their own reports.');
   const advanced=put(group,'details');
   const summary=put(advanced,'summary','詳細設定　書き込める担当を選ぶ / Advanced · Choose who can write');
   radio(advanced,'authors');radio(advanced,'reports');
   const partial=()=>key==='authors'||key==='reports';
   summary.onclick=e=>{if(partial())e.preventDefault();};
   const prep=put(main,'details');
   put(prep,'summary','事前に注意事項を読む / Read precautions');
   const info=put(prep,'div');
   p(main,'K-MAD内の提出・連絡や、AIアプリ自身の権限は変わりません。\nThis does not change submissions or messages in K-MAD, or the app’s own permissions.','muted');
   button(footer,'clear','共有を解除 / Stop sharing').disabled=now.unset||!now.editable;
   button(footer,'cancel','キャンセル / Cancel');
   const review=button(footer,'review','設定する / Review settings','primary');
   review.title='次に内容を確認します / Review before saving';
   function update(){
    if(partial())advanced.open=true;
    note.hidden=!o.path||(!changed&&now.key===key);
    scope.hidden=key!=='both';
    prep.hidden=key==='read';info.replaceChildren();
    if(prep.hidden)prep.open=false;else writing(info,key);
    review.disabled=!now.editable||!o.path||note.hidden;
   }
   update();
  }else{
   const next=put(main,'section',null,'new');
   put(next,'h2',o.clear?'現在のフォルダの共有を解除しますか？ / Stop sharing the current folder?':
    key==='read'?'このフォルダの読み取りを許可しますか？ / Allow read access to this folder?':
    'このフォルダへの書き込みを許可しますか？ / Allow writing in this folder?');
   if(!o.clear)put(next,'code',o.path);
   p(next,'変更後（未保存） / Proposed access (not saved) · '+o.permission);
   for(const change of o.changes)put(next,'p',change);
   if(o.git)p(next,'Git管理領域は対象外です。 / Git metadata is excluded.');
   p(next,'候補の有効期限は発行から120秒です。 / Valid for 120 seconds from preview.','muted');
   if(o.clear)p(main,now.legacy?
    '旧方式のスキャンを停止し、未設定にします。ファイルは削除しません。\nStops legacy scans and clears the folder. No files are deleted.':
    '読み取り共有とスキャンを停止し、書き込み許可もすべて外します。ファイルは削除しません。\nThis stops read sharing and scans and removes all write permissions. No files are deleted.');
   else{
    p(main,'管理領域・Project本体・範囲外は対象外です。 / Managed areas, the Project file and paths outside the folder are excluded.','muted');
    if(key==='read'){
     p(main,'接続を許可した担当AIが、共有範囲のファイルを読めます。K-MAD経由の書き込みはできません。\nAuthorized AI agents can read files in scope. They cannot write through K-MAD.');
     p(main,'パスワードや、AIと共有したくない情報が含まれていないことを確認してください。\nCheck that the folder contains no passwords or other information you want to keep private.','alert');
    }else writing(main,key);
   }
   button(footer,'cancel','キャンセル / Cancel');
   const apply=button(footer,'apply','了承して設定 / Agree and apply','primary');
   // A double click on the edit button must not also authorize a change.
   apply.disabled=true;setTimeout(()=>{apply.disabled=false;},350);
  }
  body.inert=false;
  document.querySelector('[data-action=cancel]').focus({preventScroll:true});
  window.scrollTo(0,0);
 });
}
module.exports={configure,current,candidate,pathKey};
