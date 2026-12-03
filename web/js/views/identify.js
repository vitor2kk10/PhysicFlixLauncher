// Identificação de discos (TMDB, obra já existente ou manual) e seletor do TMDB.
import { must } from "../api.js";
import { refresh, store } from "../store.js";
import { $, $$, el, esc, fail, icon, imgLoad, modal, toast } from "../ui.js";
import { titleFound } from "./found.js";

const norm = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, " ").trim();

function similar(a, b) {
  const A = new Set(norm(a).split(" ").filter((w) => w.length > 2));
  const B = new Set(norm(b).split(" ").filter((w) => w.length > 2));
  if (!A.size || !B.size) return 0;
  let hit = 0;
  A.forEach((w) => { if (B.has(w)) hit++; });
  return hit / Math.min(A.size, B.size);
}

function resultsHtml(list) {
  if (!list.length) return `<p class="hint">Nenhum resultado.</p>`;
  return list.map((r, i) => `<button class="result" data-r="${i}">
    <div class="ph">${r.poster_url ? `<img data-src="${esc(r.poster_url)}" alt="">` : ""}</div>
    <b>${esc(r.title)}</b><span>${esc(r.year || "")}${r.tmdb_rating ? ` · ★ ${r.tmdb_rating}` : ""}</span></button>`).join("");
}

