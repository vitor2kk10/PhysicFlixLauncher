// Pop-up "disco identificado": abre sempre que um disco é reconhecido (disco novo no drive, disco já
// conhecido no drive ou identificação feita à mão). Mostra banner, capa, sinopse e detalhes, com
// Adicionar / Remover. Funciona com mouse, teclado e controle (também por cima do Big Picture).
import { must } from "../api.js";
import { focusEl } from "../input.js";
import { byId, refresh, store } from "../store.js";
import { $, $$, confirmBox, esc, fail, icon, overlay, toast } from "../ui.js";
import { playDisc } from "./detail.js";
import { identifyDisc } from "./identify.js";

let openNow = null; // um pop-up por vez (o drive é consultado a cada 7 s)

const kindName = (k) => (k === "series" ? "Série" : "Filme");
const discName = (d) => (d.disc_type === "bluray" ? "Blu-ray" : "DVD");

function hero(t, disc, eyebrow) {
  const bg = t.backdrop_url || t.poster_url;
  const meta = [
    t.year, t.genres,
    t.kind === "series" ? (t.seasons?.length ? `${t.seasons.filter((s) => s.season_number > 0).length} temporadas` : "") : (t.runtime ? `${t.runtime} min` : ""),
  ].filter(Boolean).map((x) => `<span>${esc(x)}</span>`).join("");
  return `<div class="found-banner" ${bg ? `style="background-image:url('${esc(bg).replace(/'/g, "%27")}')"` : ""}></div>
    <div class="found-body">
      <div class="found-poster">${t.poster_url ? `<img src="${esc(t.poster_url)}" alt="">` : `<span>${esc(t.title)}</span>`}</div>
      <div class="found-info">
        <span class="eyebrow">${esc(eyebrow)}</span>
        <h2>${esc(t.title)}</h2>
        ${t.original_title && t.original_title !== t.title ? `<div class="hint">${esc(t.original_title)}</div>` : ""}
        <div class="meta">${t.tmdb_rating ? `<span class="score">${icon("star")} ${Number(t.tmdb_rating).toFixed(1)}</span>` : ""}<span class="chip">${kindName(t.kind)}</span>${meta}</div>
        <div class="found-disc"><span class="chip violet">${discName(disc)}</span><span class="chip mono">${esc(disc.label)}</span>${disc.in_drive ? `<span class="chip teal">${icon("disc")} no drive</span>` : ""}</div>
        ${t.synopsis ? `<p class="found-syn">${esc(t.synopsis)}</p>` : `<p class="hint">Sem sinopse no TMDB.</p>`}
      </div>
    </div>`;
}

function show(html, onClose) {
  openNow?.close();
  const m = overlay(`<div class="found">${html}</div>`, { sheetClass: "sheet found-sheet", onClose: () => { if (openNow === m) openNow = null; onClose?.(); } });
  openNow = m;
  return m;
}

const focusFirst = (s) => setTimeout(() => focusEl($("[data-primary]", s) || $("button", s)), 60);

