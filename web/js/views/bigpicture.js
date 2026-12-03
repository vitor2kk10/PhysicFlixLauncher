// Modo Big Picture: tela cheia, feito para controle (ou setas + Enter + Esc).
import { must, native } from "../api.js";
import { byId, onChange, refresh, sortTitles, store, subtitle } from "../store.js";
import { $, $$, el, esc, fail, fmtDur, icon, toast } from "../ui.js";
import { play, playDisc, playFile } from "./detail.js";

const SECTIONS = [
  ["home", "Início"], ["movies", "Filmes"], ["series", "Séries"], ["list", "Minha lista"], ["towatch", "Para assistir"],
];
const KEYS = {
  ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right", Enter: "ok", " ": "ok",
  Escape: "back", Backspace: "back", l: "y", L: "y", w: "x", W: "x", q: "lb", Q: "lb", e: "rb", E: "rb",
};

let bp = null;

export const bigPictureOpen = () => !!bp;

export async function openBigPicture({ onSwitchProfile } = {}) {
  if (bp) return;
  const root = el(`<div class="bp">
    <div class="bp-bg"><div class="bp-layer"></div><div class="bp-layer"></div></div>
    <header class="bp-top">
      <div class="logo"><span class="disc"></span><span>physic<b>flix</b></span></div>
      <div class="bp-tabs"><span class="bp-key">LB</span><div data-tabs></div><span class="bp-key">RB</span></div>
      <div class="bp-right"><span data-clock></span><img class="bp-me" alt=""></div>
    </header>
    <section class="bp-info" data-info></section>
    <div class="bp-rows" data-rows></div>
    <div class="bp-detail hidden" data-detail></div>
    <footer class="bp-hints">
      <span><i class="g a">A</i> Selecionar</span><span><i class="g b">B</i> Voltar</span>
      <span><i class="g y">Y</i> Minha lista</span><span><i class="g x">X</i> Assistido</span>
      <span><i class="g">≡</i> Sair do Big Picture</span>
    </footer>
  </div>`);
  document.body.appendChild(root);
  $(".bp-me", root).src = store.profile.avatar;
  bp = { root, section: 0, row: 0, cols: {}, rows: [], detail: null, bgFlip: 0, lastBg: "", onSwitchProfile };
  bp.off = onChange(() => { if (bp.detail) renderDetail(); else renderRows(); });
  bp.onInput = (e) => handle(e.detail.action);
  bp.onKey = (e) => {
    const a = KEYS[e.key];
    if (!a) return;
    e.preventDefault();
    e.stopPropagation();
    handle(a);
  };
  window.addEventListener("pf:input", bp.onInput);
  window.addEventListener("keydown", bp.onKey, true);
  bp.clock = setInterval(tick, 15000);
  tick();
  native.setFullscreen(true);
  renderTabs();
  renderRows();
  requestAnimationFrame(() => root.classList.add("in"));
}

export function closeBigPicture() {
  if (!bp) return;
  const { root } = bp;
  window.removeEventListener("pf:input", bp.onInput);
  window.removeEventListener("keydown", bp.onKey, true);
  clearInterval(bp.clock);
  bp.off();
  native.setFullscreen(false);
  bp = null;
  root.classList.remove("in");
  setTimeout(() => root.remove(), 400);
}

function tick() {
  const c = $("[data-clock]", bp.root);
  if (c) c.textContent = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
}

// ----------------------------------------------------------------- dados --
function chunk(list, n) {
  const out = [];
  for (let i = 0; i < list.length; i += n) out.push(list.slice(i, i + n));
  return out;
}

function buildRows() {
  const T = store.titles;
  const key = SECTIONS[bp.section][0];
  const recent = (a, b) => (b.lastPlayed || "").localeCompare(a.lastPlayed || "");
  if (key === "home") {
    return [
      ["No drive agora", T.filter((t) => t.inDrive)],
      ["Continuar assistindo", T.filter((t) => t.resume || (t.kind === "series" && t.seriesPct > 0 && t.seriesPct < 100)).sort(recent)],
      ["Minha lista", T.filter((t) => t.user.in_list)],
      ["Para assistir", T.filter((t) => t.user.to_watch)],
      ["Séries", sortTitles(T.filter((t) => t.kind === "series"), "az")],
      ["Filmes", sortTitles(T.filter((t) => t.kind === "movie"), "az")],
    ].filter(([, l]) => l.length).map(([title, items]) => ({ title, items }));
  }
  const pred = { movies: (t) => t.kind === "movie", series: (t) => t.kind === "series", list: (t) => t.user.in_list, towatch: (t) => t.user.to_watch }[key];
  const items = sortTitles(T.filter(pred), "az");
  return chunk(items, 7).map((items, i) => ({ title: i === 0 ? SECTIONS[bp.section][1] : "", items }));
}