export function identifyDisc(disc) {
  const g = disc.guess || {};
  const st = {
    kind: g.is_series ? "series" : "movie",
    query: g.name || disc.guessed_title || disc.label,
    results: [], picked: null, existing: null, seasons: [], manual: !store.tmdbReady,
  };
  const m = modal(`
    <h2>Identificar disco</h2>
    <p class="lead"><span class="chip violet">${disc.disc_type === "bluray" ? "Blu-ray" : "DVD"}</span>
      <span class="chip" style="font-family:ui-monospace,Consolas,monospace">${esc(disc.label)}</span>
      ${disc.in_drive ? `<span class="chip teal">${icon("disc")} no drive</span>` : ""}</p>
    <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:16px">
      <div class="seg" data-kind><button data-k="movie">Filme</button><button data-k="series">Série</button></div>
      <button class="btn btn-ghost btn-sm" data-manual></button>
    </div>
    <div data-existing-box class="hidden"><div class="hint" style="margin-bottom:6px">Já no seu acervo (agrupa este disco junto):</div><div class="existing" data-existing></div></div>
    <label class="field" style="margin-bottom:14px" data-all-box>Ou agrupar com uma obra do acervo<select class="input" data-all></select></label>
    <div data-search-box>
      <div class="search-row"><input class="input" data-q placeholder="Nome do filme ou série"><button class="btn btn-accent" data-go>${icon("search")} Buscar</button></div>
      <div class="results" data-results></div>
    </div>
    <div data-manual-box class="hidden form-grid">
      <label class="field full">Título<input class="input" data-mt></label>
      <label class="field">Ano<input class="input" data-my></label>
      <label class="field">URL da capa<input class="input" data-mp></label>
      <label class="field full">Sinopse<textarea class="input" data-ms></textarea></label>
    </div>
    <div class="picked hidden" data-picked></div>
    <div class="form-grid" style="margin-top:16px">
      <label class="field" data-season-field>Temporada<select class="input" data-season></select></label>
      <label class="field">Número do disco<input class="input" type="number" min="1" data-disc-n value="${g.disc ?? ""}" placeholder="1"></label>
      <label class="field full">Observação (opcional)<input class="input" data-note placeholder="ex.: Extras, Versão estendida"></label>
    </div>
    <p class="err hidden"></p>
    <div class="foot"><button class="btn btn-ghost" data-cancel>Depois</button><button class="btn btn-primary" data-save>Salvar no acervo</button></div>`);
  const s = m.sheet;
  const q = $("[data-q]", s);
  q.value = st.query;
  $("[data-mt]", s).value = st.query;

  const paint = () => {
    $$("[data-k]", s).forEach((b) => b.classList.toggle("on", b.dataset.k === st.kind));
    $("[data-manual]", s).innerHTML = st.manual ? `${icon("search")} Buscar no TMDB` : `${icon("edit")} Preencher à mão`;
    $("[data-manual]", s).classList.toggle("hidden", !store.tmdbReady && st.manual);
    $("[data-search-box]", s).classList.toggle("hidden", st.manual || !!st.existing);
    $("[data-manual-box]", s).classList.toggle("hidden", !st.manual || !!st.existing);
    // obras existentes parecidas
    const ex = store.titles.filter((t) => t.kind === st.kind)
      .map((t) => ({ t, score: Math.max(similar(t.title, st.query), similar(t.original_title, st.query)) }))
      .sort((a, b) => b.score - a.score);
    const shown = ex.filter((x) => x.score >= 0.5 || x.t.id === st.existing?.id).slice(0, 6);
    const all = shown.length ? shown : (st.kind === "series" ? ex.slice(0, 6) : []);
    $("[data-existing-box]", s).classList.toggle("hidden", !all.length);
    $("[data-existing]", s).innerHTML = all.map(({ t }) =>
      `<button data-ex="${t.id}" class="${st.existing?.id === t.id ? "on" : ""}">${t.poster_url ? `<img src="${esc(t.poster_url)}" alt="">` : icon("disc")} ${esc(t.title)}</button>`).join("");
    $$("[data-ex]", s).forEach((b) => (b.onclick = () => {
      const t = store.titles.find((x) => x.id === +b.dataset.ex);
      st.existing = st.existing?.id === t.id ? null : t;
      st.seasons = (t?.seasons || []).map((x) => ({ season_number: x.season_number, name: x.name, episode_count: x.episode_count }));
      if (t && st.kind === "series" && !st.seasons.length && t.tmdb_id) loadSeasons(t.tmdb_id);
      if (t && !$("[data-disc-n]", s).value) $("[data-disc-n]", s).value = t.discs.length + 1;
      paint();
    }));
    const allSel = $("[data-all]", s);
    const same = store.titles.filter((t) => t.kind === st.kind).sort((a, b) => a.title.localeCompare(b.title, "pt-BR"));
    $("[data-all-box]", s).classList.toggle("hidden", !same.length);
    allSel.innerHTML = `<option value="">— nenhuma (obra nova) —</option>` + same.map((t) => `<option value="${t.id}">${esc(t.title)}</option>`).join("");
    allSel.value = st.existing ? String(st.existing.id) : "";
    allSel.onchange = () => {
      const t = store.titles.find((x) => x.id === +allSel.value) || null;
      st.existing = t;
      st.seasons = (t?.seasons || []).map((x) => ({ season_number: x.season_number, name: x.name, episode_count: x.episode_count }));
      if (t && !$("[data-disc-n]", s).value) $("[data-disc-n]", s).value = t.discs.length + 1;
      paint();
    };
    // escolhido
    const p = st.existing || st.picked;
    const box = $("[data-picked]", s);
    box.classList.toggle("hidden", !p);
    if (p) box.innerHTML = `${p.poster_url ? `<img src="${esc(p.poster_url)}" alt="">` : ""}<div><b>${esc(p.title)}</b>
      <div class="hint">${st.existing ? "Obra já no acervo: o disco entra junto com os outros." : `${esc(p.year || "")} · TMDB #${p.tmdb_id}`}</div></div>`;
    // temporada
    $("[data-season-field]", s).classList.toggle("hidden", st.kind !== "series");
    const sel = $("[data-season]", s);
    const cur = sel.value || (g.season != null ? String(g.season) : "");
    const opts = st.seasons.length ? st.seasons : Array.from({ length: 12 }, (_, i) => ({ season_number: i + 1 }));
    sel.innerHTML = `<option value="">—</option>` + opts.map((x) =>
      `<option value="${x.season_number}">${esc(x.name || (x.season_number === 0 ? "Especiais" : `Temporada ${x.season_number}`))}${x.episode_count ? ` (${x.episode_count} ep.)` : ""}</option>`).join("");
    sel.value = cur;
  };

  const search = async () => {
    st.query = q.value.trim();
    const box = $("[data-results]", s);
    box.innerHTML = `<div class="loading"><span class="spinner"></span> Buscando no TMDB…</div>`;
    try {
      const r = await must("tmdb_search", st.query, st.kind);
      st.results = r.results;
      box.innerHTML = resultsHtml(r.results);
      imgLoad(box);
      $$("[data-r]", box).forEach((b) => (b.onclick = async () => {
        st.picked = st.results[+b.dataset.r];
        $$("[data-r]", box).forEach((x) => x.classList.toggle("on", x === b));
        if (st.kind === "series") await loadSeasons(st.picked.tmdb_id);
        paint();
      }));
    } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
    paint();
  };

  const loadSeasons = async (id) => {
    try { st.seasons = (await must("tmdb_details", id, "series")).seasons || []; } catch { st.seasons = []; }
    paint();
  };

  $$("[data-k]", s).forEach((b) => (b.onclick = () => {
    if (st.kind === b.dataset.k) return;
    st.kind = b.dataset.k; st.picked = null; st.existing = null; st.seasons = [];
    paint();
    if (!st.manual) search();
  }));
  $("[data-manual]", s).onclick = () => { st.manual = !st.manual; st.picked = null; paint(); if (!st.manual) search(); };
  $("[data-go]", s).onclick = search;
  q.onkeydown = (e) => { if (e.key === "Enter") search(); };
  $("[data-cancel]", s).onclick = m.close;
  $("[data-save]", s).onclick = async () => {
    const payload = {
      kind: st.kind,
      season_number: $("[data-season]", s).value,
      disc_number: $("[data-disc-n]", s).value,
      note: $("[data-note]", s).value.trim(),
    };
    if (st.existing) payload.title_id = st.existing.id;
    else if (st.manual) Object.assign(payload, {
      title: $("[data-mt]", s).value.trim(), year: $("[data-my]", s).value.trim(),
      poster_url: $("[data-mp]", s).value.trim(), synopsis: $("[data-ms]", s).value.trim(),
    });
    else if (st.picked) Object.assign(payload, st.picked);
    else return showErr("Escolha um resultado, uma obra do acervo, ou preencha à mão.");
    if (st.kind === "series" && payload.season_number === "") return showErr("Escolha a temporada deste disco.");
    try {
      $("[data-save]", s).disabled = true;
      const r = await must("disc_identify", disc.id, payload);
      m.close();
      await refresh();
      titleFound(r.title_id, disc.id, { added: true });
    } catch (e) { showErr(e.message); $("[data-save]", s).disabled = false; }
  };
  const showErr = (t) => { const e = $(".err", s); e.textContent = t; e.classList.remove("hidden"); };

  paint();
  if (!st.manual) search();
}

