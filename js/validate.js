// Validation and mapping of PokeAPI records. Pure functions: no network, no database.

export const NAME_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

/** Accepts 25 or "25"; anything else (abc, 0, -1, 1.5) throws, so it never reaches the database. */
export function parseId(value) {
  const n = typeof value === "string" && /^[0-9]{1,7}$/.test(value) ? Number(value) : value;
  if (!Number.isInteger(n) || n < 1) throw new Error("Invalid id");
  return n;
}

/** Validation rule: positive integer id, well-formed name, at least one type, numeric stats. */
export function validate(p) {
  if (p === null || typeof p !== "object" || Array.isArray(p)) throw new Error("Record is not an object");
  if (!Number.isInteger(p.id) || p.id < 1) throw new Error("Invalid id");
  if (typeof p.name !== "string" || !NAME_PATTERN.test(p.name)) throw new Error("Invalid name format");
  if (!Array.isArray(p.types) || p.types.length === 0) throw new Error("Missing required field: types");
  for (const t of p.types) {
    if (!t || !t.type || typeof t.type.name !== "string" || !t.type.name) throw new Error("Malformed type entry");
  }
  if (!Array.isArray(p.stats) || p.stats.length === 0) throw new Error("Missing required field: stats");
  for (const s of p.stats) {
    const ok = s && s.stat && typeof s.stat.name === "string" && s.stat.name;
    if (!ok || !Number.isInteger(s.base_stat) || s.base_stat < 0) throw new Error("Malformed stat entry");
  }
}

function pickSprite(p) {
  const sprites = p.sprites || {};
  const art = sprites.other && sprites.other["official-artwork"] && sprites.other["official-artwork"].front_default;
  const url = art || sprites.front_default;
  return typeof url === "string" && url.startsWith("https://") ? url : null; // only HTTPS images
}

/** Flatten PokeAPI's nested JSON into the record that is stored. */
export function mapPokemon(p) {
  const bySlot = (a, b) => (a.slot ?? 0) - (b.slot ?? 0);
  return {
    id: p.id,
    name: p.name,
    height_dm: Number.isInteger(p.height) ? p.height : null,
    weight_hg: Number.isInteger(p.weight) ? p.weight : null,
    base_experience: Number.isInteger(p.base_experience) ? p.base_experience : null,
    sprite_url: pickSprite(p),
    types: [...p.types].sort(bySlot).map((t) => t.type.name),
    abilities: (p.abilities || [])
      .filter((a) => a && a.ability && typeof a.ability.name === "string" && a.ability.name)
      .sort(bySlot)
      .map((a) => ({ name: a.ability.name, is_hidden: Boolean(a.is_hidden) })),
    stats: p.stats.map((s) => ({ name: s.stat.name, value: s.base_stat })),
  };
}