// ---------------------------------------------------------------- render --
function renderTabs() {
  $("[data-tabs]", bp.root).innerHTML = SECTIONS.map(([, l], i) => `<span class="${i === bp.section ? "on" : ""}">${l}</span>`).join("");
}

function renderRows() {
  bp.rows = buildRows();
  bp.row = Math.min(bp.row, Math.max(0, bp.rows.length - 1));
  const box = $("[data-rows]", bp.root);
  if (!bp.rows.length) {
    box.innerHTML = `<div class="bp-empty">Nada nesta seção ainda.</div>`;
    $("[data-info]", bp.root).innerHTML = "";
    return;
  }
  box.innerHTML = bp.rows.map((r, ri) => `<div class="bp-row" data-r="${ri}">
      ${r.title ? `<h3>${esc(r.title)}</h3>` : ""}
      <div class="bp-track">${r.items.map((t, ci) => `<div class="bp-card" data-c="${ci}">
        <div class="bp-poster">${t.poster_url ? `<img src="${esc(t.poster_url)}" alt="" onerror="this.remove()">` : `<span>${esc(t.title)}</span>`}
          ${t.inDrive ? `<i class="bp-live">${icon("disc")}</i>` : ""}${t.user.watched ? `<i class="bp-seen">${icon("check")}</i>` : ""}
          ${t.resume ? `<b class="bp-bar"><i style="width:${t.resumePct}%"></i></b>` : ""}</div></div>`).join("")}</div>
    </div>`).join("");
  paintFocus();
}

function current() {
  const r = bp.rows[bp.row];
  if (!r) return null;
  const c = Math.min(bp.cols[bp.row] || 0, r.items.length - 1);
  return r.items[c];
}

function paintFocus() {
  const box = $("[data-rows]", bp.root);
  $$(".bp-card.on", box).forEach((c) => c.classList.remove("on"));
  $$(".bp-row", box).forEach((rowEl, ri) => {
    rowEl.classList.toggle("on", ri === bp.row);
    rowEl.classList.toggle("above", ri < bp.row);
    const c = Math.min(bp.cols[ri] || 0, bp.rows[ri].items.length - 1);
    const track = $(".bp-track", rowEl);
    const card = track.children[c];
    if (ri === bp.row && card) card.classList.add("on");
    if (card) track.style.transform = `translateX(${-Math.max(0, c - 1) * (card.offsetWidth + 22)}px)`;
  });
  const rowEl = $(`.bp-row[data-r="${bp.row}"]`, box);
  if (rowEl) box.style.transform = `translateY(${-rowEl.offsetTop}px)`;
  const t = current();
  paintInfo(t);
}

function setBg(url) {
  if (!url || url === bp.lastBg) return;
  bp.lastBg = url;
  const layers = $$(".bp-layer", bp.root);
  bp.bgFlip ^= 1;
  const show = layers[bp.bgFlip], hide = layers[bp.bgFlip ^ 1];
  show.style.backgroundImage = `url('${url.replace(/'/g, "%27")}')`;
  show.classList.add("show");
  hide.classList.remove("show");
}

function paintInfo(t) {
  const box = $("[data-info]", bp.root);
  if (!t) { box.innerHTML = ""; return; }
  setBg(t.backdrop_url || t.poster_url);
  box.innerHTML = `<span class="eyebrow">${t.kind === "series" ? "Série" : "Filme"}${t.inDrive ? " · no drive" : ""}</span>
    <h1>${esc(t.title)}</h1>
    <div class="meta">${t.tmdb_rating ? `<span class="score">${icon("star")} ${t.tmdb_rating.toFixed(1)}</span>` : ""}<span>${esc(subtitle(t))}</span>
      ${t.user.rating ? `<span class="chip amber">${icon("star")} ${String(t.user.rating).replace(".", ",")}</span>` : ""}
      ${t.user.in_list ? `<span class="chip violet">Na minha lista</span>` : ""}${t.user.watched ? `<span class="chip teal">${icon("check")} Assistido</span>` : ""}</div>
    ${t.synopsis ? `<p>${esc(t.synopsis)}</p>` : ""}`;
}

