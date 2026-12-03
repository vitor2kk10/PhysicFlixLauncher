// Casca principal: barra de navegação, início (hero + fileiras) e páginas em grade.
import { must } from "../api.js";
import { byId, onChange, refresh, sortTitles, store, subtitle } from "../store.js";
import { $, $$, debounce, el, esc, fail, icon, imgLoad, popMenu, toast } from "../ui.js";
import { openDetail } from "./detail.js";
import { identifyDisc } from "./identify.js";
import { creatorPage, initAuthorChip } from "./creator.js";
import { initJobChip, openRip, showProgress } from "./rip.js";
import { openSettings } from "./settings.js";
import { discFound, titleFound } from "./found.js";

const TABS = [
  ["home", "Início"], ["movies", "Filmes"], ["series", "Séries"],
  ["list", "Minha lista"], ["towatch", "Para assistir"], ["discs", "Discos"], ["create", "Criar"],
];

let ui = null;
let subscribed = false;

const shellOpts = {};

export function shell(app, { onSwitchProfile, onBigPicture, onWizard }) {
  shellOpts.onWizard = onWizard;
  const screen = el(`<div class="screen enter" id="main">
    <nav class="nav glass flat">
      <div class="logo"><span class="disc"></span><span>physic<b>flix</b></span></div>
      <div class="tabs">${TABS.map(([k, l]) => `<button class="tab" data-tab="${k}">${l}<span class="count" data-count="${k}"></span></button>`).join("")}</div>
      <div class="nav-right">
        <div class="search"><button class="icon-btn" title="Buscar">${icon("search")}</button><input placeholder="Títulos, rótulos de disco…"></div>
        <button class="job-chip hidden" id="job-chip" title="Extração em andamento"><i></i>${icon("disc")}<b>0%</b></button>
        <button class="job-chip author hidden" id="author-chip" title="Criação de disco em andamento"><i></i>${icon("disc")}<b>0%</b></button>
        <button class="icon-btn" data-bp title="Modo Big Picture (controle)">${icon("gamepad")}</button>
        <button class="drive-pill" title="Escanear drives">${icon("refresh")}<span>Drives</span><i class="dot"></i></button>
        <button class="me" title="Perfil"><img alt="">${icon("chevron")}</button>
      </div>
    </nav>
    <div id="page"></div>
  </div>`);
  app.replaceChildren(screen);
  ui = { screen, page: $("#page", screen), tab: "home", query: "", sort: {}, heroTimer: null, onSwitchProfile };

  $$(".tab", screen).forEach((b) => (b.onclick = () => go(b.dataset.tab)));
  screen.addEventListener("scroll", () => $(".nav", screen).classList.toggle("flat", screen.scrollTop < 30), { passive: true });

  const search = $(".search", screen), input = $("input", search);
  $(".icon-btn", search).onclick = () => { search.classList.add("open"); input.focus(); };
  input.onblur = () => { if (!input.value) search.classList.remove("open"); };
  input.oninput = debounce(() => { ui.query = input.value.trim().toLowerCase(); go(ui.query ? "search" : "home"); }, 180);
  input.onkeydown = (e) => { if (e.key === "Escape") { input.value = ""; input.blur(); ui.query = ""; go("home"); } };

  $(".drive-pill", screen).onclick = () => scan(true);
  $("[data-bp]", screen).onclick = onBigPicture;
  $("#job-chip", screen).onclick = async () => { const r = await must("rip_status"); showProgress(r.job); };
  initJobChip();
  initAuthorChip();
  $("#author-chip", screen).onclick = () => go("create");
  const me = $(".me", screen);
  $("img", me).src = store.profile.avatar;
  me.onclick = () => popMenu(me, [
    { img: store.profile.avatar, label: store.profile.name, run: () => {} },
    "-",
    { icon: "users", label: "Trocar de perfil", run: onSwitchProfile },
    { icon: "gamepad", label: "Modo Big Picture", run: onBigPicture },
    { icon: "gear", label: "Configurações", run: () => openSettings({ onWizard }) },
  ]);

  if (!subscribed) { onChange(render); subscribed = true; }
  render();
  startDrivePolling();
}

function go(tab) {
  ui.tab = tab;
  if (tab !== "search") {
    const input = $(".search input", ui.screen);
    if (input.value) { input.value = ""; ui.query = ""; $(".search", ui.screen).classList.remove("open"); }
  }
  ui.screen.scrollTo({ top: 0 });
  render();
}

