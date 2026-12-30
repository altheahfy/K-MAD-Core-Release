'use strict';
const {app,protocol}=require('electron');const {load}=require('./lib/config.cjs');
protocol.registerSchemesAsPrivileged([{scheme:'kmad-app',privileges:{standard:true,secure:true}}]);
// Development Electron supplies executable and application path. All remaining
// arguments are application arguments; unknown switches are not silently removed.
const args=process.argv.slice(app.isPackaged?1:2);
const {inspect,activate,preparePreview}=require('./lib/instance.cjs');
let connection;
try{
 if(app.isPackaged){
  connection=preparePreview(app,args);
 }else{
  const instance=inspect(app);
  activate(app,instance,args);
  connection=load(args);
  if(instance)connection.instance=instance;
 }
}catch{
 require('electron').dialog.showErrorBox('Coreを起動できません（SETUP_REQUIRED）',
  '同じ版がすでに開いていないか確認してください。開いていない場合は、正しい起動先と設置登録、専用フォルダ、準備操作の完了を確認してください。登録ファイルを削除しないでください。');
 app.exit(1);
 return;
}
app.whenReady().then(()=>require('./lib/window.cjs').createWindow(connection)).catch(()=>{console.error('WINDOW_FAILED');app.exit(1);});
app.on('window-all-closed',()=>app.quit());