// ---------------------------------------------------------------- detalhe --
function openDetail(t) {
  bp.detail = { id: t.id, i: 0, season: null };
  renderDetail();
}

function detailItems(t) {
  const items = [
    { kind: "play", label: t.resume ? "Continuar" : "Assistir", icon: "play", primary: true },
    { kind: "flag", flag: "in_list", label: t.user.in_list ? "Na minha lista" : "Adicionar à minha lista", icon: t.user.in_list ? "check" : "plus", on: t.user.in_list },
    { kind: "flag", flag: "to_watch", label: "Para assistir", icon: "bookmark", on: t.user.to_watch },
    { kind: "flag", flag: "watched", label: t.user.watched ? "Assistido" : "Marcar como assistido", icon: "check", on: t.user.watched },
    { kind: "rating", label: "Sua nota" },
  ];
  const groups = new Map();
  for (const d of t.discs) { const k = d.season_number ?? -1; if (!groups.has(k)) groups.set(k, []); groups.get(k).push({ type: "disc", d }); }
  for (const f of t.files) { const k = f.season_number ?? -1; if (!groups.has(k)) groups.set(k, []); groups.get(k).push({ type: "file", f }); }
  const keys = [...groups.keys()].sort((a, b) => a - b);
  if (t.kind === "series" && keys.length) {
    const D = bp.detail;
    if (D.season === null || !groups.has(D.season)) {
      const live = keys.find((k) => groups.get(k).some((x) => x.type === "disc" && x.d.in_drive));
      D.season = live ?? keys.find((k) => groups.get(k).some((x) => x.type === "disc" ? !x.d.user.watched : !x.f.progress?.finished)) ?? keys[0];
    }
    items.push({ kind: "season", keys, label: "Temporada" });
    for (const x of groups.get(D.season).sort((a, b) => (a.d?.disc_number || a.f?.episode || 0) - (b.d?.disc_number || b.f?.episode || 0))) items.push(x.type === "disc" ? { kind: "disc", d: x.d } : { kind: "file", f: x.f });
  } else {
    for (const k of keys) for (const x of groups.get(k)) items.push(x.type === "disc" ? { kind: "disc", d: x.d } : { kind: "file", f: x.f });
  }
  return items;
}

function seasonName(t, k) {
  if (k === -1) return "Sem temporada";
  return t.seasons.find((s) => s.season_number === k)?.name || `Temporada ${k}`;
}

