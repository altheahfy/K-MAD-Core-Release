export function observationRefs(value, found=new Map()) {
 if(Array.isArray(value)){for(const v of value)observationRefs(v,found);}
 else if(value&&typeof value==='object'){
  if(value.kind==='observation'&&typeof value.digest==='string'&&typeof value.id==='string'&&Number.isInteger(value.revision))found.set(value.digest,{kind:value.kind,id:value.id,revision:value.revision,digest:value.digest});
  else for(const v of Object.values(value))observationRefs(v,found);
 }
 return [...found.values()];
}
export async function readEvidencePage(api,expected,reference,offset=0,contentDigest=null){
 const readPage={offset};if(contentDigest)readPage.contentDigest=contentDigest;
 const r=await api({expected,reference,readPage});
 if(!r.ok)throw new Error(r.error?.code||'READ_FAILED');
 const p=r.executionData.page;
 if(!p||p.offset!==offset||(contentDigest&&p.contentDigest!==contentDigest))throw new Error('STALE');
 return {...p,targetBinding:r.executionData.targetBinding};
}
export function evidencePanel(parent,api,expected,refs){
 const node=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
 const section=node('details');section.append(node('summary','観測の根拠を開く（Plan / Design・履歴）'));
 const links=node('div'),viewer=node('section'),history=node('div');section.append(links,viewer,history);parent.append(section);
 let selection=0;
 function button(parent,label,fn){const b=node('button',label);b.type='button';b.onclick=fn;parent.append(b);return b;}
 function link(parent,ref,summary){
  button(parent,ref.id+' r'+ref.revision,()=>open(ref));
  if(summary)parent.append(node('pre',JSON.stringify(summary,null,2)));
 }
 async function open(ref){
  const selected=++selection;let digest=null,offsets=[0],index=0;
  async function show(offset){
   viewer.replaceChildren(node('p','取得中'));
   try{
    const p=await readEvidencePage(api.evidencePage,expected,ref,offset,digest);
    if(selected!==selection||!section.isConnected)return;
    digest=p.contentDigest;
    viewer.replaceChildren(node('h4','保存済み観測（現在性の保証ではありません）'),node('pre',JSON.stringify(ref,null,2)),
     node('p','Host取得とAI申告はprovenanceで区別。runtime移動後は旧scanを再取得してください。'),
     node('pre',JSON.stringify(p.targetBinding??'binding比較なし（旧観測）',null,2)),
     node('p',`${p.offset} / ${p.totalBytes} bytes · ${p.complete?'末尾':'続きあり'}`),node('pre',p.text));
    if(index>0)button(viewer,'前のページ',()=>{index--;show(offsets[index]);});
    if(p.nextOffset!==null)button(viewer,'次のページ',()=>{index++;offsets[index]=p.nextOffset;show(p.nextOffset);});
   }catch(e){if(selected===selection)viewer.replaceChildren(node('p','読取失敗：'+e.message+'。画面を更新して同じ参照を開き直してください。'));}
  }
  await show(0);
 }
 for(const ref of refs)link(links,ref);
 let cursor=null;
 const more=button(history,'観測履歴を読む',async()=>{
  more.disabled=true;
  try{
   const r=await api.evidenceHistory({expected,cursor});if(!r.ok)throw new Error(r.error?.code||'READ_FAILED');
   const page=r.executionData;history.replaceChildren(more);
   for(const item of page.observations||[])link(history,item.ref,item.summary);
   cursor=page.nextCursor;more.textContent=cursor===null?'履歴の末尾':'次の履歴ページ';more.disabled=cursor===null;
  }catch(e){history.append(node('p',e.message));more.disabled=false;}
 });
}
