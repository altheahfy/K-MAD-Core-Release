import {model,display,contentView} from './model.js';
import {initializeDisplay,localize} from './display-text.mjs';
await initializeDisplay();
if(await window.kmadProject?.mode()){await import('./project-ui.js');}else if(await window.kmadDraft?.mode()){await import("./draft-ui.js");}else{
const $=id=>document.getElementById(id);let generation=0,current=null,selected=null;
const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
function clearSummary(){
 $('counts').hidden=true;
 for(const id of ['count-active','count-achieved','count-gap','count-unassessed'])$(id).textContent='';
 $('counts').querySelector('.summary-aux').textContent='';
}
function renderSummary(view){
 const c=view.counts;
 for(const [id,value] of [['count-active',view.cells.size],['count-achieved',c.achieved],['count-gap',c.gap],['count-unassessed',c.unassessed]])$(id).textContent=String(value);
 $('counts').querySelector('.summary-aux').textContent=`Assessmentなし ${c.missing} / orphan ${c.orphans}`;
 $('counts').hidden=false;
}
function field(parent,label,value){parent.append(node('h3',label),node('pre',typeof value==='string'&&value===''?'空の保存値':display(value)));}
function record(parent,r){if(!r){parent.append(node('p','Assessmentなし'));return;}for(const k of ['status','gap','reason','revision','actor','updatedAt'])field(parent,k,r[k]);}
function select(key){selected=key;const c=current.cells.get(key),out=$('detail');out.replaceChildren();field(out,'key / title',key+'\n'+c.title);record(out,current.body.assessment.cells[key]);const details=node('details');details.open=true;details.append(node('summary','定義の内容'),contentView(c.content));out.append(details);document.querySelectorAll('[data-key]').forEach(b=>b.classList.toggle('selected',b.dataset.key===key));}
function render(body){current=model(body);const table=node('table'),head=node('thead'),tr=node('tr');tr.append(node('th','要素 / プロセス'));for(const p of body.definition.processes){const th=node('th',p.id+'\n'+p.name);th.scope='col';tr.append(th);}head.append(tr);table.append(head);const tbody=node('tbody');
 for(const e of body.definition.elements){const row=node('tr'),th=node('th',e.id+'\n'+e.name);th.scope='row';row.append(th);for(const p of body.definition.processes){const td=node('td'),key=e.id+'×'+p.id;if(current.cells.has(key)){const r=body.assessment.cells[key],label=r?({achieved:'achieved / 達成',gap:'gap / 課題あり',unassessed:'unassessed / 未評価'}[r.status]):'Assessmentなし',b=node('button',label,r?.status??'missing');b.dataset.key=key;b.setAttribute('aria-label',key+' '+label);b.onclick=()=>select(key);td.append(b);}else td.append(node('span','対象外'));row.append(td);}tbody.append(row);}table.append(tbody);$('matrix').replaceChildren(table);
 const c=current.counts;renderSummary(current);
 $('orphans').hidden=!c.orphans;const orphan=$('orphans').querySelector('div');orphan.replaceChildren();for(const [key,r] of current.orphans){const d=node('details');d.append(node('summary',key));record(d,r);orphan.append(d);}
 if(selected&&current.cells.has(selected))select(selected);else{if(selected)$('detail').textContent='選択したCellは現在の定義にありません';selected=null;}
}
async function refresh(){const gen=++generation;current=null;$('refresh').disabled=true;$('status').textContent='LOADING — 取得中';$('status').className='';$('matrix').replaceChildren();$('detail').textContent='Cellを選んで根拠を確認';clearSummary();$('orphans').hidden=true;
 try{const r=await window.kmad.read();if(gen!==generation)return;if(r.diagnostic==='BUSY')return;$('fixture').hidden=!r.fixtureBanner;$('fixture').textContent=r.fixtureBanner||'';if(r.fixtureBanner)document.title=r.fixtureBanner;
 $('connection').hidden=!r.expectedIdentity;$('connection').querySelector('summary').textContent=r.expectedIdentity?'設定した読取接続: '+r.expectedIdentity.instanceId+' — 接続情報':'接続情報';$('identity').textContent=r.expectedIdentity?'設定した読取接続\n'+JSON.stringify(r.expectedIdentity,null,2):'';
 if(r.kind==='unconfigured'){localize($('status'),'noProject');$('matrix').append(localize(node('p'),'noConnection'),localize(node('p'),'launchHelp'));$('refresh').hidden=true;return;}
 if(r.kind==='failure')throw new Error(r.diagnostic);
 if(r.body.currentness==='ERROR')throw new Error(r.body.error.code);
 $('status').textContent=r.body.currentness+'（取得時） · '+r.observedAt+(r.body.currentness==='NON_CURRENT'?' — 定義との対応確認が必要 / '+r.body.binding.mismatch:'');$('status').className=r.body.currentness==='NON_CURRENT'?'warning':'';
 $('identity').textContent+='\n観測identity\n'+JSON.stringify(r.body.identity,null,2)+'\nbinding\n'+JSON.stringify(r.body.binding,null,2);render(r.body);
 }catch(e){if(gen!==generation)return;clearSummary();$('status').className='error';$('status').textContent=e.message==='CONFIG_ERROR'?'CONFIG_ERROR — 接続設定を読み取れません。設定を確認して再起動してください。':'ERROR — '+e.message;}
 finally{if(gen===generation)$('refresh').disabled=false;}}
$('refresh').onclick=refresh;refresh();

}
