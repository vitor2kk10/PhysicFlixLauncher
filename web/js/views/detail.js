// Painel de detalhes de uma obra (filme ou série) com discos, episódios e notas.
import { must } from "../api.js";
import { byId, onChange, refresh, store, subtitle } from "../store.js";
import { $, $$, confirmBox, el, esc, fail, fmtDur, icon, imgLoad, modal, overlay, toast } from "../ui.js";
import { pickFromTmdb } from "./identify.js";
import { openRip } from "./rip.js";

const pid = () => store.profile.id;

export function openDetail(id, { autoplay = false } = {}) {
  let t = byId(id);
  if (!t) return;
  let season = null;
  const o = overlay("", { onClose: () => off() });
  const paint = () => {
    t = byId(t.id);
    if (!t) return o.close();
    const seasons = seasonGroups(t);
    if (t.kind === "series" && (season === null || !seasons.some((s) => s.key === season))) season = defaultSeason(t, seasons);
    const scroll = o.root.scrollTop;
    o.sheet.innerHTML = html(t, seasons, season);
    o.root.scrollTop = scroll;
    bind(o, t, (s) => { season = s; paint(); });
    imgLoad(o.sheet);
  };
  const off = onChange(paint);
  paint();
  if (autoplay) play(t);
}

function seasonGroups(t) {
  const map = new Map();
  const slot = (key) => { if (!map.has(key)) map.set(key, { discs: [], files: [] }); return map.get(key); };
  for (const d of t.discs) slot(d.season_number ?? -1).discs.push(d);
  for (const f of t.files) slot(f.season_number ?? -1).files.push(f);
  return [...map.entries()].sort((a, b) => a[0] - b[0]).map(([key, g]) => ({
    key, discs: g.discs.sort((a, b) => (a.disc_number || 99) - (b.disc_number || 99)),
    files: g.files.sort((a, b) => (a.episode || 0) - (b.episode || 0)),
    info: t.seasons.find((s) => s.season_number === key) || null,
  }));
}

function defaultSeason(t, groups) {
  const live = groups.find((g) => g.discs.some((d) => d.in_drive));
  if (live) return live.key;
  const unfinished = groups.find((g) => g.discs.some((d) => !d.user.watched) || g.files.some((f) => !f.progress?.finished));
  return (unfinished || groups[0])?.key ?? null;
}

function stars(rating) {
  return `<div class="stars" data-stars>${[1, 2, 3, 4, 5].map((n) => {
    const fill = Math.max(0, Math.min(1, (rating || 0) - (n - 1)));
    return `<button data-star="${n}" title="${n} estrela${n > 1 ? "s" : ""}">${icon("star")}<span class="fill" style="width:${fill * 100}%">${icon("star")}</span></button>`;
  }).join("")}</div>`;
}