// Seletor genérico do TMDB: resolve com o resultado escolhido (ou null)
export function pickFromTmdb(kind, query) {
  return new Promise((resolve) => {
    let chosen = null, results = [];
    const m = modal(`<h2>Buscar no TMDB</h2>
      <div class="search-row"><input class="input" data-q><button class="btn btn-accent" data-go>${icon("search")} Buscar</button></div>
      <div class="results" data-results></div>
      <div class="foot"><button class="btn btn-ghost" data-cancel>Cancelar</button><button class="btn btn-primary" data-ok disabled>Usar este</button></div>`,
    { onClose: () => resolve(chosen) });
    const s = m.sheet, q = $("[data-q]", s), box = $("[data-results]", s);
    q.value = query || "";
    let pick = null;
    const go = async () => {
      box.innerHTML = `<div class="loading"><span class="spinner"></span> Buscando…</div>`;
      try {
        results = (await must("tmdb_search", q.value, kind)).results;
        box.innerHTML = resultsHtml(results);
        imgLoad(box);
        $$("[data-r]", box).forEach((b) => (b.onclick = () => {
          pick = results[+b.dataset.r];
          $$("[data-r]", box).forEach((x) => x.classList.toggle("on", x === b));
          $("[data-ok]", s).disabled = false;
        }));
      } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
    };
    $("[data-go]", s).onclick = go;
    q.onkeydown = (e) => { if (e.key === "Enter") go(); };
    $("[data-cancel]", s).onclick = m.close;
    $("[data-ok]", s).onclick = () => { chosen = pick; m.close(); };
    go();
  });
}
