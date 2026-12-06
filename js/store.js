// Local database of the app: IndexedDB inside the phone's (or computer's) browser.
// Object store "pokemon": one record per Pokemon (types, abilities and stats inside the record).
// Object store "sync_log": one record per sync attempt.

import { parseId } from "./validate.js";

export function openStore(dbName = "pokedex-hub", idb = globalThis.indexedDB) {
  const ready = new Promise((resolve, reject) => {
    const request = idb.open(dbName, 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      const pokemon = db.createObjectStore("pokemon", { keyPath: "id" });
      pokemon.createIndex("name", "name");
      pokemon.createIndex("types", "types", { multiEntry: true });
      db.createObjectStore("sync_log", { keyPath: "id", autoIncrement: true });
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });

  const finished = (tx) =>
    new Promise((resolve, reject) => {
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error || new Error("Transaction aborted"));
    });

  async function getAll(name) {
    const db = await ready;
    return new Promise((resolve, reject) => {
      const request = db.transaction(name).objectStore(name).getAll();
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  const summary = (p) => ({ id: p.id, name: p.name, types: p.types, sprite_url: p.sprite_url });

  return {
    /** Names already stored. The sync skips them (PokeAPI asks clients to cache). */
    async cachedNames() {
      return new Set((await getAll("pokemon")).map((p) => p.name));
    },

    /** Save many records in ONE transaction: all of them or none. */
    async saveMany(records) {
      const db = await ready;
      const tx = db.transaction("pokemon", "readwrite");
      const store = tx.objectStore("pokemon");
      const at = new Date().toISOString();
      for (const record of records) store.put({ ...record, synced_at: at });
      await finished(tx);
    },

    async logSync(entry) {
      const db = await ready;
      const tx = db.transaction("sync_log", "readwrite");
      tx.objectStore("sync_log").add(entry);
      await finished(tx);
    },

    /** Summaries sorted by id, optionally filtered by type and by part of the name (plain text, not a pattern). */
    async list({ type = "", q = "" } = {}) {
      const needle = q.toLowerCase();
      return (await getAll("pokemon"))
        .filter((p) => (!type || p.types.includes(type)) && (!needle || p.name.includes(needle)))
        .sort((a, b) => a.id - b.id)
        .map(summary);
    },

    /** One Pokemon with converted units, or null when it is not stored. Throws on a malformed id. */
    async get(idValue) {
      const id = parseId(idValue);
      const db = await ready;
      const record = await new Promise((resolve, reject) => {
        const request = db.transaction("pokemon").objectStore("pokemon").get(id);
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
      if (!record) return null;
      return {
        ...record,
        height_m: (record.height_dm ?? 0) / 10,
        weight_kg: (record.weight_hg ?? 0) / 10,
      };
    },

    async typesSummary() {
      const counts = new Map();
      for (const p of await getAll("pokemon")) for (const t of p.types) counts.set(t, (counts.get(t) || 0) + 1);
      return [...counts].sort((a, b) => a[0].localeCompare(b[0])).map(([type, count]) => ({ type, count }));
    },

    /** Every sync attempt, oldest first (used by the status line and the tests). */
    async log() {
      return getAll("sync_log");
    },

    async status() {
      const pokemon = (await getAll("pokemon")).length;
      const ok = (await getAll("sync_log")).filter((e) => e.status === "ok");
      const last = ok[ok.length - 1];
      return {
        pokemon,
        last_sync: last ? last.started_at : null,
        last_saved: last ? last.saved : null,
        last_skipped: last ? last.skipped : null,
      };
    },

    async close() {
      (await ready).close();
    },
  };
}