function html(t, groups, season) {
  const u = t.user;
  const bg = t.backdrop_url || t.poster_url;
  const resume = t.resume;
  return `
  <button class="icon-btn close" data-close title="Fechar">${icon("x")}</button>
  <div class="d-hero">
    <div class="bg" style="${bg ? `background-image:url('${esc(bg)}')` : ""}"></div>
    <div class="content">
      <div class="poster">${t.poster_url ? `<img src="${esc(t.poster_url)}" alt="" onerror="this.remove()">` : ""}</div>
      <div style="flex:1;min-width:0">
        <span class="eyebrow">${t.kind === "series" ? "Série" : "Filme"}${t.inDrive ? " · no drive" : ""}</span>
        <h1>${esc(t.title)}</h1>
        ${t.original_title ? `<div class="orig">${esc(t.original_title)}</div>` : ""}
        <div class="meta">${t.tmdb_rating ? `<span class="score">${icon("star")} ${t.tmdb_rating.toFixed(1)}</span>` : ""}
          <span>${esc(subtitle(t))}</span>${t.runtime ? `<span>${fmtDur(t.runtime * 60)}</span>` : ""}
          ${u.watched ? `<span class="chip teal">${icon("check")} Assistido</span>` : ""}</div>
        <div class="actions" style="margin-top:20px">
          <button class="btn btn-primary" data-play>${icon("play")} ${resume ? "Continuar" : t.inDrive || t.playable.length ? "Assistir" : "Tocar"}</button>
          <button class="btn btn-glass ${u.in_list ? "on" : ""}" data-flag="in_list">${icon(u.in_list ? "check" : "plus")} Minha lista</button>
          <button class="btn btn-glass ${u.to_watch ? "on" : ""}" data-flag="to_watch">${icon("bookmark")} Para assistir</button>
          <button class="btn btn-glass ${u.watched ? "on" : ""}" data-flag="watched">${icon("check")} ${u.watched ? "Assistido" : "Marcar assistido"}</button>
        </div>
        ${resume ? `<div class="hint" style="margin-top:10px">Parou em ${fmtDur(resume.progress.position_s)} de ${fmtDur(resume.progress.duration_s)} · ${esc(resume.name || "")}</div>` : ""}
      </div>
    </div>
  </div>
  <div class="d-body">
    <div>
      ${t.synopsis ? `<p class="syn">${esc(t.synopsis)}</p>` : `<p class="hint">Sem sinopse. Use “Editar informações” para buscar no TMDB.</p>`}
      ${t.kind === "series" ? seriesBlock(t, groups, season) : moviesBlock(t)}
    </div>
    <aside class="side-box">
      <div><div class="k">Sua nota</div>${stars(u.rating)}<div class="hint">${u.rating ? `${u.rating.toString().replace(".", ",")} de 5` : "Toque para avaliar"}</div></div>
      ${t.genres ? `<div><div class="k">Gêneros</div>${esc(t.genres)}</div>` : ""}
      ${t.year ? `<div><div class="k">Ano</div>${esc(t.year)}</div>` : ""}
      <div><div class="k">No acervo</div>${t.discs.length} ${t.discs.length === 1 ? "disco" : "discos"}${t.files.length ? ` · ${t.files.length} arquivo(s)` : ""}</div>
      <div style="display:grid;gap:8px;margin-top:6px">
        <button class="btn btn-glass btn-sm" data-edit>${icon("edit")} Editar informações</button>
        <button class="btn btn-glass btn-sm" data-link>${icon("link")} Adicionar disco a esta obra</button>
      </div>
    </aside>
  </div>`;
}

function discMedia(d, t) {
  const eps = d.episode_count ? Array.from({ length: d.episode_count }, (_, i) => i + 1) : [];
  const first = d.first_episode || null;
  const name = t.kind === "series"
    ? `Disco ${d.disc_number || "?"}${first && d.episode_count ? ` · episódios ${first}–${first + d.episode_count - 1}` : ""}`
    : `${d.disc_type === "bluray" ? "Blu-ray" : "DVD"}${d.disc_number ? ` · disco ${d.disc_number}` : ""}${d.note ? ` · ${esc(d.note)}` : ""}`;
  return `<div class="media ${d.in_drive ? "in-drive" : ""}" data-disc="${d.id}">
    <div class="top"><div class="disc-ico"></div>
      <div class="t"><b>${name}</b><span>${esc(d.label)}${d.in_drive ? " · no drive agora" : ""}${d.user.last_played_at ? ` · tocado em ${new Date(d.user.last_played_at).toLocaleDateString("pt-BR")}` : ""}</span></div>
      <div class="btns">
        <button class="btn ${d.in_drive ? "btn-primary" : "btn-glass"} btn-sm" data-play-disc>${icon("play")} Tocar disco</button>
        <button class="icon-btn ${d.user.watched ? "" : ""}" data-disc-watched title="${d.user.watched ? "Desmarcar assistido" : "Marcar disco como assistido"}" style="${d.user.watched ? "color:var(--teal)" : ""}">${icon("check")}</button>
        ${d.in_drive ? `<button class="icon-btn" data-disc-rip title="Extrair disco (MKV, ISO ou cópia)">${icon("upload")}</button>` : ""}
        <button class="icon-btn" data-disc-edit title="Editar disco">${icon("edit")}</button>
      </div></div>
    ${eps.length ? `<div class="ep-grid">${eps.map((e) => `<button class="ep ${d.user.watched_episodes.includes(e) ? "on" : ""}" data-ep="${e}" title="Episódio ${first ? first + e - 1 : e}">${first ? first + e - 1 : e}</button>`).join("")}</div>`
      : t.kind === "series" ? `<div class="hint" style="margin-top:10px">Informe quantos episódios tem este disco (lápis) para marcar episódio por episódio.</div>` : ""}
    ${fileList(d.files)}
  </div>`;
}

