// Modo Big Picture: tela cheia, feito para controle (ou setas + Enter + Esc).
import { must, native } from "../api.js";
import { byId, onChange, refresh, sortTitles, store, subtitle } from "../store.js";
import { $, $$, el, esc, fail, fmtDur, icon, toast } from "../ui.js";
import { play, playDisc, playFile } from "./detail.js";
import { keyboardOpen, openKeyboard } from "../osk.js";

const SECTIONS = [
  ["home", "Início"], ["movies", "Filmes"], ["series", "Séries"], ["list", "Minha lista"], ["towatch", "Para assistir"],
  ["search", "Buscar"], ["settings", "Configurações"],
];
const SETTINGS = SECTIONS.length - 1;
const SEARCH = SECTIONS.findIndex(([k]) => k === "search");
const KEYS = {
  ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right", Enter: "ok", " ": "ok",
  Escape: "back", Backspace: "back", l: "y", L: "y", w: "x", W: "x", q: "lb", Q: "lb", e: "rb", E: "rb",
};

let bp = null;
const HINTS = `<span data-a="ok"><i class="g a">A</i> Selecionar</span><span data-a="back"><i class="g b">B</i> Voltar</span>
      <span data-a="y"><i class="g y">Y</i> Minha lista</span><span data-a="x"><i class="g x">X</i> Assistido</span>
      <span data-a="start"><i class="g">≡</i> Sair do Big Picture</span>`;
const SEARCH_HINTS = `<span data-a="ok"><i class="g a">A</i> Digitar / abrir</span><span data-a="back"><i class="g b">B</i> Voltar</span>
      <span data-a="start"><i class="g">≡</i> Sair do Big Picture</span>`;

export const bigPictureOpen = () => !!bp;

export async function openBigPicture({ onSwitchProfile, onWizard, restoreFull = null } = {}) {
  if (bp) return;
  const root = el(`<div class="bp">
    <div class="bp-bg"><div class="bp-layer"></div><div class="bp-layer"></div></div>
    <header class="bp-top">
      <div class="logo"><span class="disc"></span><span>physic<b>flix</b></span></div>
      <div class="bp-tabs"><span class="bp-key" data-a="lb">LB</span><div data-tabs></div><span class="bp-key" data-a="rb">RB</span></div>
      <div class="bp-right"><span data-clock></span><img class="bp-me" alt=""></div>
    </header>
    <div class="bp-search hidden" data-search>${icon("search")}<input placeholder="Buscar títulos e discos" aria-label="Buscar no acervo"
      autocomplete="off" spellcheck="false"><span class="bp-search-hint"><i class="g a">A</i> teclado na tela</span></div>
    <section class="bp-info" data-info></section>
    <div class="bp-rows" data-rows></div>
    <div class="bp-detail hidden" data-detail></div>
    <div class="bp-settings hidden" data-settings></div>
    <footer class="bp-hints">${HINTS}</footer>
  </div>`);
  document.body.appendChild(root);
  document.body.classList.add("bp-open"); // pausa o fundo animado e esconde a tela de trás
  $(".bp-me", root).src = store.profile.avatar;
  bp = { root, section: 0, row: 0, cols: {}, rows: [], detail: null, bgFlip: 0, lastBg: "", onSwitchProfile, onWizard,
    set: { i: 0, data: null }, query: "", inSearch: false };
  // como estava a tela cheia antes, para voltar igual ao sair (quem abriu direto no Big Picture passa restoreFull)
  bp.wasFull = restoreFull ?? await native.isFullscreen();
  bp.off = onChange(() => { if (bp.detail) renderDetail(); else if (bp.section === SETTINGS) renderSettings(); else renderRows(); });
  bp.onInput = (e) => handle(e.detail.action);
  bp.onKey = (e) => {
    if (document.querySelector(".overlay")) return; // pop-up por cima: o teclado é dele (campos de texto, Esc)
    if (e.target === searchInput()) {  // digitando na busca com o teclado físico
      if (e.key === "Escape" || e.key === "Enter" || e.key === "ArrowDown") {
        e.preventDefault(); e.stopPropagation();
        searchInput().blur();
        if (e.key !== "Escape" && bp.rows.length) { bp.inSearch = false; paintFocus(); } else paintSearch();
      }
      return;
    }
    const a = KEYS[e.key];
    if (!a) return;
    e.preventDefault();
    e.stopPropagation();
    handle(a);
  };
  window.addEventListener("pf:input", bp.onInput);
  window.addEventListener("keydown", bp.onKey, true);
  bindMouse(root);
  searchInput().addEventListener("input", () => { bp.query = searchInput().value.trim().toLowerCase(); bp.row = 0; bp.cols = {}; renderRows(); });
  searchInput().addEventListener("focus", () => { bp.inSearch = true; paintSearch(); });
  bp.clock = setInterval(tick, 15000);
  tick();
  native.setFullscreen(true);
  renderTabs();
  showSection();
  requestAnimationFrame(() => root.classList.add("in"));
}

