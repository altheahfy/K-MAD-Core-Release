'use strict';

const path = require('node:path');
const { preferences } = require('./preferences.cjs');

function valid(language) {
  return language === 'ja' || language === 'en';
}

function createDisplayLanguage(store, onError) {
  let language = 'ja';
  let pending;
  let latestRequest = 0;
  let confirmations = 0;
  let writes = Promise.resolve();
  let loadFailed = false;
  const listeners = new Set();
  const ready = store.read().then(value => {
    if (valid(value.displayLanguage)) language = value.displayLanguage;
  }, () => {
    loadFailed = true;
  });

  function schedule(request) {
    writes = writes.catch(() => {}).then(async () => {
      await ready;
      if (request.id !== latestRequest) return;
      if (confirmations) {
        pending = request;
        return;
      }
      const next = request.language;
      if (next === language && !loadFailed) return;
      try {
        await store.update({ displayLanguage: next });
      } catch {
        onError(language);
        return;
      }
      loadFailed = false;
      language = next;
      for (const notify of listeners) notify(language);
    });
    return writes;
  }

  function select(next) {
    if (valid(next)) return schedule({ id: ++latestRequest, language: next });
  }

  return {
    ready,
    get language() { return language; },
    get loadFailed() { return loadFailed; },
    select,
    subscribe(notify) {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    async hold() {
      await writes;
      confirmations += 1;
      let released = false;
      return () => {
        if (released) return;
        released = true;
        confirmations -= 1;
        if (!confirmations && pending !== undefined) {
          const next = pending;
          pending = undefined;
          return schedule(next);
        }
      };
    },
    menuItem() {
      return {
        id: 'display-language',
        label: '日本語 / English',
        submenu: [['ja', '日本語'], ['en', 'English']].map(([key, label]) => ({
          type: 'checkbox',
          label,
          checked: language === key,
          click(item) {
            item.checked = language === key;
            return select(key);
          },
        })),
      };
    },
  };
}

let current;
const rendererWindows = new Map();
let installed = false;

function displayLanguage() {
  if (current) return current;
  const { app, dialog } = require('electron');
  const store = preferences(path.join(app.getPath('userData'), 'project-preferences.json'));
  current = createDisplayLanguage(store, language => {
    const message = language === 'en'
      ? 'Could not save the display language. Check the settings and try again.'
      : '表示言語を保存できませんでした。設定を確認してもう一度選んでください。';
    void dialog.showMessageBox({ type: 'warning', message }).catch(() => {});
  });
  return current;
}

function registerLanguageWindow(window, url) {
  const { ipcMain } = require('electron');
  if (!installed) {
    ipcMain.handle('kmad:display-language', (event, ...args) => {
      const entry = rendererWindows.get(event.sender.id);
      if (args.length || !entry?.valid(event.senderFrame)) throw new Error('READ_DENIED');
      return displayLanguage().language;
    });
    installed = true;
  }
  const contents = window.webContents;
  const id = contents.id;
  const validFrame = frame => {
    if (window.isDestroyed() || contents.isDestroyed()) return false;
    const main = contents.mainFrame;
    return !!frame && !!main && !frame.isDestroyed() && !main.isDestroyed()
      && frame.processId === main.processId && frame.routingId === main.routingId
      && frame.url === url && contents.getURL() === url;
  };
  rendererWindows.set(id, { valid: validFrame });
  const unsubscribe = displayLanguage().subscribe(language => {
    if (!window.isDestroyed() && !contents.isDestroyed() && validFrame(contents.mainFrame)) {
      contents.send('kmad:display-language-changed', language);
    }
  });
  window.once('closed', () => {
    unsubscribe();
    rendererWindows.delete(id);
  });
}

module.exports = { createDisplayLanguage, displayLanguage, registerLanguageWindow };
