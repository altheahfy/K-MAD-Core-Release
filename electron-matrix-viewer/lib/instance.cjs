'use strict';
const fs=require('node:fs');
const path=require('node:path');
const {spawnSync}=require('node:child_process');
const root=path.resolve(__dirname,'../..');
const same=(a,b)=>path.isAbsolute(a)&&path.normalize(a).toLowerCase()===path.normalize(b).toLowerCase();
function check(ok){if(!ok)throw Error('SETUP_REQUIRED');}
function exists(p){
 try{fs.lstatSync(p);return true;}catch(e){if(e.code==='ENOENT')return false;throw e;}
}
function inspect(app){
 if(process.platform!=='win32')return null;
 const home=app.getPath('home');
 const marker=exists(path.join(root,'.kmad-instance','identity.json'));
 const python=path.join(root,'.venv','Scripts','python.exe');
 // Preserve standalone, unregistered viewers without a Python installation.
 if(!marker&&!exists(python)&&!exists(path.join(home,'.kmad-core','instances')))return null;
 const child=spawnSync(python,['-I','-B','-m','kmad_core.project_instance'],{
  cwd:root,windowsHide:true,encoding:'utf8',timeout:10000,maxBuffer:65536
 });
 check(!child.error&&child.status===0);
 const b=JSON.parse(child.stdout);
 if(b?.previewSource){
  check(!marker&&b.slot==='preview'&&same(b.installRoot,root));
 }else check(marker===Boolean(b));
 if(b)check(same(b.installRoot,root));
 return b;
}
function preparePreview(app,args){
 check(process.platform==='win32'&&args.length===0);
 const install=path.join(process.resourcesPath,'core');
 const python=path.join(install,'python','python.exe');
 const child=spawnSync(python,['-I','-B','-m','kmad_core.project_instance','--prepare-preview'],{
  cwd:install,windowsHide:true,encoding:'utf8',timeout:15000,maxBuffer:65536
 });
 check(!child.error&&child.status===0);
 const instance=JSON.parse(child.stdout);
 const uuid=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
 check(instance.schemaVersion===1&&instance.slot==='preview'&&uuid.test(instance.instanceId)
       &&same(instance.installRoot,install)&&path.isAbsolute(instance.userData)&&path.isAbsolute(instance.sessionPath));
 for(const [key,value] of [['userData',instance.userData],['sessionData',path.join(instance.userData,'session')]]){
  app.setPath(key,value);
  check(same(app.getPath(key),value));
 }
 check(app.requestSingleInstanceLock());
 return {state:'ENTRY',python,instance};
}
function activate(app,b,args){
 if(!b)return;
 const uuid=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
 check(!args.length&&b.schemaVersion===1&&uuid.test(b.instanceId));
 let base;
 if(b.slot==='preview'&&b.previewSource===true){
  const sourceBase=path.join(app.getPath('home'),'.kmad-core-preview-source');
  const relative=path.relative(sourceBase,b.userData).split(path.sep);
  check(relative.length===4&&/^[a-f0-9]{64}$/.test(relative[0])&&
    relative[1]==='instances'&&relative[2]===b.instanceId&&relative[3]==='electron');
  base=path.join(sourceBase,...relative.slice(0,-1));
  check(/^kmad-common-preview-[a-f0-9]{8}$/.test(b.serverName));
 }else{
  check(['stable','development'].includes(b.slot));
  base=path.join(app.getPath('home'),'.kmad-core','instances',b.slot,b.instanceId);
  check(/^kmad-common-[sd]-[a-f0-9]{8}$/.test(b.serverName)&&b.serverName[12]===b.slot[0]);
 }
 check(same(b.userData,path.join(base,'electron'))&&same(b.sessionPath,path.join(base,'runtime','project-session.json')));
 for(const [key,p] of [['userData',b.userData],['sessionData',path.join(b.userData,'session')]]){
  app.setPath(key,p);check(same(app.getPath(key),p));
 }
 check(app.requestSingleInstanceLock());
}
function localGuide(instance,language='ja'){
 if(!instance)return '';
 if(language==='en')return 'Start the intended Core and select the project before connecting to '+instance.serverName+
  ' in the AI client. After restarting Core, verify the installation, role, and project using connection_check and a fresh tool list. If the old bridge returns ROUTE_STALE, reconnect only the affected MCP server.';
 return '先に対象のCoreを起動し、Projectを選んでからAIクライアントで '+instance.serverName+
  ' に接続してください。Core再起動後は対象AIの connection_check と最新の一覧で設置ID・役割・Projectを照合します。'+
  '接続確認自体が旧ブリッジの ROUTE_STALE で失敗する場合は対象MCPだけを再接続します。';
}
module.exports={inspect,activate,preparePreview,same,localGuide};