// ------------------------------------------------------------------ drives --
let pollTimer = null, lastSig = "";
function startDrivePolling() {
  clearInterval(pollTimer);
  pollTimer = setInterval(() => { if (!document.hidden) scan(false); }, 7000);
}

let scanning = false;
async function scan(manual) {
  const pill = $(".drive-pill", ui?.screen || document);
  if (!pill || scanning) return; // a leitura anterior ainda não voltou (disco girando)
  scanning = true;
  if (manual) pill.classList.add("busy");
  try {
    const r = await must("scan_drives");
    const sig = JSON.stringify(r.drives.map((d) => [d.drive, d.label, d.serial]));
    if (sig !== lastSig || manual) {
      const isNew = lastSig !== "" && sig !== lastSig;
      lastSig = sig;
      await refresh();
      const inserted = r.drives.find((d) => d.disc_present && d.disc_id);
      if (isNew && inserted) {
        const un = store.unidentified.find((d) => d.id === inserted.disc_id);
        const known = store.titles.find((t) => t.discs.some((d) => d.id === inserted.disc_id));
        if (un) discFound(un);
        else if (known) titleFound(known.id, inserted.disc_id);
        else toast(`${inserted.label} no drive.`);
      } else if (manual) toast(r.drives.length ? "Drives verificados." : "Nenhum drive óptico encontrado.");
    }
  } catch (e) { if (manual) fail(e); }
  scanning = false;
  pill.classList.remove("busy");
}

// ------------------------------------------------------------------ cartões --
export function card(t, { wide = false } = {}) {
  const img = wide ? (t.backdrop_url || t.poster_url) : t.poster_url;
  const badges = [];
  if (t.inDrive) badges.push(`<span class="badge live">${icon("disc")} No drive</span>`);
  if (t.discs.length > 1) badges.push(`<span class="badge">${t.discs.length} discos</span>`);
  const bar = t.resume ? t.resumePct : (t.kind === "series" && t.seriesPct > 0 && t.seriesPct < 100 ? t.seriesPct : null);
  return `<button class="card ${wide ? "wide" : ""}" data-title="${t.id}">
    <div class="poster">
      ${img ? `<img data-src="${esc(img)}" alt="" loading="lazy">` : `<div class="placeholder"><div class="disc-art"></div><span>${esc(t.title)}</span></div>`}
      <div class="badges">${badges.join("")}</div>
      ${t.user.watched ? `<span class="watched-mark" title="Assistido">${icon("check")}</span>` : ""}
      ${bar != null ? `<div class="bar"><i style="width:${bar.toFixed(1)}%"></i></div>` : ""}
    </div>
    <div class="cap"><b>${esc(t.title)}</b><span>${esc(subtitle(t))}</span></div>
  </button>`;
}

function discCard(d) {
  return `<button class="card" data-disc="${d.id}">
    <div class="poster"><div class="placeholder"><div class="disc-art"></div><span>${esc(d.guessed_title || d.label)}</span></div>
      <div class="badges"><span class="badge new">Identificar</span>${d.in_drive ? `<span class="badge live">${icon("disc")} No drive</span>` : ""}</div></div>
    <div class="cap"><b>${esc(d.label)}</b><span>${d.disc_type === "bluray" ? "Blu-ray" : "DVD"} · sem identificação</span></div>
  </button>`;
}

function bindCards(root) {
  $$("[data-title]", root).forEach((b) => (b.onclick = () => openDetail(+b.dataset.title)));
  $$("[data-disc]", root).forEach((b) => (b.onclick = () => {
    const d = store.unidentified.find((x) => x.id === +b.dataset.disc);
    if (d) identifyDisc(d);
  }));
  imgLoad(root);
}

function row(title, items, { sub = "", wide = false, discs = [] } = {}) {
  if (!items.length && !discs.length) return "";
  return `<section class="row"><div class="row-head"><h2>${esc(title)}</h2>${sub ? `<span class="sub">${esc(sub)}</span>` : ""}</div>
    <div class="track-wrap"><button class="track-arrow l">${icon("left")}</button>
      <div class="track">${discs.map(discCard).join("")}${items.map((t) => card(t, { wide })).join("")}</div>
      <button class="track-arrow r">${icon("right")}</button></div></section>`;
}

function bindTracks(root) {
  $$(".track-wrap", root).forEach((w) => {
    const tr = $(".track", w);
    const fits = tr.scrollWidth <= tr.clientWidth + 4;
    $(".l", w).classList.toggle("hidden", fits);
    $(".r", w).classList.toggle("hidden", fits);
    $(".l", w).onclick = () => tr.scrollBy({ left: -tr.clientWidth * 0.8 });
    $(".r", w).onclick = () => tr.scrollBy({ left: tr.clientWidth * 0.8 });
  });
}

