'use strict';

const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {BrowserWindow,screen} = require('electron');

const page = path.join(__dirname, '../renderer/plan-fix.html');
const url = pathToFileURL(page).href;

async function confirmPlan(parent, options, signal) {
  if (signal.aborted || parent.isDestroyed()) return {response: 1};
  const long=!!options.planAgreement;
  const bounds=parent.getContentBounds?.();
  const area=bounds&&screen?.getDisplayMatching(bounds)?.workArea;
  const width=Math.min(long?760:620,area?.width||760),height=Math.min(long?670:390,area?.height||670);
  const position=area?{
    x:Math.max(area.x,Math.min(area.x+area.width-width,Math.round(bounds.x+(bounds.width-width)/2))),
    y:Math.max(area.y,Math.min(area.y+area.height-height,Math.round(bounds.y+(bounds.height-height)/2))),
  }:{};
  const window = new BrowserWindow({
    parent, modal: true, show: false, width, height, ...position,
    minWidth: Math.min(440,width), minHeight: Math.min(360,height), autoHideMenuBar: true,
    webPreferences: {sandbox: true, contextIsolation: true, nodeIntegration: false}
  });
  const cancel = () => { if (!window.isDestroyed()) window.destroy(); };
  const closed = new Promise(resolve => window.once('closed', () => resolve(1)));
  window.webContents.setWindowOpenHandler(() => ({action: 'deny'}));
  window.webContents.on('will-navigate', event => event.preventDefault());
  window.webContents.on('render-process-gone', cancel);
  signal.addEventListener('abort', cancel, {once: true});
  try {
    if (signal.aborted) return {response: 1};
    await window.loadFile(page);
    if (window.webContents.getURL() !== url) throw Error('INVALID_CONFIRMATION_TARGET');
    const model = {title: options.message, conditions: options.detail, ...options.planAgreement};
    const english = options.language === 'en';
    await window.webContents.executeJavaScript(`(() => {
      const model = ${JSON.stringify(model)};
      for (const [name, text] of Object.entries(model)) document.getElementById(name).textContent = text;
      if(!${long}){
        for(const name of ['status','agreementText','reflectionText']){
          const node=document.getElementById(name);
          if(node.previousElementSibling)node.previousElementSibling.hidden=true;
          node.hidden=true;
        }
      }
      if(!${long})document.title=${english}?'Confirm decision':'承認の確認';
      if (${english}) {
        document.documentElement.lang = 'en';
        if (${long}) document.title = 'Confirm Plan FIX';
        document.querySelector('main').setAttribute('aria-label', ${long} ? 'Plan agreement, reflection and conditions' : 'Decision conditions');
        const headings = ['Binding for this revision', 'Agreement recorded by Strategy', 'Reflection recorded by Author', 'Conditions'];
        document.querySelectorAll('main h2').forEach((heading, index) => { heading.textContent = headings[index]; });
      }
      document.getElementById('fix').textContent = ${JSON.stringify(options.buttons[0])};
      document.getElementById('cancel').textContent = ${JSON.stringify(options.buttons[1])};
      window.planFixDecision = new Promise(resolve => {
        for (const [id, answer] of [['fix', 0], ['cancel', 1]]) {
          document.getElementById(id).addEventListener('click', event => {
            if (event.isTrusted) resolve(answer);
          });
        }
        window.addEventListener('keydown', event => {
          if (event.isTrusted && event.key === 'Escape') resolve(1);
        });
      });
      document.getElementById('cancel').focus();
    })()`);
    if (signal.aborted) return {response: 1};
    window.show();
    const response = await Promise.race([
      window.webContents.executeJavaScript('window.planFixDecision').catch(() => 1),
      closed
    ]);
    return {response: response === 0 && !signal.aborted ? 0 : 1};
  } catch (error) {
    if (signal.aborted || window.isDestroyed()) return {response: 1};
    throw error;
  } finally {
    signal.removeEventListener('abort', cancel);
    cancel();
  }
}

module.exports = {confirmPlan};
