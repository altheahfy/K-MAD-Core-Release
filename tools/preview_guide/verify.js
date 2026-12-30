(() => {
  'use strict';

  const fields = [...document.querySelectorAll('[data-verify]')].map(box => ({
    box,
    kind: box.dataset.verify,
    input: box.querySelector('input'),
    choose: box.querySelector('[data-choose]'),
    cancel: box.querySelector('[data-cancel]'),
    status: box.querySelector('[data-status]'),
    firstZip: box.querySelector('[data-first-zip]'),
  }));
  const kinds = ['zip', 'exe'];
  const expected = Object.fromEntries(kinds.map(kind => {
    const panels = fields.filter(field => field.kind === kind);
    const values = panels.map(({ box }) => ({
      digest: box.dataset.digest,
      size: Number(box.dataset.size),
    }));
    const first = values[0];
    const valid = first && panels.length === 2 && /^[0-9a-f]{64}$/.test(first.digest)
      && Number.isSafeInteger(first.size) && first.size > 0
      && values.every(value => value.digest === first.digest && value.size === first.size);
    return [kind, valid ? first : null];
  }));
  const supported = window.isSecureContext && typeof window.crypto?.subtle?.digest === 'function'
    && typeof window.FileReader === 'function' && expected.zip && expected.exe;
  const maxBytes = supported ? Math.max(expected.zip.size, expected.exe.size) : 0;
  const slots = {
    zip: { number: 0, result: 'idle', reason: '', name: '' },
    exe: { number: 0, result: 'idle', reason: '', name: '', zipNumber: null },
  };
  let pending = null;
  let active = null;

  const notice = document.getElementById('drop-notice');
  const verified = kind => slots.zip.result === 'match' && (kind === 'zip'
    || (slots.exe.result === 'match' && slots.exe.zipNumber === slots.zip.number));

  function render() {
    for (const { box, kind, choose, cancel, status, firstZip } of fields) {
      const slot = slots[kind];
      const locked = kind === 'exe' && !verified('zip');
      const label = supported ? (locked ? 'locked' : slot.result) : 'unavailable';
      choose.disabled = !supported || locked;
      cancel.disabled = !supported || locked || !['checking', 'match'].includes(slot.result);
      box.dataset.enabled = String(!choose.disabled);
      if (firstZip) firstZip.hidden = !supported || !locked;
      status.dataset.state = label;
      const reason = !locked && slot.reason ? box.dataset[slot.reason] : '';
      const name = !locked && slot.name ? ' ' + slot.name + '.' : '';
      const nextText = box.dataset[label] + name + (reason ? ' ' + reason : '');
      if (status.textContent !== nextText) status.textContent = nextText;
    }
    for (const item of document.querySelectorAll('[data-after]')) {
      item.hidden = !verified(item.dataset.after);
    }
    for (const item of document.querySelectorAll('[data-before]')) {
      item.hidden = verified(item.dataset.before);
    }
  }

  function clear(kind, result = 'idle', reason = '') {
    const slot = slots[kind];
    slot.number++;
    slot.result = result;
    slot.name = '';
    slot.reason = reason;
    slot.zipNumber = null;
    for (const field of fields) {
      if (field.kind === kind) field.input.value = '';
    }
    if (pending?.kind === kind) pending = null;
    if (active?.kind === kind && active.reader?.readyState === FileReader.LOADING) {
      active.reader.abort();
    }
    if (kind === 'zip') clear('exe');
  }

  function current(job) {
    return slots[job.kind].number === job.number && (job.kind === 'zip'
      || (verified('zip') && slots.zip.number === job.zipNumber));
  }

  function read(job) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      job.reader = reader;
      function finish(error) {
        reader.onload = reader.onerror = reader.onabort = null;
        job.reader = null;
        if (error) reject(error);
        else resolve(reader.result);
      }
      reader.onload = () => finish();
      reader.onerror = () => finish(reader.error || new Error('Read failed'));
      reader.onabort = () => finish(new Error('Cancelled'));
      try {
        reader.readAsArrayBuffer(job.file);
      } catch (error) {
        finish(error);
      } finally {
        job.file = null;
      }
    });
  }

  async function runNext() {
    if (active || !pending) return;
    const job = pending;
    active = job;
    pending = null;
    try {
      const data = await read(job);
      if (!current(job)) return;
      const digest = await crypto.subtle.digest('SHA-256', data);
      if (!current(job)) return;
      const hex = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
      const slot = slots[job.kind];
      slot.result = hex === expected[job.kind].digest ? 'match' : 'mismatch';
      slot.zipNumber = job.zipNumber;
    } catch {
      if (current(job)) {
        slots[job.kind].result = 'unverified';
        slots[job.kind].reason = 'readError';
      }
    } finally {
      active = null;
      render();
      // Wait until the completed reader/digest frame leaves scope before another file.
      if (pending) queueMicrotask(runNext);
    }
  }

  function specify(kind, files, directory = false) {
    if (!supported || (kind === 'exe' && !verified('zip'))) return;
    notice.hidden = true;
    // Copy the File handles before clearing the input's live FileList.
    const file = files.length === 1 ? files[0] : null;
    clear(kind);
    const slot = slots[kind];
    if (file) slot.name = file.name;
    let reason = '';
    if (!file || directory) reason = 'wrongCount';
    else if (!file.name.toLowerCase().endsWith('.' + kind)) reason = 'wrongType';
    else if (file.size > maxBytes) reason = 'tooLarge';

    if (reason) {
      slot.result = 'unverified';
      slot.reason = reason;
      render();
      return;
    }
    slot.result = 'checking';
    pending = { kind, number: slot.number, zipNumber: slots.zip.number, file, reader: null };
    render();
    void runNext();
  }

  for (const { kind, choose, cancel, input } of fields) {
    choose.addEventListener('click', () => {
      notice.hidden = true;
      clear(kind, 'unverified', 'pickedNothing');
      render();
      input.click();
    });
    input.addEventListener('change', () => specify(kind, input.files));
    input.addEventListener('cancel', () => {
      clear(kind, 'unverified', 'pickedNothing');
      render();
    });
    cancel.addEventListener('click', () => {
      clear(kind, 'unverified', 'pickedNothing');
      render();
      choose.focus();
    });
  }

  const isFileDrag = event => Array.from(event.dataTransfer?.types ?? []).includes('Files')
    || Boolean(event.dataTransfer?.files.length);
  window.addEventListener('dragover', event => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    // Accept delivery of the drop even outside a box so it can be suppressed and explained.
    event.dataTransfer.dropEffect = 'copy';
  }, true);
  window.addEventListener('drop', event => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    const field = event.target.closest?.('[data-verify]');
    if (!field) {
      clear('zip');
      for (const paragraph of notice.querySelectorAll('p')) {
        const language = paragraph.lang;
        paragraph.replaceChildren();
        const zipField = document.getElementById(language + '-verify-zip').querySelector('[data-verify]');
        const link = document.createElement('a');
        link.href = '#' + language + '-verify-zip';
        link.textContent = zipField.dataset.step;
        paragraph.append(zipField.dataset.outside + ' ', link);
      }
      notice.hidden = false;
      render();
      return;
    }
    const items = Array.from(event.dataTransfer.items || []);
    const directory = items.some(item => item.kind === 'file' && item.webkitGetAsEntry?.()?.isDirectory);
    specify(field.dataset.verify, event.dataTransfer.files, directory);
  }, true);

  function reset() {
    notice.hidden = true;
    clear('zip');
    render();
  }

  window.addEventListener('pagehide', reset);
  window.addEventListener('pageshow', event => {
    if (event.persisted) reset();
  });
  render();
})();