// ------------------------------------------------------------------ render --
function render() {
  if (!ui) return;
  const T = store.titles;
  const counts = {
    movies: T.filter((t) => t.kind === "movie").length,
    series: T.filter((t) => t.kind === "series").length,
    list: T.filter((t) => t.user.in_list).length,
    towatch: T.filter((t) => t.user.to_watch).length,
    discs: T.reduce((n, t) => n + t.discs.length, 0) + store.unidentified.length,
  };
  $$("[data-count]", ui.screen).forEach((s) => (s.textContent = counts[s.dataset.count] ?? ""));
  $$(".tab", ui.screen).forEach((b) => b.classList.toggle("on", b.dataset.tab === ui.tab));
  const live = store.drives.filter((d) => d.disc_present && d.label);
  const pill = $(".drive-pill", ui.screen);
  pill.classList.toggle("live", live.length > 0);
  $("span", pill).textContent = live.length ? live.map((d) => d.label).join(", ") : (store.drives.length ? "Drive vazio" : "Drives");

  clearInterval(ui.heroTimer);
  const page = ui.page;
  if (ui.tab === "create") {
    // a tela de criação tem estado próprio; atualizações do acervo não a redesenham
    if (!$(".creator", page)) creatorPage(page);
    return;
  }
  if (ui.tab === "home") page.innerHTML = home();
  else if (ui.tab === "discs") page.innerHTML = discsPage();
  else page.innerHTML = gridPage(ui.tab);
  bindCards(page);
  bindTracks(page);
  if (ui.tab === "home") bindHero(page);
  if (ui.tab === "discs") bindDiscs(page);
  const sort = $("[data-sort]", page);
  if (sort) sort.onchange = () => { ui.sort[ui.tab] = sort.value; render(); };
  const filt = $("[data-filter]", page);
  if (filt) filt.onchange = () => { ui.sort[ui.tab + ":f"] = filt.value; render(); };
  $$("[data-go]", page).forEach((b) => (b.onclick = () => go(b.dataset.go)));
  $$("[data-scan]", page).forEach((b) => (b.onclick = () => scan(true)));
  $$("[data-settings]", page).forEach((b) => (b.onclick = () => openSettings({ onWizard: shellOpts.onWizard })));
}

function heroPicks() {
  const T = store.titles.filter((t) => t.backdrop_url || t.poster_url);
  const score = (t) => (t.inDrive ? 100 : 0) + (t.resume ? 50 : 0) + (t.user.in_list ? 20 : 0) + (t.user.to_watch ? 15 : 0)
    + (t.backdrop_url ? 10 : 0) + (t.tmdb_rating || 0);
  return [...T].sort((a, b) => score(b) - score(a)).slice(0, 6);
}

function home() {
  const T = store.titles;
  if (!T.length && !store.unidentified.length) {
    return `<div class="page-top"><div class="empty"><div class="art"></div><h3>Seu acervo começa aqui</h3>
      <p>Insira um DVD ou Blu-ray e clique em escanear. ${store.tmdbReady ? "" : "Para capas e sinopses, configure a chave do TMDB."}</p>
      <div class="actions" style="justify-content:center"><button class="btn btn-primary" data-scan>${icon("refresh")} Escanear drives</button>
      ${store.tmdbReady ? "" : `<button class="btn btn-glass" data-settings>${icon("gear")} Configurações</button>`}</div></div></div>`;
  }
  const picks = heroPicks();
  const recent = (a, b) => (b.lastPlayed || "").localeCompare(a.lastPlayed || "");
  const cont = T.filter((t) => t.resume || (t.kind === "series" && t.seriesPct > 0 && t.seriesPct < 100)).sort(recent);
  const inDrive = T.filter((t) => t.inDrive);
  const undrive = store.unidentified.filter((d) => d.in_drive);
  const unrest = store.unidentified.filter((d) => !d.in_drive);
  const watched = T.filter((t) => t.user.watched).sort((a, b) => (b.user.watched_at || "").localeCompare(a.user.watched_at || ""));
  const top = T.filter((t) => (t.user.rating || 0) >= 4).sort((a, b) => b.user.rating - a.user.rating);
  return `${picks.length ? heroHtml(picks) : '<div class="page-top"></div>'}
    <div class="rows" ${picks.length ? "" : 'style="margin-top:0"'}>
      ${row("No drive agora", inDrive, { discs: undrive, sub: "pronto para tocar" })}
      ${row("Continuar assistindo", cont, { wide: true })}
      ${row("Discos para identificar", [], { discs: unrest, sub: `${unrest.length} sem capa nem obra` })}
      ${row("Minha lista", T.filter((t) => t.user.in_list))}
      ${row("Para assistir", T.filter((t) => t.user.to_watch))}
      ${row("Séries", sortTitles(T.filter((t) => t.kind === "series"), "az"))}
      ${row("Filmes", sortTitles(T.filter((t) => t.kind === "movie"), "az"))}
      ${row("Suas melhores notas", top)}
      ${row("Assistidos recentemente", watched.slice(0, 20))}
      ${row("Chegaram ao acervo", sortTitles(T, "added").slice(0, 16))}
    </div>`;
}