function fileList(files) {
  if (!files?.length) return "";
  return `<div class="file-list">${files.map((f) => {
    const p = f.progress;
    const pct = p && p.duration_s ? (p.finished ? 100 : (p.position_s / p.duration_s) * 100) : 0;
    return `<div class="file ${f.exists ? "" : "missing"}">${icon("file")}<span class="grow" title="${esc(f.path)}">${f.episode ? `Ep. ${f.episode} · ` : ""}${esc(f.name || f.path.split(/[\\/]/).pop())}</span>
      ${pct ? `<span class="mini-bar"><i style="width:${pct}%"></i></span>` : ""}
      ${f.duration_s ? `<span class="hint">${fmtDur(f.duration_s)}</span>` : ""}
      ${f.source === "local" ? `<button class="icon-btn" data-file-fix="${f.id}" title="Corrigir identificação">${icon("edit")}</button>` : ""}
      ${f.exists ? `<button class="btn btn-glass btn-sm" data-play-file="${f.id}">${icon("play")}</button>` : `<span class="hint">não encontrado</span>`}</div>`;
  }).join("")}</div>`;
}

function moviesBlock(t) {
  return `<div class="section-title">Mídias<span class="line"></span></div>
    <div class="media-list">${t.discs.map((d) => discMedia(d, t)).join("")}</div>
    ${t.files.length ? `<div class="section-title" style="font-size:15px">Arquivos no computador<span class="line"></span></div>${fileList(t.files)}` : ""}`;
}

function seriesBlock(t, groups, season) {
  if (!groups.length) return `<div class="section-title">Discos<span class="line"></span></div><p class="hint">Nenhum disco ligado a esta série.</p>`;
  const g = groups.find((x) => x.key === season) || groups[0];
  const info = g.info;
  return `<div class="section-title">Temporadas<span class="line"></span></div>
    <div class="season-pills">${groups.map((x) => {
      const done = x.discs.every((d) => d.user.watched) && x.files.every((f) => f.progress?.finished);
      return `<button class="${x.key === g.key ? "on" : ""}" data-season="${x.key}">${x.key === -1 ? "Sem temporada" : x.info?.name || `Temporada ${x.key}`}<span class="n">${done ? "✓" : x.discs.length + x.files.length}</span></button>`;
    }).join("")}</div>
    ${info && (info.synopsis || info.poster_url) ? `<div class="season-head">${info.poster_url ? `<img src="${esc(info.poster_url)}" alt="" onerror="this.remove()">` : ""}
      <div><b>${esc(info.name || `Temporada ${info.season_number}`)}</b>${info.episode_count ? `<span class="hint"> · ${info.episode_count} episódios${info.year ? ` · ${info.year}` : ""}</span>` : ""}
      ${info.synopsis ? `<p>${esc(info.synopsis)}</p>` : ""}</div></div>` : ""}
    <div class="media-list">${g.discs.map((d) => discMedia(d, t)).join("")}</div>
    ${g.files.length ? `<div class="section-title" style="font-size:15px">Arquivos no computador<span class="line"></span></div>${fileList(g.files)}` : ""}`;
}