export function closeBigPicture() {
  if (!bp) return;
  const { root, wasFull } = bp;
  window.removeEventListener("pf:input", bp.onInput);
  window.removeEventListener("keydown", bp.onKey, true);
  clearInterval(bp.clock);
  clearInterval(bp.set.poll);
  bp.off();
  bp = null;
  document.body.classList.remove("bp-open");
  must("app_info").then((i) => native.setFullscreen(wasFull || i.prefs.start_fullscreen || !i.prefs.bp_exit_fullscreen))
    .catch(() => native.setFullscreen(wasFull));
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
  if (key === "search") {
    if (!bp.query) return [];
    const found = sortTitles(T.filter((t) => t.search.includes(bp.query)), "az");
    return chunk(found, 7).map((items, i) => ({ title: i === 0 ? `${found.length} resultado${found.length === 1 ? "" : "s"}` : "", items }));
  }
  const pred = { movies: (t) => t.kind === "movie", series: (t) => t.kind === "series", list: (t) => t.user.in_list, towatch: (t) => t.user.to_watch }[key];
  const items = sortTitles(T.filter(pred), "az");
  return chunk(items, 7).map((items, i) => ({ title: i === 0 ? SECTIONS[bp.section][1] : "", items }));
}

// ---------------------------------------------------------------- render --
function renderTabs() {
  $("[data-tabs]", bp.root).innerHTML = SECTIONS.map(([, l], i) => `<span data-tab="${i}" class="${i === bp.section ? "on" : ""}">${l}</span>`).join("");
}

