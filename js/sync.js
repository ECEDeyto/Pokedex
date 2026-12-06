// Integration layer: fetch from PokeAPI, skip what is already stored, validate, map, and save.

import { BASE, fetchJson as realFetchJson } from "./api.js";
import { NAME_PATTERN, validate, mapPokemon } from "./validate.js";

export const DEFAULT_LIMIT = 151; // the first generation

export class SyncError extends Error {}

/**
 * One synchronization.
 * Already stored Pokemon are skipped unless refresh is true. At most `concurrency` requests run at once.
 */
export async function syncAll({
  store,
  fetchJson = realFetchJson,
  base = BASE,
  limit = DEFAULT_LIMIT,
  refresh = false,
  concurrency = 4,
  onProgress = () => {},
}) {
  const started = new Date().toISOString();
  let entries;
  try {
    const body = await fetchJson(`${base}/pokemon?limit=${Number(limit)}&offset=0`);
    if (!body || !Array.isArray(body.results)) throw new SyncError("Upstream API returned an unexpected response");
    entries = body.results;
  } catch (error) {
    await store.logSync({ started_at: started, status: "failed", saved: 0, skipped: 0, message: error.message });
    throw error instanceof SyncError ? error : new SyncError(error.message);
  }

  // From here on, any failure (for example the browser refusing to save) is also written to the sync log.
  try {
    const known = refresh ? new Set() : await store.cachedNames();
    const problems = [];
    const todo = [];
    let skipped = 0;
    let cached = 0;
    for (const entry of entries) {
      const name = entry && entry.name;
      if (typeof name !== "string" || !NAME_PATTERN.test(name)) {
        skipped++;
        problems.push(`${JSON.stringify(name)}: Invalid name format`);
      } else if (known.has(name)) {
        cached++;
      } else {
        todo.push(name);
      }
    }

    // A few requests at a time, to be polite to the free API.
    const fetched = new Array(todo.length);
    let next = 0;
    let done = 0;
    async function worker() {
      for (;;) {
        const i = next++;
        if (i >= todo.length) return;
        try {
          fetched[i] = { name: todo[i], record: await fetchJson(`${base}/pokemon/${todo[i]}`) };
        } catch (error) {
          fetched[i] = { name: todo[i], error: error.message };
        }
        onProgress(++done, todo.length);
      }
    }
    await Promise.all(Array.from({ length: Math.min(concurrency, todo.length) }, worker));

    const valid = [];
    for (const { name, record, error } of fetched) {
      try {
        if (error) throw new Error(error);
        validate(record);
        valid.push(mapPokemon(record));
      } catch (problem) {
        skipped++;
        problems.push(`${name}: ${problem.message}`);
      }
    }
    await store.saveMany(valid); // one transaction: all valid records are saved or none
    await store.logSync({
      started_at: started,
      status: "ok",
      saved: valid.length,
      skipped,
      message: problems.join("; ") || null,
    });
    return { received: entries.length, saved: valid.length, cached, skipped, problems };
  } catch (error) {
    try {
      await store.logSync({ started_at: started, status: "failed", saved: 0, skipped: 0, message: error.message });
    } catch (logError) {
      // the log itself cannot be written either; report the original problem
    }
    throw error;
  }
}