// ------------------------------------------------------------------ ações --
function bind(o, t, setSeason) {
  const s = o.sheet;
  $("[data-close]", s).onclick = o.close;
  $("[data-play]", s).onclick = () => play(t);
  $$("[data-flag]", s).forEach((b) => (b.onclick = () => act(() => must("title_flags", pid(), t.id, { [b.dataset.flag]: !t.user[b.dataset.flag] }))));
  $$("[data-star]", s).forEach((b) => (b.onclick = (e) => {
    const n = +b.dataset.star;
    const half = e.offsetX < b.clientWidth / 2;
    let v = half ? n - 0.5 : n;
    if (t.user.rating === v) v = null;
    act(() => must("title_flags", pid(), t.id, { rating: v }));
  }));
  $$("[data-season]", s).forEach((b) => (b.onclick = () => setSeason(+b.dataset.season)));
  $$("[data-disc]", s).forEach((m) => {
    const d = t.discs.find((x) => x.id === +m.dataset.disc);
    $("[data-play-disc]", m).onclick = () => playDisc(d);
    $("[data-disc-watched]", m).onclick = () => act(() => must("disc_watched", pid(), d.id, !d.user.watched));
    $("[data-disc-edit]", m).onclick = () => editDisc(d, t);
    const rip = $("[data-disc-rip]", m);
    if (rip) rip.onclick = () => openRip(d);
    $$("[data-ep]", m).forEach((b) => (b.onclick = () => act(() => must("episode_toggle", pid(), d.id, +b.dataset.ep))));
  });
  $$("[data-play-file]", s).forEach((b) => (b.onclick = () => playFile(+b.dataset.playFile)));
  $$("[data-file-fix]", s).forEach((b) => (b.onclick = () => fixFile(t.allFiles.find((f) => f.id === +b.dataset.fileFix), t)));
  $("[data-edit]", s).onclick = () => editTitle(t);
  $("[data-link]", s).onclick = () => linkDisc(t);
}

async function act(fn) {
  try { await fn(); await refresh(); } catch (e) { fail(e); }
}

export async function play(t) {
  if (t.resume) return playFile(t.resume.id);
  // série: próximo episódio não assistido que tenha arquivo
  const files = t.playable.filter((f) => !(f.progress && f.progress.finished));
  if (files.length && t.kind === "series") return playFile(files[0].id);
  if (t.playable.length && t.kind === "movie") return playFile(t.playable[0].id);
  const live = t.discs.find((d) => d.in_drive);
  if (live) return playDisc(live);
  if (t.discs.length) {
    const next = t.discs.find((d) => !d.user.watched) || t.discs[0];
    toast(`Insira o disco “${next.label}” no drive para assistir.`, "ok", 5000);
  } else toast("Nada para tocar ainda.");
}

export async function playDisc(d) {
  try { await must("play_disc", pid(), d.id); toast("Abrindo o disco no VLC…"); await refresh(); } catch (e) { fail(e); }
}

export async function playFile(fid) {
  try {
    const r = await must("play_file", pid(), fid);
    toast(r.resumed_at ? `Continuando de ${fmtDur(r.resumed_at)}…` : "Abrindo no VLC…");
  } catch (e) { fail(e); }
}

// ------------------------------------------------------------ edição --
function editDisc(d, t) {
  const m = modal(`<h2>Disco ${esc(d.label)}</h2>
    <p class="lead">Ajuste a posição do disco na obra e quantos episódios ele tem.</p>
    <div class="form-grid">
      ${t.kind === "series" ? `<label class="field">Temporada<input class="input" type="number" min="0" name="season_number" value="${d.season_number ?? ""}"></label>` : ""}
      <label class="field">Número do disco<input class="input" type="number" min="1" name="disc_number" value="${d.disc_number ?? ""}"></label>
      ${t.kind === "series" ? `<label class="field">Episódios neste disco<input class="input" type="number" min="0" name="episode_count" value="${d.episode_count ?? ""}"></label>
      <label class="field">Primeiro episódio (da temporada)<input class="input" type="number" min="1" name="first_episode" value="${d.first_episode ?? ""}" placeholder="ex.: 5"></label>` : ""}
      <label class="field full">Observação<input class="input" name="note" value="${esc(d.note || "")}" placeholder="ex.: Extras, Versão estendida, Steelbook"></label>
    </div>
    <div class="foot">
      <button class="btn btn-ghost btn-danger left" data-del>${icon("trash")} Remover do acervo</button>
      <button class="btn btn-ghost" data-unlink>${icon("unlink")} Desvincular</button>
      <button class="btn btn-primary" data-save>Salvar</button></div>`, { narrow: true });
  const s = m.sheet;
  $("[data-save]", s).onclick = async () => {
    const v = Object.fromEntries($$("input", s).map((i) => [i.name, i.value]));
    v.season_number ??= d.season_number;
    try { await must("disc_update", d.id, v); m.close(); await refresh(); } catch (e) { fail(e); }
  };
  $("[data-unlink]", s).onclick = async () => {
    if (!(await confirmBox("Desvincular disco?", "O disco volta para “Discos para identificar”. Nada é apagado do HD.", "Desvincular"))) return;
    await must("disc_unlink", d.id).catch(fail); m.close(); await refresh();
  };
  $("[data-del]", s).onclick = async () => {
    if (!(await confirmBox("Remover disco do acervo?", "O registro do disco sai do acervo. Arquivos extraídos no HD não são apagados.", "Remover", true))) return;
    await must("disc_delete", d.id).catch(fail); m.close(); await refresh();
  };
}