function renderDetail() {
  const D = bp.detail;
  const t = byId(D.id);
  const box = $("[data-detail]", bp.root);
  if (!t) { closeDetail(); return; }
  D.items = detailItems(t);
  D.i = Math.min(D.i, D.items.length - 1);
  setBg(t.backdrop_url || t.poster_url);
  const row = (it, i) => {
    const on = i === D.i ? "on" : "";
    if (it.kind === "rating") {
      const r = t.user.rating || 0;
      return `<div class="bp-item ${on}">${icon("star")}<span>Sua nota</span><span class="bp-stars">${[1, 2, 3, 4, 5].map((n) =>
        `<i class="${r >= n ? "full" : r >= n - 0.5 ? "half" : ""}">${icon("star")}</i>`).join("")}</span><small>◀ ▶</small></div>`;
    }
    if (it.kind === "season") return `<div class="bp-item ${on}">${icon("disc")}<span>${esc(seasonName(t, D.season))}</span><small>◀ ${it.keys.indexOf(D.season) + 1}/${it.keys.length} ▶</small></div>`;
    if (it.kind === "disc") {
      const d = it.d;
      const eps = d.episode_count ? `${d.user.watched_episodes.length}/${d.episode_count} episódios` : "";
      return `<div class="bp-item sub ${on} ${d.in_drive ? "live" : ""}">${icon("disc")}<span>${t.kind === "series" ? `Disco ${d.disc_number || "?"}` : `${d.disc_type === "bluray" ? "Blu-ray" : "DVD"}${d.note ? ` · ${esc(d.note)}` : ""}`}
        <em>${esc(d.label)}${d.in_drive ? " · no drive" : ""}${eps ? ` · ${eps}` : ""}</em></span>${d.user.watched ? `<b class="ok">${icon("check")}</b>` : ""}</div>`;
    }
    if (it.kind === "file") {
      const f = it.f;
      return `<div class="bp-item sub ${on}">${icon("file")}<span>${f.episode ? `Episódio ${f.episode}` : esc(f.name || "Arquivo")}<em>${esc(f.name || "")}${f.progress && !f.progress.finished ? ` · parou em ${fmtDur(f.progress.position_s)}` : ""}</em></span>${f.progress?.finished ? `<b class="ok">${icon("check")}</b>` : ""}</div>`;
    }
    return `<div class="bp-item ${on} ${it.primary ? "primary" : ""} ${it.on ? "active" : ""}">${icon(it.icon)}<span>${esc(it.label)}</span></div>`;
  };
  box.innerHTML = `<div class="bp-d-left">
      <span class="eyebrow">${t.kind === "series" ? "Série" : "Filme"}</span><h1>${esc(t.title)}</h1>
      <div class="meta">${t.tmdb_rating ? `<span class="score">${icon("star")} ${t.tmdb_rating.toFixed(1)}</span>` : ""}<span>${esc(subtitle(t))}</span>${t.genres ? `<span>${esc(t.genres)}</span>` : ""}</div>
      ${t.synopsis ? `<p>${esc(t.synopsis)}</p>` : ""}</div>
    <div class="bp-d-list">${D.items.map(row).join("")}</div>`;
  box.classList.remove("hidden");
  bp.root.classList.add("detail");
  const on = $(".bp-item.on", box);
  on?.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

function closeDetail() {
  bp.detail = null;
  $("[data-detail]", bp.root).classList.add("hidden");
  bp.root.classList.remove("detail");
  renderRows();
}

async function flag(t, name) {
  try { await must("title_flags", store.profile.id, t.id, { [name]: !t.user[name] }); await refresh(); } catch (e) { fail(e); }
}

async function detailAction(a) {
  const D = bp.detail;
  const t = byId(D.id);
  const it = D.items[D.i];
  if (a === "up") { D.i = Math.max(0, D.i - 1); return renderDetail(); }
  if (a === "down") { D.i = Math.min(D.items.length - 1, D.i + 1); return renderDetail(); }
  if (a === "back") return closeDetail();
  if (a === "y") return flag(t, "in_list");
  if (it.kind === "rating" && (a === "left" || a === "right" || a === "ok")) {
    const r = t.user.rating || 0;
    const v = a === "left" ? Math.max(0, r - 0.5) : a === "right" ? Math.min(5, r + 0.5) : (r >= 5 ? 0 : Math.floor(r) + 1);
    try { await must("title_flags", store.profile.id, t.id, { rating: v || null }); await refresh(); } catch (e) { fail(e); }
    return;
  }
  if (it.kind === "season" && (a === "left" || a === "right")) {
    const k = it.keys;
    D.season = k[(k.indexOf(D.season) + (a === "right" ? 1 : -1) + k.length) % k.length];
    return renderDetail();
  }
  if (a === "x") {
    if (it.kind === "disc") { await must("disc_watched", store.profile.id, it.d.id, !it.d.user.watched).catch(fail); return refresh(); }
    return flag(t, "watched");
  }
  if (a !== "ok") return;
  if (it.kind === "play") return play(t);
  if (it.kind === "flag") return flag(t, it.flag);
  if (it.kind === "disc") return playDisc(it.d);
  if (it.kind === "file") return playFile(it.f.id);
}

// ---------------------------------------------------------------- entrada --
function handle(a) {
  if (!bp) return;
  if (document.querySelector(".overlay")) return; // um modal comum está por cima
  if (a === "start" || a === "select") return closeBigPicture();
  if (bp.detail) return detailAction(a);
  const r = bp.rows[bp.row];
  if (a === "lb" || a === "rb") {
    bp.section = (bp.section + (a === "rb" ? 1 : -1) + SECTIONS.length) % SECTIONS.length;
    bp.row = 0; bp.cols = {};
    renderTabs(); renderRows();
    return;
  }
  if (a === "back") return closeBigPicture();
  if (!r) return;
  const c = bp.cols[bp.row] || 0;
  if (a === "left") bp.cols[bp.row] = Math.max(0, c - 1);
  else if (a === "right") bp.cols[bp.row] = Math.min(r.items.length - 1, c + 1);
  else if (a === "up") bp.row = Math.max(0, bp.row - 1);
  else if (a === "down") bp.row = Math.min(bp.rows.length - 1, bp.row + 1);
  else if (a === "ok") return current() && openDetail(current());
  else if (a === "y") return current() && flag(current(), "in_list");
  else if (a === "x") return current() && flag(current(), "watched");
  paintFocus();
}

export function bigPictureHint() {
  toast("Controle conectado. Aperte Start para entrar no modo Big Picture.");
}
