// Estado do app e cálculos derivados do catálogo.
import { must } from "./api.js";

export const store = {
  info: null,
  profile: null,
  titles: [],
  unidentified: [],
  drives: [],
  listeners: new Set(),
};

export function onChange(fn) { store.listeners.add(fn); return () => store.listeners.delete(fn); }
const emit = () => store.listeners.forEach((fn) => fn());

export async function refresh({ scan = false } = {}) {
  if (!store.profile) return;
  if (scan) await must("scan_drives").catch(() => {});
  const r = await must("catalog", store.profile.id);
  store.titles = r.titles.map(decorate);
  store.unidentified = r.unidentified;
  store.drives = r.drives || [];
  store.tmdbReady = r.tmdb_ready;
  emit();
}

export const byId = (id) => store.titles.find((t) => t.id === id);

function decorate(t) {
  const discs = t.discs || [];
  const files = [...(t.files || []), ...discs.flatMap((d) => d.files || [])];
  t.inDrive = discs.some((d) => d.in_drive);
  t.allFiles = files;
  t.playable = files.filter((f) => f.exists);
  const played = [
    ...discs.map((d) => d.user.last_played_at),
    ...files.map((f) => f.progress ? f.progress.updated_at : null),
  ].filter(Boolean).sort();
  t.lastPlayed = played.at(-1) || null;
  // continuar assistindo: arquivo com posição salva e não concluído
  const resume = files.filter((f) => f.exists && f.progress && !f.progress.finished && f.progress.position_s > 60);
  t.resume = resume[0] || null;
  if (t.resume) t.resumePct = Math.min(100, (t.resume.progress.position_s / (t.resume.progress.duration_s || 1)) * 100);
  // séries: progresso por episódios marcados
  if (t.kind === "series") {
    let total = 0, seen = 0;
    for (const d of discs) {
      if (d.episode_count) { total += d.episode_count; seen += d.user.watched_episodes.length; }
      else { total += 1; seen += d.user.watched ? 1 : 0; }
    }
    t.seriesPct = total ? (seen / total) * 100 : 0;
    t.seasonNumbers = [...new Set([
      ...discs.map((d) => d.season_number).filter((n) => n != null),
    ])].sort((a, b) => a - b);
  }
  t.search = `${t.title} ${t.original_title || ""} ${discs.map((d) => d.label).join(" ")}`.toLowerCase();
  return t;
}

export function subtitle(t) {
  const bits = [];
  if (t.year) bits.push(t.year);
  if (t.kind === "series") {
    const n = t.seasonNumbers?.length;
    if (n) bits.push(n === 1 ? `Temporada ${t.seasonNumbers[0]}` : `${n} temporadas`);
  }
  const d = t.discs.length;
  if (d) bits.push(`${d} ${d === 1 ? "disco" : "discos"}`);
  else if (t.files.length) bits.push("Arquivo local");
  return bits.join(" · ");
}

export function sortTitles(list, how) {
  const L = [...list];
  const cmp = {
    added: (a, b) => (b.created_at || "").localeCompare(a.created_at || ""),
    az: (a, b) => a.title.localeCompare(b.title, "pt-BR"),
    year: (a, b) => (b.year || "").localeCompare(a.year || ""),
    rating: (a, b) => (b.user.rating ?? -1) - (a.user.rating ?? -1) || (b.tmdb_rating ?? 0) - (a.tmdb_rating ?? 0),
    tmdb: (a, b) => (b.tmdb_rating ?? 0) - (a.tmdb_rating ?? 0),
  }[how] || (() => 0);
  return L.sort(cmp);
}