function editTitle(t) {
  const m = modal(`<h2>Editar informações</h2>
    <p class="lead">Busque de novo no TMDB ou ajuste à mão. Se o novo título já existir no acervo, as duas obras são juntadas.</p>
    <div class="actions" style="margin-bottom:18px"><button class="btn btn-accent btn-sm" data-tmdb>${icon("search")} Buscar no TMDB</button></div>
    <div class="form-grid">
      <label class="field full">Título<input class="input" name="title" value="${esc(t.title)}"></label>
      <label class="field">Título original<input class="input" name="original_title" value="${esc(t.original_title || "")}"></label>
      <label class="field">Ano<input class="input" name="year" value="${esc(t.year || "")}"></label>
      <label class="field full">Sinopse<textarea class="input" name="synopsis">${esc(t.synopsis || "")}</textarea></label>
      <label class="field full">URL da capa (pôster)<input class="input" name="poster_url" value="${esc(t.poster_url || "")}"></label>
      <label class="field full">URL da imagem de fundo<input class="input" name="backdrop_url" value="${esc(t.backdrop_url || "")}"></label>
    </div>
    <p class="hint" data-tm>${t.tmdb_id ? `Ligado ao TMDB #${t.tmdb_id}` : "Sem ligação com o TMDB"}</p>
    <div class="foot"><button class="btn btn-ghost" data-cancel>Cancelar</button><button class="btn btn-primary" data-save>Salvar</button></div>`);
  const s = m.sheet;
  let tmdbId = null;
  $("[data-cancel]", s).onclick = m.close;
  $("[data-tmdb]", s).onclick = async () => {
    const r = await pickFromTmdb(t.kind, t.title);
    if (!r) return;
    tmdbId = r.tmdb_id;
    for (const k of ["title", "original_title", "year", "synopsis", "poster_url", "backdrop_url"]) {
      const i = $(`[name=${k}]`, s);
      if (i && r[k]) i.value = r[k];
    }
    $("[data-tm]", s).textContent = `Será ligado ao TMDB #${tmdbId} (${r.title})`;
  };
  $("[data-save]", s).onclick = async () => {
    const v = Object.fromEntries($$("input, textarea", s).map((i) => [i.name, i.value.trim()]));
    if (tmdbId) v.tmdb_id = tmdbId;
    try { await must("title_update", t.id, v); m.close(); toast("Informações salvas."); await refresh(); } catch (e) { fail(e); }
  };
}

function linkDisc(t) {
  const list = store.unidentified;
  if (!list.length) return toast("Não há discos sem identificação. Insira o disco e escaneie os drives.");
  let chosen = list.find((d) => d.in_drive) || list[0];
  const m = modal(`<h2>Adicionar disco a “${esc(t.title)}”</h2>
    <p class="lead">Escolha um disco ainda não identificado para agrupar nesta obra.</p>
    <div class="existing" data-list>${list.map((d) => `<button data-id="${d.id}">${icon("disc")} ${esc(d.label)}${d.in_drive ? " · no drive" : ""}</button>`).join("")}</div>
    <div class="form-grid" style="margin-top:16px">
      ${t.kind === "series" ? `<label class="field">Temporada<input class="input" type="number" min="0" name="season_number"></label>` : ""}
      <label class="field">Número do disco<input class="input" type="number" min="1" name="disc_number"></label>
      <label class="field full">Observação<input class="input" name="note" placeholder="ex.: Extras"></label>
    </div>
    <div class="foot"><button class="btn btn-ghost" data-cancel>Cancelar</button><button class="btn btn-primary" data-save>Agrupar</button></div>`, { narrow: true });
  const s = m.sheet;
  const paint = () => {
    $$("[data-id]", s).forEach((b) => b.classList.toggle("on", +b.dataset.id === chosen.id));
    const g = chosen.guess || {};
    const sn = $("[name=season_number]", s), dn = $("[name=disc_number]", s);
    if (sn) sn.value = g.season ?? "";
    dn.value = g.disc ?? (t.discs.length + 1);
  };
  $$("[data-id]", s).forEach((b) => (b.onclick = () => { chosen = list.find((d) => d.id === +b.dataset.id); paint(); }));
  paint();
  $("[data-cancel]", s).onclick = m.close;
  $("[data-save]", s).onclick = async () => {
    const v = Object.fromEntries($$("input", s).map((i) => [i.name, i.value]));
    try { await must("disc_identify", chosen.id, { ...v, title_id: t.id }); m.close(); toast("Disco agrupado."); await refresh(); } catch (e) { fail(e); }
  };
}