function heroHtml(picks) {
  return `<header class="hero">
    <div class="hero-bg">${picks.map((t, i) => {
      const img = t.backdrop_url || t.poster_url;
      return `<div class="layer ${t.backdrop_url ? "" : "poster"} ${i === 0 ? "show" : ""}" data-i="${i}" style="background-image:url('${esc(img)}')"></div>`;
    }).join("")}</div>
    <div class="hero-card glass" data-hero></div>
    ${picks.length > 1 ? `<div class="hero-dots">${picks.map((_, i) => `<button data-dot="${i}" class="${i ? "" : "on"}"></button>`).join("")}</div>` : ""}
  </header>`;
}

function heroCard(t) {
  const why = t.inDrive ? "No drive agora" : t.resume ? "Continue de onde parou" : t.user.in_list ? "Da sua lista" : t.kind === "series" ? "Série do acervo" : "Do seu acervo";
  return `<span class="eyebrow">${why}</span><h1>${esc(t.title)}</h1>
    <div class="meta">${t.tmdb_rating ? `<span class="score">${icon("star")} ${t.tmdb_rating.toFixed(1)}</span>` : ""}
      <span>${esc(subtitle(t))}</span>${t.genres ? `<span>${esc(t.genres.split(", ").slice(0, 3).join(" · "))}</span>` : ""}
      ${t.user.watched ? `<span class="chip teal">${icon("check")} Assistido</span>` : ""}</div>
    ${t.synopsis ? `<p class="syn">${esc(t.synopsis)}</p>` : "<p></p>"}
    <div class="actions"><button class="btn btn-primary" data-act="play">${icon("play")} ${t.resume ? "Continuar" : "Assistir"}</button>
      <button class="btn btn-glass" data-act="info">${icon("info")} Detalhes</button>
      <button class="btn btn-glass ${t.user.in_list ? "on" : ""}" data-act="list">${icon(t.user.in_list ? "check" : "plus")} Minha lista</button></div>`;
}

function bindHero(page) {
  const picks = heroPicks();
  if (!picks.length) return;
  const box = $("[data-hero]", page);
  let i = 0;
  const show = (n) => {
    i = (n + picks.length) % picks.length;
    const t = picks[i];
    $$(".hero-bg .layer", page).forEach((l) => l.classList.toggle("show", +l.dataset.i === i));
    $$("[data-dot]", page).forEach((d) => d.classList.toggle("on", +d.dataset.dot === i));
    box.style.animation = "none"; void box.offsetWidth; box.style.animation = "";
    box.innerHTML = heroCard(t);
    $("[data-act=info]", box).onclick = () => openDetail(t.id);
    $("[data-act=play]", box).onclick = () => openDetail(t.id, { autoplay: true });
    $("[data-act=list]", box).onclick = async () => {
      await must("title_flags", store.profile.id, t.id, { in_list: !t.user.in_list }).catch(fail);
      await refresh();
    };
  };
  show(0);
  $$("[data-dot]", page).forEach((d) => (d.onclick = () => { show(+d.dataset.dot); restart(); }));
  const restart = () => { clearInterval(ui.heroTimer); ui.heroTimer = setInterval(() => show(i + 1), 9000); };
  if (picks.length > 1) restart();
}

const PAGES = {
  movies: ["Filmes", (t) => t.kind === "movie"],
  series: ["Séries", (t) => t.kind === "series"],
  list: ["Minha lista", (t) => t.user.in_list],
  towatch: ["Para assistir", (t) => t.user.to_watch],
  search: ["Resultados", (t) => t.search.includes(ui.query)],
};

