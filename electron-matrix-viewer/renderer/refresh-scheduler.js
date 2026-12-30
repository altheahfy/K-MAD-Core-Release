const identityKeys=['sessionId','routingEpoch','documentId','workspaceId','projectId'];
const expectedKeys=[...identityKeys,'documentRevision','workspaceRevision','selectionEpoch','projectRevision'];
const equal=(a,b,keys)=>!!a&&!!b&&keys.every(k=>a[k]!==undefined&&a[k]===b[k]);
export function validNotice(n){
 return !!n&&Object.keys(n).sort().join(',')==='identity,reason'&&['saved','invalidated','transition-start','transition-end'].includes(n.reason)&&
  (n.reason!=='saved'||n.identity!==null)&&
  (n.identity===null||(typeof n.identity==='object'&&Object.keys(n.identity).sort().join(',')===[...identityKeys].sort().join(',')&&
   identityKeys.every(k=>k==='routingEpoch'?Number.isInteger(n.identity[k]):typeof n.identity[k]==='string')));
}
export function refreshScheduler({read,check,apply,invalidate=()=>{},state=()=>{},visible=()=>true,timeout=30000,debounce=150}){
 let pending=0,running=false,closed=false,epoch=0,baseline=null,timer=null,failed=true,waiters=[];
 let lastFull=null,lastCheck=null;
 let navigationSuspended=false,recoverNavigation=false;
 const announce=(phase,error)=>state({phase,error,lastFull,lastCheck});
 function settle(){const list=waiters;waiters=[];list.forEach(f=>f());}
 async function bounded(fn){let t;try{return await Promise.race([Promise.resolve().then(fn),new Promise((_,reject)=>{t=setTimeout(()=>reject(Error('READ_TIMEOUT — 再Openが必要な場合があります')),timeout);})]);}finally{clearTimeout(t);}}
 async function drain(){
  if(closed||running||!pending||(navigationSuspended&&!recoverNavigation))return;
  if(!visible()){settle();return;}
  clearTimeout(timer);timer=null;running=true;
  const mode=pending,g=epoch,recovering=navigationSuspended&&recoverNavigation;pending=0;recoverNavigation=false;
  try{
   let full=recovering||mode===2||!baseline?.expected;
   if(!full){
    announce('checking');
    const next=await bounded(()=>check(baseline.expected));
    if(closed||g!==epoch||!visible())return;
    const boundary=next?.ok&&(!equal(next.expected,baseline.expected,identityKeys)||
      !equal(next.authorization,baseline.authorization,['installationId','revision']))||
      ['ROUTE_STALE','AUTHORIZATION_STALE','NO_PROJECT'].includes(next?.error?.code);
    if(boundary){baseline=null;failed=true;invalidate('discard');full=true;}
    else if(!next?.ok)throw Error(next?.error?.code||'READ_FAILED');
    else if(!equal(next.expected,baseline.expected,expectedKeys)){
     failed=true;invalidate('retain');announce('available');return;
    }else if(failed){failed=false;apply(baseline);}
   }
   if(closed||g!==epoch||!visible())return;
   if(full){
    failed=true;
    invalidate(recovering?'discard':'retain');announce('reading');
    const next=await bounded(read);
    if(closed||g!==epoch||!visible())return;
    // The existing private view endpoint refuses reads while main is transitioning.
    // Only a completed response other than that refusal can recover a lost end notice.
    if(recovering&&next?.error?.code!=='PROJECT_TRANSITION')navigationSuspended=false;
    if(!next?.ok){
     if(['ROUTE_STALE','AUTHORIZATION_STALE','NO_PROJECT'].includes(next?.error?.code)){baseline=null;invalidate('discard');}
     throw Error(next?.error?.code||'READ_FAILED');
    }
    baseline=next;failed=next.progressCurrent===false;
    apply(next);
    if(closed||g!==epoch)return;
    if(failed){announce('error',next.progressError?.code||next.designError?.code||next.executionError?.code||'STALE');}
    else{lastFull=new Date().toISOString();lastCheck=lastFull;if(pending!==2)announce('idle');}
   }else{lastCheck=new Date().toISOString();if(pending!==2)announce('idle');}
  }catch(e){
   if(!closed&&g===epoch){failed=true;invalidate(baseline?'retain':'discard');announce('error',e.message||String(e));}
  }finally{
   running=false;
   if(!closed&&pending&&visible()&&(!navigationSuspended||recoverNavigation))void drain();else settle();
  }
 }
 function request(full=false,recover=false){
  if(closed)return Promise.resolve();
  pending=Math.max(pending,full?2:1);
  if(recover&&navigationSuspended)recoverNavigation=true;
  if(full){epoch++;failed=true;invalidate(navigationSuspended?'discard':'retain');announce(navigationSuspended?'transition':'reading');}
  const promise=new Promise(resolve=>waiters.push(resolve));
  if(full)void drain();else{clearTimeout(timer);timer=setTimeout(drain,debounce);}
  return promise;
 }
 return {
  request,
  notice(n){
   if(!validNotice(n))return request(true); // unknown is invalidation, never saved
   if(n.reason==='transition-start'){
    navigationSuspended=true;recoverNavigation=false;epoch++;failed=true;baseline=null;pending=2;
    clearTimeout(timer);invalidate('discard');announce('transition');return Promise.resolve();
   }
   if(n.reason==='transition-end'){navigationSuspended=false;recoverNavigation=false;return request(true);}
   if(n.reason==='saved'&&baseline?.expected&&!equal(n.identity,baseline.expected,identityKeys))return request(false);
   return request(true);
  },
  hidden(){epoch++;pending=Math.max(pending,1);clearTimeout(timer);},
  close(){closed=true;epoch++;pending=0;clearTimeout(timer);settle();},
 };
}