function renderRows() {
  bp.rows = buildRows();
  bp.row = Math.min(bp.row, Math.max(0, bp.rows.length - 1));
  const box = $("[data-rows]", bp.root);
  if (!bp.rows.length) {
    const msg = bp.section !== SEARCH ? "Nada nesta seção ainda." : bp.query ? `Nada encontrado para “${esc(bp.query)}”.` : "Digite para buscar no acervo.";
    box.innerHTML = `<div class="bp-empty">${msg}</div>`;
    box.style.transform = "";
    $("[data-info]", bp.root).innerHTML = "";
    if (bp.section === SEARCH) { bp.inSearch = true; paintSearch(); }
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

function searchInput() { return $("[data-search] input", bp.root); }

// na aba Buscar, o campo de busca fica "acima" da primeira fileira
function paintSearch() {
  if (!bp) return;
  const on = bp.section === SEARCH;
  bp.root.classList.toggle("searching", on);
  const bar = $("[data-search]", bp.root);
  bar.classList.toggle("hidden", !on);
  bar.classList.toggle("on", on && bp.inSearch);
  $$(".bp-card.on", bp.root).forEach((c) => { if (on && bp.inSearch) c.classList.remove("on"); });
  $(".bp-hints", bp.root).innerHTML = on ? SEARCH_HINTS : bp.section === SETTINGS ? $(".bp-hints", bp.root).innerHTML : HINTS;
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
  paintInfo(bp.section === SEARCH && bp.inSearch ? null : t);
  if (bp.section === SEARCH) paintSearch();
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
    if (it.kind === "season") return `<div class="bp-item ${on}">${icon("disc")}<span>${esc(seasonName(t, D.season))}</span><small><b class="bp-arrow" data-arrow="left">◀</b> ${it.keys.indexOf(D.season) + 1}/${it.keys.length} <b class="bp-arrow" data-arrow="right">▶</b></small></div>`;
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
  if (!bp || keyboardOpen()) return;
  if (document.querySelector(".overlay")) return; // um modal comum está por cima
  if (a === "start" || a === "select") return closeBigPicture();
  if (bp.detail) return detailAction(a);
  const r = bp.rows[bp.row];
  if (a === "lb" || a === "rb") {
    bp.section = (bp.section + (a === "rb" ? 1 : -1) + SECTIONS.length) % SECTIONS.length;
    bp.row = 0; bp.cols = {};
    renderTabs(); showSection();
    return;
  }
  if (bp.section === SETTINGS) return settingsAction(a);
  if (bp.section === SEARCH && (bp.inSearch || !r)) {
    if (a === "ok") return openKeyboard(searchInput(), { title: "Buscar no acervo" });
    if (a === "down" && r) { bp.inSearch = false; return paintFocus(); }
    if (a === "back") { bp.section = 0; bp.inSearch = false; renderTabs(); return showSection(); }
    return;
  }
  if (bp.section === SEARCH && a === "up" && bp.row === 0) { bp.inSearch = true; return paintFocus(); }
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

// ------------------------------------------------------------------ mouse --
// Tudo que o controle faz também dá para fazer com o mouse: abas, cartões, itens, dicas do rodapé,
// rodinha para subir/descer e botão direito para voltar.
function bindMouse(root) {
  root.addEventListener("click", (e) => {
    if (!bp || keyboardOpen()) return;
    const hint = e.target.closest("[data-a]");
    if (hint) return handle(hint.dataset.a);
    const tab = e.target.closest("[data-tab]");
    if (tab) {
      if (bp.detail) closeDetail();
      bp.section = +tab.dataset.tab; bp.row = 0; bp.cols = {};
      renderTabs(); return showSection();
    }
    if (e.target.closest("[data-search]")) { bp.inSearch = true; paintSearch(); return; }
    const card = e.target.closest(".bp-card");
    if (card && !bp.detail) {
      bp.row = +card.closest(".bp-row").dataset.r;
      bp.cols[bp.row] = +card.dataset.c;
      bp.inSearch = false;
      paintFocus();
      const t = current();
      return t && openDetail(t);
    }
    const item = e.target.closest(".bp-item");
    if (!item) return;
    const list = [...item.parentElement.querySelectorAll(".bp-item")];
    const i = list.indexOf(item);
    if (bp.detail && item.closest("[data-detail]")) {
      bp.detail.i = i;
      const it = bp.detail.items[i];
      const star = e.target.closest(".bp-stars i");
      if (it?.kind === "rating" && star) {
        const t = byId(bp.detail.id);
        const n = [...star.parentElement.children].indexOf(star) + 1;
        const v = t.user.rating === n ? null : n;
        return must("title_flags", store.profile.id, t.id, { rating: v }).then(refresh).catch(fail);
      }
      const arrow = e.target.closest("[data-arrow]");
      if (arrow) return detailAction(arrow.dataset.arrow);
      if (it?.kind === "season") return detailAction("right");
      return detailAction("ok");
    }
    if (bp.section === SETTINGS && item.closest("[data-settings]")) {
      bp.set.i = i;
      renderSettings();
      return settingsAction("ok");
    }
  });
  root.addEventListener("contextmenu", (e) => { e.preventDefault(); if (!keyboardOpen()) handle("back"); });
  let wheelAt = 0;
  root.addEventListener("wheel", (e) => {
    if (!bp || document.querySelector(".overlay")) return;
    if (bp.detail || bp.section === SETTINGS) return; // listas comuns: a rodinha rola normalmente
    e.preventDefault();
    const now = performance.now();
    if (now - wheelAt < 220) return;
    wheelAt = now;
    const horiz = Math.abs(e.deltaX) > Math.abs(e.deltaY) || e.shiftKey;
    const d = horiz ? (e.deltaX || e.deltaY) : e.deltaY;
    handle(horiz ? (d > 0 ? "right" : "left") : (d > 0 ? "down" : "up"));
  }, { passive: false });
}

// ------------------------------------------------------------ configurações --
// Tudo dá para fazer com o controle: ↑↓ escolhe, A ativa, ◀ ▶ liga/desliga.
function showSection() {
  const on = bp.section === SETTINGS;
  bp.root.classList.toggle("settings", on);
  $(".bp-hints", bp.root).innerHTML = on
    ? `<span data-a="ok"><i class="g a">A</i> Escolher</span><span><i class="g wide">◀ ▶</i> Liga/desliga</span><span data-a="back"><i class="g b">B</i> Voltar</span><span data-a="start"><i class="g">≡</i> Sair do Big Picture</span>`
    : HINTS;
  $("[data-settings]", bp.root).classList.toggle("hidden", !on);
  clearInterval(bp.set.poll);
  bp.inSearch = bp.section === SEARCH;
  paintSearch();
  if (!on) return renderRows();
  bp.set.i = 0;
  loadSettings(true);
  bp.set.poll = setInterval(() => loadSettings(false), 1500);
}

async function loadSettings(full) {
  const S = bp?.set;
  if (!S) return;
  const [info, setup, upd, fs, net] = await Promise.all([
    full || !S.data ? must("app_info").catch(() => null) : S.data.info,
    must("setup_status").catch(() => null),
    must("update_status").catch(() => null),
    native.isFullscreen(),
    full || !S.data ? must("net_status").catch(() => null) : S.data.net,
  ]);
  if (!bp || bp.section !== SETTINGS) return;
  S.data = { info, setup, upd, fs, net };
  renderSettings();
}

const onOff = (v) => `<b class="bp-tog ${v ? "on" : ""}"><i></i></b>`;

function settingsItems() {
  const D = bp.set.data || {};
  const P = D.info?.prefs || {};
  const U = D.upd, ST = D.setup, N = D.net;
  const items = [];
  const group = (g) => items.push({ group: g });
  const pref = (key, label, desc) => items.push({ kind: "pref", key, label, desc, value: !!P[key], icon: "screen" });

  group("Tela");
  items.push({ kind: "fs", label: "Tela cheia agora", desc: "Liga ou desliga a tela cheia desta janela (F11 no teclado).", value: !!D.fs, icon: "screen" });
  pref("start_bigpicture", "Abrir direto no Big Picture", "Na próxima vez, o PhysicFlix já abre aqui, em tela cheia.");
  pref("start_fullscreen", "Abrir em tela cheia", "Também fora do Big Picture.");
  pref("bp_exit_fullscreen", "Sair da tela cheia ao fechar o Big Picture", "Desligado, a janela continua em tela cheia.");
  pref("lite_mode", "Modo leve", "Desliga animações contínuas e o efeito de vidro. Use se o PC travar ou ficar lento.");

  group("Acervo");
  items.push({ kind: "act", act: "drives", label: "Procurar discos nos drives", desc: "Confere o que está no leitor de DVD/Blu-ray agora.", icon: "disc" });
  items.push({ kind: "act", act: "scan", label: "Escanear pastas de filmes", desc: "Procura vídeos novos nas pastas configuradas (inclusive as da rede).", icon: "folder" });
  items.push({ kind: "act", act: "enrich", label: "Buscar capas e sinopses que faltam", desc: D.info?.tmdb_ready ? "Consulta o TMDB para o que ainda está sem informações." : "Configure a chave do TMDB nos Primeiros passos.", icon: "star" });

  if (ST?.supported) {
    const missing = ST.packages.filter((p) => !p.installed && !p.system);
    const j = ST.job;
    items.push({ group: "Programas" });
    items.push({ kind: "act", act: "setup", icon: "download",
      label: j.running ? `Instalando… ${Math.round(j.percent)}%` : missing.length ? `Instalar programas que faltam (${missing.length})` : "Programas instalados",
      desc: j.running ? (j.log.at(-1) || "") : missing.length ? missing.map((p) => p.name).join(", ") : ST.packages.map((p) => p.name.split(" (")[0]).join(" · "),
      value: j.running ? "" : missing.length ? "" : "ok" });
  }

  if (N?.supported) {
    const f = N.folders.find((x) => x.default);
    group("Rede");
    items.push({ kind: "net", label: "Compartilhar a pasta Filmes na rede", value: !!f?.shared, icon: "net",
      desc: f?.shared ? `No outro PC: ${f.unc}` : `Os outros PCs da casa acessam \\${N.computer}\PhysicFlix-Filmes (pede permissão de administrador).` });
  }

  if (U) {
    group("Atualizações");
    const L = U.latest;
    if (U.ready) items.push({ kind: "act", act: "install", icon: "download", label: `Instalar a versão ${U.ready_label} e reiniciar`, desc: "O PhysicFlix fecha, atualiza e volta sozinho para o Big Picture." });
    else if (L && U.can_install) items.push({ kind: "act", act: "download", icon: "download", label: U.state === "downloading" ? `Baixando ${L.label}… ${U.total ? Math.round(U.done / U.total * 100) : 0}%` : `Baixar a versão ${L.label}`, desc: U.msg });
    items.push({ kind: "act", act: "check", icon: "refresh", label: `Procurar atualizações`, desc: `Versão atual: ${U.current}. ${U.state === "checking" ? "Procurando…" : U.msg || ""}` });
    pref("update_auto", "Procurar e baixar sozinho", "Confere ao abrir e a cada 6 horas.");
    pref("update_beta", "Receber versões de teste", "Saem antes das estáveis, mas podem ter problemas.");
  }

  group("Sistema");
  if (bp.onWizard) items.push({ kind: "act", act: "wizard", icon: "sparkle", label: "Primeiros passos", desc: "Refaz a configuração guiada (programas, TMDB, pastas, rede)." });
  items.push({ kind: "act", act: "profile", icon: "users", label: "Trocar de perfil", desc: "" });
  items.push({ kind: "act", act: "exit", icon: "logout", label: "Sair do Big Picture", desc: "Volta para a tela normal." });
  items.push({ kind: "act", act: "quit", icon: "power", label: "Fechar o PhysicFlix", desc: "" });
  items.forEach((it) => { if (it.kind === "pref") it.icon = it.key.startsWith("update") ? "refresh" : "screen"; });
  return items;
}

function renderSettings(nav = false) {
  if (!bp) return;
  const S = bp.set;
  const box = $("[data-settings]", bp.root);
  const keep = $(".bp-s-list", box)?.scrollTop || 0; // a lista é redesenhada a cada 1,5 s: não pode pular
  S.items = settingsItems();
  const sel = S.items.filter((x) => !x.group);
  S.i = Math.max(0, Math.min(S.i, sel.length - 1));
  const cur = sel[S.i];
  let n = -1;
  box.innerHTML = `<div class="bp-s-left"><span class="eyebrow">Configurações</span><h1>${esc(cur?.label || "")}</h1>
      <p>${esc(cur?.desc || "")}</p>
      ${S.data?.info ? `<p class="bp-s-ver">PhysicFlix ${esc(S.data.info.version_label || S.data.info.version)}</p>` : `<p><span class="spinner"></span></p>`}</div>
    <div class="bp-d-list bp-s-list">${S.items.map((it) => {
      if (it.group) return `<h4>${esc(it.group)}</h4>`;
      n++;
      const right = ["pref", "fs", "net"].includes(it.kind) ? onOff(it.value) : it.value === "ok" ? `<b class="ok">${icon("check")}</b>` : "";
      return `<div class="bp-item ${n === S.i ? "on" : ""}">${icon(it.icon || "gear")}<span>${esc(it.label)}</span>${right}</div>`;
    }).join("")}</div>`;
  const list = $(".bp-s-list", box);
  list.scrollTop = keep;
  $(".bp-item.on", box)?.scrollIntoView({ block: "nearest", behavior: nav ? "smooth" : "auto" });
}

async function settingsAction(a) {
  const S = bp.set;
  const sel = (S.items || []).filter((x) => !x.group);
  if (a === "back") { bp.section = 0; renderTabs(); return showSection(); }
  if (a === "up" || a === "down") {
    S.i = Math.max(0, Math.min(sel.length - 1, S.i + (a === "down" ? 1 : -1)));
    return renderSettings(true);
  }
  const it = sel[S.i];
  if (!it) return;
  const toggle = ["pref", "fs", "net"].includes(it.kind);
  if (!(a === "ok" || (toggle && (a === "left" || a === "right")))) return;
  const want = a === "left" ? false : a === "right" ? true : !it.value;
  try {
    if (it.kind === "pref") {
      if (want === it.value) return;
      await must("prefs_save", { [it.key]: want });
      if (it.key === "lite_mode") document.documentElement.classList.toggle("lite", want);
      return loadSettings(true);
    }
    if (it.kind === "fs") { await native.setFullscreen(want); return loadSettings(false); }
    if (it.kind === "net") {
      if (want === it.value) return;
      const f = S.data.net.folders.find((x) => x.default);
      toast("Confirme o pedido de administrador do Windows…");
      const r = want ? await must("net_enable", [f.path], S.data.net.access || "full", false) : await must("net_disable", [f.path]);
      S.data.net = r;
      toast(want ? `Pasta Filmes na rede: ${r.folders.find((x) => x.default)?.unc || ""}` : "Compartilhamento desligado.", "ok", 7000);
      return renderSettings();
    }
    switch (it.act) {
      case "drives": await must("scan_drives"); await refresh(); return toast("Drives conferidos.");
      case "scan": await must("local_scan"); return toast("Escaneando as pastas de filmes em segundo plano…");
      case "enrich": await must("enrich"); return toast("Buscando informações no TMDB em segundo plano…");
      case "setup": {
        const ST = S.data.setup;
        if (ST.job.running) return;
        const missing = ST.packages.filter((p) => !p.installed && !p.system).map((p) => p.key);
        if (!missing.length) return toast("Os programas já estão instalados.");
        await must("setup_start", missing, false);
        return loadSettings(false);
      }
      case "check": toast("Procurando atualizações…"); await must("update_check"); return loadSettings(false);
      case "download": await must("update_download"); return loadSettings(false);
      case "install":
        await must("update_install", true);
        return toast("Instalando a atualização. O PhysicFlix volta sozinho em instantes.", "ok", 8000);
      case "wizard": { const w = bp.onWizard; closeBigPicture(); return w(); }
      case "profile": return bp.onSwitchProfile?.();
      case "exit": return closeBigPicture();
      case "quit": return native.quit();
    }
  } catch (e) { fail(e); }
}

export function bigPictureHint() {
  toast("Controle conectado. Aperte Start para entrar no modo Big Picture.");
}