function fixFile(f, t) {
  let kind = t.kind, picked = null;
  const m = modal(`<h2>Corrigir arquivo</h2>
    <p class="lead" style="word-break:break-all">${esc(f.path)}</p>
    <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:14px">
      <div class="seg" data-kind><button data-k="movie">Filme</button><button data-k="series">Série</button></div>
      <button class="btn btn-accent btn-sm" data-tmdb>${icon("search")} Buscar no TMDB</button></div>
    <label class="field">Ou ligar a uma obra do acervo<select class="input" data-ex></select></label>
    <div class="picked hidden" data-picked></div>
    <div class="form-grid" style="margin-top:14px" data-se>
      <label class="field">Temporada<input class="input" type="number" min="0" data-season value="${f.season_number ?? ""}"></label>
      <label class="field">Episódio<input class="input" type="number" min="1" data-ep value="${f.episode ?? ""}"></label></div>
    <div class="foot"><button class="btn btn-ghost" data-cancel>Cancelar</button><button class="btn btn-primary" data-save>Salvar</button></div>`, { narrow: true });
  const s = m.sheet;
  let first = true;
  const paint = () => {
    $$("[data-k]", s).forEach((b) => b.classList.toggle("on", b.dataset.k === kind));
    $("[data-se]", s).classList.toggle("hidden", kind !== "series");
    const ex = $("[data-ex]", s);
    const keep = first ? String(t.id) : ex.value;
    first = false;
    ex.innerHTML = `<option value="">—</option>` + store.titles.filter((x) => x.kind === kind)
      .sort((a, b) => a.title.localeCompare(b.title, "pt-BR")).map((x) => `<option value="${x.id}">${esc(x.title)}</option>`).join("");
    ex.value = picked ? "" : keep;
    if (ex.selectedIndex < 0) ex.value = "";
    const box = $("[data-picked]", s);
    box.classList.toggle("hidden", !picked);
    if (picked) box.innerHTML = `${picked.poster_url ? `<img src="${esc(picked.poster_url)}" alt="">` : ""}<div><b>${esc(picked.title)}</b><div class="hint">${esc(picked.year || "")} · TMDB</div></div>`;
  };
  $$("[data-k]", s).forEach((b) => (b.onclick = () => { kind = b.dataset.k; picked = null; paint(); }));
  $("[data-ex]", s).onchange = () => { picked = null; paint(); };
  $("[data-tmdb]", s).onclick = async () => {
    const r = await pickFromTmdb(kind, f.guessed_title || t.title);
    if (r) { picked = r; paint(); }
  };
  $("[data-cancel]", s).onclick = m.close;
  $("[data-save]", s).onclick = async () => {
    const ex = $("[data-ex]", s).value;
    const payload = { kind, season_number: $("[data-season]", s).value, episode: $("[data-ep]", s).value };
    if (picked) Object.assign(payload, picked);
    else if (ex) payload.title_id = +ex;
    else return toast("Escolha uma obra ou busque no TMDB.", "error");
    if (kind === "movie") { payload.season_number = null; payload.episode = null; }
    try { await must("file_reassign", f.id, payload); m.close(); toast("Arquivo corrigido."); await refresh(); } catch (e) { fail(e); }
  };
  paint();
}