function gridPage(tab) {
  const [title, pred] = PAGES[tab] || PAGES.movies;
  const sort = ui.sort[tab] || (tab === "search" ? "az" : "added");
  const filter = ui.sort[tab + ":f"] || "all";
  let items = sortTitles(store.titles.filter(pred), sort);
  if (filter === "unwatched") items = items.filter((t) => !t.user.watched);
  if (filter === "watched") items = items.filter((t) => t.user.watched);
  if (filter === "drive") items = items.filter((t) => t.inDrive);
  const discs = tab === "search" ? store.unidentified.filter((d) => d.label.toLowerCase().includes(ui.query)) : [];
  const emptyMsg = {
    list: "Use o botão “Minha lista” em qualquer título para guardá-lo aqui.",
    towatch: "Marque “Para assistir” nos títulos que você quer ver em breve.",
    search: `Nada encontrado para “${esc(ui.query)}”.`,
  }[tab] || "Nada por aqui ainda.";
  return `<div class="page-top"><div class="page-head"><h1>${title}</h1><span class="sub" style="color:var(--ink-3)">${items.length} ${items.length === 1 ? "título" : "títulos"}</span>
      <div class="tools">
        <select class="input" data-filter><option value="all">Todos</option><option value="unwatched" ${filter === "unwatched" ? "selected" : ""}>Não assistidos</option>
          <option value="watched" ${filter === "watched" ? "selected" : ""}>Assistidos</option><option value="drive" ${filter === "drive" ? "selected" : ""}>No drive</option></select>
        <select class="input" data-sort>${[["added", "Adicionados"], ["az", "A–Z"], ["year", "Ano"], ["rating", "Minha nota"], ["tmdb", "Nota TMDB"]]
          .map(([v, l]) => `<option value="${v}" ${v === sort ? "selected" : ""}>${l}</option>`).join("")}</select>
      </div></div>
    ${items.length || discs.length ? `<div class="grid">${discs.map(discCard).join("")}${items.map((t) => card(t)).join("")}</div>`
      : `<div class="empty"><div class="art"></div><h3>Vazio</h3><p>${emptyMsg}</p></div>`}</div>`;
}

function discsPage() {
  const all = [
    ...store.unidentified.map((d) => ({ d, t: null })),
    ...store.titles.flatMap((t) => t.discs.map((d) => ({ d, t }))),
  ].sort((a, b) => (b.d.in_drive - a.d.in_drive) || (a.t ? 1 : 0) - (b.t ? 1 : 0)
    || (a.t?.title || "").localeCompare(b.t?.title || "", "pt-BR") || (a.d.season_number || 0) - (b.d.season_number || 0)
    || (a.d.disc_number || 0) - (b.d.disc_number || 0));
  return `<div class="page-top"><div class="page-head"><h1>Discos</h1><span class="sub" style="color:var(--ink-3)">${all.length} mídias físicas</span>
      <div class="tools"><button class="btn btn-glass btn-sm" data-scan>${icon("refresh")} Escanear drives</button></div></div>
    <div class="disc-list">${all.map(({ d, t }) => `
      <div class="disc-row glass">
        <div class="thumb">${t?.poster_url ? `<img data-src="${esc(t.poster_url)}" alt="">` : ""}</div>
        <div class="info"><b>${esc(t ? t.title : d.guessed_title || d.label)}</b>
          <span>${d.disc_type === "bluray" ? "Blu-ray" : "DVD"}${d.season_number != null ? ` · Temporada ${d.season_number}` : ""}${d.disc_number ? ` · Disco ${d.disc_number}` : ""}${d.note ? ` · ${esc(d.note)}` : ""}</span>
          <div class="label">${esc(d.label)}</div></div>
        ${d.in_drive ? `<span class="chip teal">${icon("disc")} No drive</span>` : ""}
        ${d.in_drive ? `<button class="btn btn-glass btn-sm" data-rip="${d.id}">${icon("upload")} Extrair</button>` : ""}
        ${t ? `<button class="btn btn-glass btn-sm" data-title="${t.id}">Abrir</button>` : `<button class="btn btn-accent btn-sm" data-disc="${d.id}">Identificar</button>`}
      </div>`).join("")}</div></div>`;
}

function bindDiscs(page) {
  const all = [...store.unidentified, ...store.titles.flatMap((t) => t.discs)];
  $$("[data-rip]", page).forEach((b) => (b.onclick = () => openRip(all.find((d) => d.id === +b.dataset.rip))));
}

export function currentTab() { return ui?.tab; }
export { byId };
