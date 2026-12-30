export function model(body){const cells=new Map(body.definition.cells.map(c=>[c.key,c]));const counts={achieved:0,gap:0,unassessed:0,missing:0,orphans:0};for(const key of cells.keys()){const r=body.assessment.cells[key];if(r)counts[r.status]++;else counts.missing++;}const orphans=Object.entries(body.assessment.cells).filter(([key])=>!cells.has(key));counts.orphans=orphans.length;return {body,cells,counts,orphans};}
export function display(v){if(v&&typeof v==='object'&&Object.keys(v).length===1&&typeof v.integerDecimal==='string')return v.integerDecimal;return typeof v==='string'?v:JSON.stringify(v,null,2);}

// Render the validated content values, not their transport envelope. All values
// enter text nodes; dictionaries/dataclasses retain source order and field names.
export function contentView(value){
 const make=(tag,text)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;return el;};
 const root=make('div');root.className='definition-content';
 function visit(v,parent){
  if(v.kind==='string'){parent.append(make('pre',v.value===''?'空の値':v.value));return;}
  if(['null','bool','int','float'].includes(v.kind)){
   const labels={null:'null',bool:'真偽値',int:'整数',float:'実数'};
   const line=make('p');line.append(make('span',labels[v.kind]+'：'),make('span',v.kind==='null'?'値なし':String(v.value)));parent.append(line);return;
  }
  if(v.kind==='list'||v.kind==='tuple'){
   parent.append(make('p',(v.kind==='list'?'リスト':'タプル')+'（'+v.items.length+'項目）'));
   const list=make('ol');v.items.forEach(item=>{const li=make('li');visit(item,li);list.append(li);});parent.append(list);return;
  }
  if(v.kind==='dataclass'){
   const info=make('details');info.className='content-type';info.append(make('summary','データ型'),make('pre',v.type));parent.append(info);
  }
  const entries=v.kind==='dict'?v.entries:v.fields;
  if(!entries.length)parent.append(make('p','項目なし'));
  for(const [key,item] of entries){const group=make('section');group.append(make('h4',key));visit(item,group);parent.append(group);}
 }
 visit(value,root);return root;
}

export function planObservationRows(observations, request){
 if(!Array.isArray(observations))return [['観測','形式を確認できません']];
 if(!observations.length)return [['観測','未観測']];
 const rows=[];
 for(const item of observations){
  if(typeof item==='string'){rows.push(['観測',item]);continue;}
  if(typeof item?.claim!=='string'||!Array.isArray(item.refs)){rows.push(['観測','形式を確認できません']);continue;}
  rows.push(['観測',item.claim]);
  for(const ref of item.refs){
   const type=ref?.kind==='proposal'?'Plan':ref?.kind==='observation'?'保存済み観測':
    !ref?.kind && typeof ref?.acceptedBasisDigest==='string'?'採用Outcome':null;
   if(!type||typeof ref.id!=='string'||!Number.isInteger(ref.revision)){rows.push(['根拠','参照を確認できません']);continue;}
   rows.push(['根拠',type+' '+ref.id+' rev'+ref.revision]);
   const source=ref.kind==='observation' && request?.evidence?.find(e=>e.ref.digest===ref.digest && e.ref.id===ref.id && e.ref.revision===ref.revision)?.content?.content;
   if(source)rows.push(['出所',source.provenance+' / '+source.source]);
  }
 }
 return rows;
}


export function scanObservationRows(record){
 const content=record?.content, scan=content?.scan;
 if(!scan)return [];
 if(scan.version!==1)return [['Source Scan','未対応の観測形式 — 現在有効と判断できません']];
 const t=scan.target||{}, coverage=scan.coverage||{}, result=scan.result||{};
 return [['出所',content.provenance==='host'?'Hostが取得したfact（意味判断・本人承認ではありません）':'Agentの主張'],
  ['取得状態',content.availability==='available'&&result.complete?'指定scopeの取得完了（網羅性の証明ではありません）':'部分観測・未確認'],
  ['現在性','取得時の対象版。正式効果の前にHostが再検査します'],
  ['対象・出所',content.source],['観測scope',content.scope],['観測時刻',content.observedAt],
  ['検索',scan.request],['ツール',result.tool],['Target context',t],
  ['raw差分',t.rawDifference?{...t.rawDifference,意味:'scope内raw bytes対index。EOLのみの差を別記。Git status/達成判定ではありません'}:'非Gitまたは未確認'],
  ['対象ファイルと版',coverage.inventory],['除外',coverage.excluded],['未観測',coverage.skipped],
  ['結果',result.matches],['限界',content.limitations]];
}
