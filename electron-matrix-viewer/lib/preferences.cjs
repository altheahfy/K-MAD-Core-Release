'use strict';

const fs = require('node:fs/promises');
const { randomUUID } = require('node:crypto');

const stores = new Map();

function preferences(file) {
  if (stores.has(file)) return stores.get(file);

  async function read() {
    let raw;
    try {
      raw = await fs.readFile(file, 'utf8');
    } catch (error) {
      if (error.code === 'ENOENT') return {};
      throw error;
    }
    const value = JSON.parse(raw);
    if (!value || typeof value !== 'object' || Array.isArray(value)) {
      throw new Error('Invalid project preferences');
    }
    return value;
  }

  let queue = Promise.resolve();
  const store = {
    read,
    update(fields) {
      const next = queue.then(async () => {
        const value = { ...await read(), ...fields };
        const temporary = `${file}.${randomUUID()}.tmp`;
        const handle = await fs.open(temporary, 'wx');
        try {
          try {
            await handle.writeFile(JSON.stringify(value));
          } finally {
            await handle.close();
          }
          await fs.rename(temporary, file);
        } finally {
          await fs.unlink(temporary).catch(() => {});
        }
      });
      queue = next.catch(() => {});
      return next;
    },
  };
  stores.set(file, store);
  return store;
}

module.exports = { preferences };
