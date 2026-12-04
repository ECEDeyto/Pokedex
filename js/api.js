// The only place that talks to the external API (pokeapi.co).

export const BASE = "https://pokeapi.co/api/v2";

export class ApiError extends Error {}

/** GET a URL and return its JSON. Network problems and HTTP errors become ApiError. */
export async function fetchJson(url, { timeoutMs = 15000, fetchImpl = globalThis.fetch.bind(globalThis) } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetchImpl(url, { headers: { Accept: "application/json" }, signal: controller.signal });
    if (!res.ok) throw new ApiError("HTTP " + res.status);
    return await res.json();
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError("Upstream API unavailable: " + (error.name === "AbortError" ? "timeout" : error.message));
  } finally {
    clearTimeout(timer);
  }
}