// ------------------------------------------------------------- disco novo --
// Busca no TMDB pelo rótulo e mostra o melhor resultado para confirmar.
export async function discFound(disc) {
  if (!store.tmdbReady) return identifyDisc(disc);
  const g = disc.guess || {};
  const query = g.name || disc.guessed_title || disc.label;
  const m = show(`<div class="found-loading"><span class="spinner"></span><div><b>Disco novo: ${esc(disc.label)}</b>
    <span class="hint">Procurando “${esc(query)}” no TMDB…</span></div></div>`);
  const s = m.sheet;
  let kind = g.is_series ? "series" : "movie";
  let best = null;
  try {
    for (const k of [kind, kind === "series" ? "movie" : "series"]) {
      const r = await must("tmdb_search", query, k);
      if (r.results?.length) { best = r.results[0]; kind = k; break; }
    }
    if (best) best = { ...best, ...(await must("tmdb_details", best.tmdb_id, kind)), kind };
  } catch { best = null; }
  if (!document.body.contains(s)) return;
  if (!best) { m.close(); toast(`Não achei “${query}” no TMDB. Escolha à mão.`, "error"); return identifyDisc(disc); }

  const have = store.titles.find((t) => t.tmdb_id === best.tmdb_id && t.kind === kind);
  const seasons = (best.seasons || []).filter((x) => x.season_number > 0 || g.season === 0);
  const st = { season: g.season ?? (seasons[0]?.season_number ?? 1), disc: g.disc ?? ((have?.discs.length || 0) + 1) };
  const seasonLabel = () => {
    const x = seasons.find((y) => y.season_number === st.season);
    return `${x?.name || `Temporada ${st.season}`}${x?.episode_count ? ` · ${x.episode_count} ep.` : ""}`;
  };

  s.querySelector(".found").innerHTML = `${hero(best, disc, have ? "Já está no seu acervo · este disco entra junto" : "Disco identificado")}
    ${kind === "series" ? `<div class="found-steps">
      <div class="stepper" tabindex="0" data-spin="season" aria-label="Temporada (use ◀ ▶)"><span>Temporada</span><button class="icon-btn" tabindex="-1" data-s="-1">${icon("left")}</button><b data-season></b><button class="icon-btn" tabindex="-1" data-s="1">${icon("right")}</button></div>
      <div class="stepper" tabindex="0" data-spin="disc" aria-label="Disco (use ◀ ▶)"><span>Disco</span><button class="icon-btn" tabindex="-1" data-d="-1">${icon("left")}</button><b data-discn></b><button class="icon-btn" tabindex="-1" data-d="1">${icon("right")}</button></div>
    </div>` : ""}
    <div class="foot found-foot">
      <button class="btn btn-ghost btn-danger left" data-remove>${icon("trash")} Remover</button>
      <button class="btn btn-ghost" data-later>Depois</button>
      <button class="btn btn-glass" data-other>${icon("search")} Não é esse</button>
      <button class="btn btn-primary" data-primary>${icon("plus")} Adicionar ao acervo</button>
    </div>`;
  const paint = () => {
    const se = $("[data-season]", s), dn = $("[data-discn]", s);
    if (se) se.textContent = seasonLabel();
    if (dn) dn.textContent = `Disco ${st.disc}`;
  };
  const stepSeason = (d) => {
    const nums = seasons.length ? seasons.map((x) => x.season_number) : Array.from({ length: 30 }, (_, i) => i + 1);
    const i = Math.max(0, nums.indexOf(st.season));
    st.season = nums[Math.min(nums.length - 1, Math.max(0, i + d))];
    paint();
  };
  const stepDisc = (d) => { st.disc = Math.max(1, st.disc + d); paint(); };
  // mouse: setas · controle/teclado: o próprio quadro recebe o foco e muda com ◀ ▶
  $$("[data-s]", s).forEach((b) => (b.onclick = () => stepSeason(+b.dataset.s)));
  $$("[data-d]", s).forEach((b) => (b.onclick = () => stepDisc(+b.dataset.d)));
  $$("[data-spin]", s).forEach((box) => {
    const step = box.dataset.spin === "season" ? stepSeason : stepDisc;
    box.addEventListener("pf:spin", (e) => step(e.detail));
    box.addEventListener("keydown", (e) => {
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); e.stopPropagation(); step(e.key === "ArrowLeft" ? -1 : 1); }
    });
  });
  paint();
  $("[data-later]", s).onclick = () => m.close();
  $("[data-other]", s).onclick = () => { m.close(); identifyDisc(disc); };
  $("[data-remove]", s).onclick = async () => {
    if (!(await confirmBox("Remover este disco?", `“${disc.label}” sai da lista de discos. Se você colocar o disco de novo, ele aparece outra vez.`, "Remover", true))) return;
    try { await must("disc_delete", disc.id); m.close(); toast("Disco removido."); await refresh(); } catch (e) { fail(e); }
  };
  $("[data-primary]", s).onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const payload = { ...best, kind, disc_number: kind === "series" || have ? st.disc : null };
      if (kind === "series") payload.season_number = st.season;
      await must("disc_identify", disc.id, payload);
      m.close();
      toast(`${best.title} adicionado ao acervo.`);
      await refresh();
    } catch (err) { fail(err); btn.disabled = false; }
  };
  focusFirst(s);
}

// --------------------------------------------- disco conhecido / recém-adicionado --
// added=true: acabou de ser identificado à mão (mostra o que entrou, com opção de desfazer).
export function titleFound(titleId, discId, { added = false } = {}) {
  const t = byId(titleId);
  if (!t) return;
  const d = t.discs.find((x) => x.id === discId) || { label: "", disc_type: "dvd" };
  const where = t.kind === "series" && d.season_number != null ? ` · Temporada ${d.season_number}${d.disc_number ? `, disco ${d.disc_number}` : ""}` : "";
  const m = show(`${hero(t, d, (added ? "Adicionado ao acervo" : "No drive agora") + where)}
    <div class="foot found-foot">
      <button class="btn btn-ghost btn-danger left" data-remove>${icon("trash")} ${added ? "Desfazer" : "Remover do acervo"}</button>
      <button class="btn btn-ghost" data-close>Fechar</button>
      ${d.in_drive ? `<button class="btn btn-primary" data-primary>${icon("play")} Assistir</button>`
        : `<button class="btn btn-primary" data-primary>${icon("check")} Pronto</button>`}
    </div>`);
  const s = m.sheet;
  $("[data-close]", s).onclick = () => m.close();
  $("[data-primary]", s).onclick = () => { m.close(); if (d.in_drive) playDisc(d); };
  $("[data-remove]", s).onclick = async () => {
    const msg = added ? "O disco volta para “Discos para identificar”." : `O disco “${d.label}” sai do acervo (nada é apagado do HD).`;
    if (!(await confirmBox(added ? "Desfazer a identificação?" : "Remover do acervo?", msg, added ? "Desfazer" : "Remover", true))) return;
    try {
      await must(added ? "disc_unlink" : "disc_delete", d.id);
      m.close();
      toast(added ? "Identificação desfeita." : "Disco removido do acervo.");
      await refresh();
    } catch (e) { fail(e); }
  };
  focusFirst(s);
}

export const foundOpen = () => !!openNow;
