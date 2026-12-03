// Criador de mídia: monta DVD (com menus) ou Blu-ray a partir de vídeos, com prévia ao vivo.
import { must, native } from "../api.js";
import { refresh, store } from "../store.js";
import { $, $$, debounce, esc, fail, fmtDur, icon, modal, toast } from "../ui.js";
import { openSettings } from "./settings.js";

const fmtGB = (n) => (+n || 0) >= 1e9 ? `${(n / 1e9).toFixed(1).replace(".", ",")} GB` : `${Math.max(1, Math.round((+n || 0) / 1e6))} MB`;
const CAP = { dvd5: "DVD-5 · 4,7 GB", dvd9: "DVD-9 · 8,5 GB", bd25: "BD-25 · 25 GB", bd50: "BD-50 · 50 GB" };
const LANG = { por: "Português", pt: "Português", eng: "Inglês", en: "Inglês", spa: "Espanhol", es: "Espanhol", fre: "Francês", fra: "Francês",
  ger: "Alemão", deu: "Alemão", ita: "Italiano", jpn: "Japonês", kor: "Coreano", chi: "Chinês", zho: "Chinês", rus: "Russo" };
const langName = (c) => LANG[(c || "").toLowerCase()] || (c ? c.toUpperCase() : "Sem idioma");

let S = null;        // estado da tela
let info = null;     // ferramentas, templates, pasta padrão
let poller = null;

function blank() {
  return {
    format: "dvd", disc_size: "dvd5", standard: "ntsc", aspect: "16:9", template: "aurora",
    name: "", title: "", subtitle: "", title_id: null, backdrop_url: null, poster_url: null, background: null,
    menu: { enabled: true, scenes: true, motion: false, motion_seconds: 20, music: null },
    make_iso: true, out_dir: "", videos: [],
  };
}

// o rascunho fica no config.json do PhysicFlix (a janela nativa não guarda localStorage)
function load() {
  const d = info.draft && typeof info.draft === "object" ? info.draft : {};
  return { ...blank(), ...d, menu: { ...blank().menu, ...(d.menu || {}) } };
}
const persist = debounce(() => must("author_draft_save", S.proj).catch(() => {}), 800);
const save = () => persist();

// probe dos vídeos fica em memória (não vai para o rascunho)
const meta = new Map();

export async function creatorPage(page) {
  page.innerHTML = `<div class="page-top"><div class="page-head"><h1>Criar disco</h1>
    <span class="sub" style="color:var(--ink-3)">DVD com menus ou Blu-ray, a partir dos seus vídeos</span></div></div>
    <div class="creator"><p class="hint" style="padding:40px">Carregando…</p></div>`;
  info = await must("author_info").catch(fail);
  if (!info) return;
  S = { proj: load(), page: 0, hi: 0, est: null, preview: null, gallery: null };
  if (!S.proj.out_dir) S.proj.out_dir = info.out_dir;
  const paths = S.proj.videos.map((v) => v.path).filter((p) => !meta.has(p));
  if (paths.length) await probe(paths, false);
  S.proj.videos = S.proj.videos.filter((v) => meta.has(v.path));
  draw(page);
  if (info.job.running || ["done", "error"].includes(info.job.phase)) showJob(info.job);
  if (info.job.running) watch();
}

async function probe(paths, add = true) {
  const r = await must("author_probe", paths).catch(fail);
  if (!r) return;
  for (const e of r.errors) toast(e, "error", 6000);
  for (const v of r.videos) {
    meta.set(v.path, v);
    if (add && !S.proj.videos.some((x) => x.path === v.path)) {
      S.proj.videos.push({ path: v.path, name: v.name, audio_sel: v.audio.length ? v.audio.map((a) => a.n).slice(0, 4) : [],
        burn_sub: null, chapters: v.chapters > 1 ? "source" : "interval", interval: 5 });
    }
  }
  if (add && S.proj.videos.length && !S.proj.title) S.proj.title = S.proj.videos[0].name;
  if (add && !S.proj.name) S.proj.name = S.proj.title;
}

// ------------------------------------------------------------------ layout --
function draw(page) {
  const P = S.proj, T = info.tools, dvd = P.format === "dvd";
  const box = $(".creator", page);
  box.innerHTML = `
    <div class="cr-main">
      <section class="cr-card glass">
        <h3><span class="n">1</span>Mídia</h3>
        <div class="cr-row">
          <div class="seg" data-format><button data-v="dvd">DVD</button><button data-v="bluray">Blu-ray</button></div>
          <div class="seg" data-size>${(dvd ? ["dvd5", "dvd9"] : ["bd25", "bd50"]).map((k) => `<button data-v="${k}">${CAP[k]}</button>`).join("")}</div>
        </div>
        ${dvd ? `<div class="cr-row">
          <div class="seg" data-standard><button data-v="ntsc">NTSC</button><button data-v="pal">PAL</button></div>
          <div class="seg" data-aspect><button data-v="16:9">16:9</button><button data-v="4:3">4:3</button></div>
          <span class="hint">NTSC é o padrão do Brasil e das Américas; PAL, da Europa.</span>
        </div>` : `<p class="hint">Blu-ray sem menu interativo: o disco toca direto, um vídeo atrás do outro, com capítulos no início de cada vídeo.</p>`}
        <div class="cr-meter"><div class="bar"><i></i></div><span data-est>—</span></div>
        ${!(dvd ? T.dvd_ready : T.bd_ready) ? `<p class="cr-warn">${icon("info")} Faltam ferramentas: ${missing(T, dvd).join(", ")}. <button class="btn btn-glass btn-sm" data-open-setup>Instalar automaticamente</button></p>` : ""}
      </section>

      <section class="cr-card glass">
        <h3><span class="n">2</span>Vídeos <span class="sub">${P.videos.length ? `${P.videos.length} · ${fmtDur(totalDur())}` : ""}</span></h3>
        <div class="cr-videos">${P.videos.map(videoRow).join("") || `<p class="hint">Nenhum vídeo ainda. A ordem aqui é a ordem no disco.</p>`}</div>
        <div class="cr-row">
          ${native.ready ? `<button class="btn btn-accent btn-sm" data-add-files>${icon("plus")} Adicionar arquivos…</button>` : ""}
          <button class="btn btn-glass btn-sm" data-add-lib>${icon("file")} Do acervo</button>
          ${native.ready ? "" : `<input class="input" data-add-path placeholder="Caminho do vídeo (Enter para adicionar)" style="flex:1;min-width:240px">`}
        </div>
      </section>

      ${dvd ? `<section class="cr-card glass">
        <h3><span class="n">3</span>Menu
          <label class="switch"><input type="checkbox" data-menu="enabled" ${P.menu.enabled ? "checked" : ""}><i></i></label></h3>
        <div class="cr-stack ${P.menu.enabled ? "" : "cr-off"}">
          <div class="cr-gallery">${info.templates.map((t) => `<button class="cr-tpl ${P.template === t.key ? "on" : ""}" data-tpl="${t.key}">
            <div class="img">${S.gallery?.[t.key] ? `<img src="${S.gallery[t.key]}" alt="">` : ""}</div><span>${esc(t.name)}</span></button>`).join("")}</div>
          <div class="cr-grid2">
            <label class="field">Título no menu<input class="input" data-p="title" value="${esc(P.title)}"></label>
            <label class="field">Linha de apoio<input class="input" data-p="subtitle" value="${esc(P.subtitle)}" placeholder="Ex.: 2001 · Edição estendida"></label>
            <label class="field">Obra do acervo (arte e vínculo)
              <select class="input" data-title-id><option value="">Nenhuma</option>${store.titles.slice().sort((a, b) => a.title.localeCompare(b.title)).map((t) =>
                `<option value="${t.id}" ${P.title_id === t.id ? "selected" : ""}>${esc(t.title)}${t.year ? ` (${t.year})` : ""}</option>`).join("")}</select></label>
            <label class="field">Imagem de fundo
              <div class="search-row"><input class="input" data-p="background" value="${esc(P.background || "")}" placeholder="Usa a arte da obra ou um gradiente">
              ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick="background">Escolher…</button>` : ""}</div></label>
          </div>
          <div class="cr-row">
            <label class="check"><input type="checkbox" data-menu="scenes" ${P.menu.scenes ? "checked" : ""}> Menu de cenas com miniaturas</label>
            <label class="check"><input type="checkbox" data-menu="motion" ${P.menu.motion ? "checked" : ""}> Menu animado (trecho do vídeo ao fundo)</label>
            ${P.menu.motion || P.menu.music ? `<label class="check">Duração <input class="input mini" type="number" min="8" max="60" data-menu="motion_seconds" value="${P.menu.motion_seconds}"> s</label>` : ""}
          </div>
          <label class="field">Música do menu (opcional)
            <div class="search-row"><input class="input" data-menu-text="music" value="${esc(P.menu.music || "")}" placeholder="MP3, FLAC, WAV…">
            ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick="music">Escolher…</button>` : ""}</div></label>
        </div>
      </section>` : ""}

      <section class="cr-card glass">
        <h3><span class="n">${dvd ? 4 : 3}</span>Gravar</h3>
        <div class="cr-grid2">
          <label class="field">Nome do disco<input class="input" data-p="name" value="${esc(P.name)}"></label>
          <label class="field">Salvar em
            <div class="search-row"><input class="input" data-p="out_dir" value="${esc(P.out_dir)}">
            ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick-dir>Escolher…</button>` : ""}</div></label>
        </div>
        <div class="cr-row">
          <label class="check"><input type="checkbox" data-iso ${P.make_iso ? "checked" : ""}> Gerar imagem ISO para gravar no disco</label>
        </div>
        <p class="hint">${dvd ? "Cria a pasta VIDEO_TS (e a ISO). Para gravar, clique com o botão direito na ISO › Gravar imagem de disco (Windows)." :
          "Cria a pasta BDMV (e a ISO UDF 2.50). Para gravar, use Gravar imagem de disco do Windows ou ImgBurn."}</p>
        <div class="foot" style="justify-content:flex-start">
          <button class="btn btn-primary" data-start ${P.videos.length ? "" : "disabled"}>${icon("disc")} Criar ${dvd ? "DVD" : "Blu-ray"}</button>
          <button class="btn btn-ghost" data-reset>Começar do zero</button>
        </div>
        <div data-job></div>
      </section>
    </div>

    <aside class="cr-side">
      <div class="cr-tv glass">
        <div class="screen-wrap ${P.aspect === "4:3" && dvd ? "four" : ""}">${dvd && P.menu.enabled ? `<img data-prev alt="Prévia do menu">` :
          `<div class="cr-nomenu">${icon("disc")}<b>${dvd ? "Sem menu" : "Blu-ray"}</b><span>${dvd ? "O disco começa a tocar direto." : "Toca direto, com capítulos."}</span></div>`}</div>
        ${dvd && P.menu.enabled ? `<div class="cr-pages" data-pages></div>
        <p class="hint">Use ← ↑ ↓ → sobre a prévia para ver o destaque dos botões, como no controle remoto.</p>` : ""}
      </div>
      ${chaptersSummary()}
    </aside>`;
  bind(box);
  refreshAll();
}

function missing(T, dvd) {
  const m = [];
  if (!T.ffmpeg) m.push("ffmpeg");
  if (!T.ffprobe) m.push("ffprobe");
  if (dvd) { if (!T.dvdauthor) m.push("dvdauthor"); if (!T.spumux) m.push("spumux"); }
  else if (!T.tsmuxer) m.push("tsMuxeR");
  return m;
}

const totalDur = () => S.proj.videos.reduce((n, v) => n + (meta.get(v.path)?.duration || 0), 0);

function videoRow(v, i) {
  const m = meta.get(v.path) || { audio: [], subtitle: [], video: {} };
  const vid = m.video;
  return `<div class="cr-video" data-i="${i}">
    <div class="ord"><button class="icon-btn sm" data-up ${i ? "" : "disabled"} title="Subir">${icon("left")}</button><b>${i + 1}</b>
      <button class="icon-btn sm" data-down ${i < S.proj.videos.length - 1 ? "" : "disabled"} title="Descer">${icon("right")}</button></div>
    <div class="body">
      <div class="top"><input class="input" data-v="name" value="${esc(v.name)}">
        <span class="chip">${fmtDur(m.duration)}</span><span class="chip">${vid.width}×${vid.height} · ${(vid.codec || "").toUpperCase()}</span>
        <button class="icon-btn sm" data-remove title="Tirar do disco">${icon("x")}</button></div>
      <div class="path" title="${esc(v.path)}">${esc(v.path)}</div>
      <div class="opts">
        <div class="grp"><span>Áudio</span>${m.audio.length ? m.audio.map((a) => `<label class="tick"><input type="checkbox" data-audio="${a.n}" ${v.audio_sel.includes(a.n) ? "checked" : ""}>
          ${esc(langName(a.lang))} <small>${(a.codec || "").toUpperCase()} ${a.channels > 2 ? `${a.channels - 1}.1` : a.channels === 1 ? "mono" : "2.0"}</small></label>`).join("") : `<small>sem áudio (silêncio)</small>`}</div>
        <div class="grp"><span>Legenda na imagem</span><select class="input mini" data-burn><option value="">Nenhuma</option>
          ${m.subtitle.map((s) => `<option value="${s.n}" ${v.burn_sub === s.n ? "selected" : ""}>${esc(langName(s.lang))}${s.title ? ` · ${esc(s.title)}` : ""}</option>`).join("")}</select></div>
        <div class="grp"><span>Capítulos</span><select class="input mini" data-chap>
          ${m.chapters > 1 ? `<option value="source" ${v.chapters === "source" ? "selected" : ""}>Do arquivo (${m.chapters})</option>` : ""}
          <option value="interval" ${v.chapters === "interval" || m.chapters <= 1 ? "selected" : ""}>A cada</option></select>
          ${v.chapters === "interval" || m.chapters <= 1 ? `<input class="input mini" type="number" min="1" max="30" data-interval value="${v.interval}"> min` : ""}</div>
      </div>
    </div>
  </div>`;
}

function chaptersSummary() {
  const P = S.proj;
  if (!P.videos.length) return "";
  return `<div class="cr-summary glass"><h4>No disco</h4>${P.videos.map((v, i) => {
    const n = S.est?.chapters?.[i];
    return `<div class="li"><b>${i + 1}</b><span>${esc(v.name)}</span><small>${fmtDur(meta.get(v.path)?.duration)}${n ? ` · ${n} cap.` : ""}</small></div>`;
  }).join("")}</div>`;
}

// ------------------------------------------------------------------ eventos --
function bind(box) {
  const P = S.proj;
  const redraw = () => { save(); draw(box.closest("#page") || box.parentElement); };
  const seg = (attr, key) => {
    const s = $(`[data-${attr}]`, box);
    if (!s) return;
    $$("button", s).forEach((b) => {
      b.classList.toggle("on", b.dataset.v === P[key]);
      b.onclick = () => {
        P[key] = b.dataset.v;
        if (key === "format") P.disc_size = P.format === "dvd" ? "dvd5" : "bd25";
        redraw();
      };
    });
  };
  seg("format", "format"); seg("size", "disc_size"); seg("standard", "standard"); seg("aspect", "aspect");

  $$("[data-p]", box).forEach((inp) => (inp.oninput = () => {
    P[inp.dataset.p] = inp.value.trim() || (inp.dataset.p === "background" ? null : "");
    save();
    if (["title", "subtitle", "background"].includes(inp.dataset.p)) { refreshPreview(); refreshGallery(); }
  }));
  $$("[data-menu]", box).forEach((inp) => (inp.onchange = () => {
    const k = inp.dataset.menu;
    P.menu[k] = inp.type === "checkbox" ? inp.checked : +inp.value;
    redraw();
  }));
  $$("[data-menu-text]", box).forEach((inp) => (inp.onchange = () => { P.menu[inp.dataset.menuText] = inp.value.trim() || null; redraw(); }));
  $$("[data-tpl]", box).forEach((b) => (b.onclick = () => {
    P.template = b.dataset.tpl; save();
    $$("[data-tpl]", box).forEach((x) => x.classList.toggle("on", x === b));
    refreshPreview();
  }));
  const tsel = $("[data-title-id]", box);
  if (tsel) tsel.onchange = () => {
    const t = store.titles.find((x) => x.id === +tsel.value);
    P.title_id = t ? t.id : null;
    P.backdrop_url = t?.backdrop_url || null; P.poster_url = t?.poster_url || null;
    if (t) { P.title = t.title; P.subtitle = [t.year, t.kind === "series" ? "Série" : null].filter(Boolean).join(" · "); if (!P.name) P.name = t.title; }
    redraw();
  };
  $$("[data-pick]", box).forEach((b) => (b.onclick = async () => {
    const k = b.dataset.pick;
    const p = await native.chooseFile(k === "music" ? "audio" : "image");
    if (!p) return;
    if (k === "music") P.menu.music = p; else P.background = p;
    redraw();
  }));
  const pd = $("[data-pick-dir]", box);
  if (pd) pd.onclick = async () => { const p = await native.chooseFolder(P.out_dir); if (p) { P.out_dir = p; redraw(); } };
  const iso = $("[data-iso]", box);
  iso.onchange = () => { P.make_iso = iso.checked; save(); };

  // vídeos
  const af = $("[data-add-files]", box);
  if (af) af.onclick = async () => { const ps = await native.chooseFiles("video"); if (ps?.length) { await probe(ps); redraw(); } };
  const ap = $("[data-add-path]", box);
  if (ap) ap.onkeydown = async (e) => {
    if (e.key !== "Enter" || !ap.value.trim()) return;
    await probe([ap.value.trim().replace(/^"|"$/g, "")]); redraw();
  };
  $("[data-add-lib]", box).onclick = () => pickFromLibrary(redraw);
  $$(".cr-video", box).forEach((row) => {
    const i = +row.dataset.i, v = P.videos[i];
    $("[data-up]", row).onclick = () => { [P.videos[i - 1], P.videos[i]] = [P.videos[i], P.videos[i - 1]]; redraw(); };
    $("[data-down]", row).onclick = () => { [P.videos[i + 1], P.videos[i]] = [P.videos[i], P.videos[i + 1]]; redraw(); };
    $("[data-remove]", row).onclick = () => { P.videos.splice(i, 1); redraw(); };
    $("[data-v=name]", row).oninput = debounce((e) => { v.name = e.target.value.trim(); save(); refreshAll(); }, 300);
    $$("[data-audio]", row).forEach((c) => (c.onchange = () => {
      const n = +c.dataset.audio;
      v.audio_sel = c.checked ? [...v.audio_sel, n].sort((a, b) => a - b) : v.audio_sel.filter((x) => x !== n);
      save(); refreshEstimate();
    }));
    $("[data-burn]", row).onchange = (e) => { v.burn_sub = e.target.value === "" ? null : +e.target.value; save(); };
    $("[data-chap]", row).onchange = (e) => { v.chapters = e.target.value; redraw(); };
    const iv = $("[data-interval]", row);
    if (iv) iv.onchange = () => { v.interval = Math.max(1, +iv.value || 5); save(); refreshAll(); };
  });

  // prévia: setas mudam o destaque
  const tv = $(".cr-tv .screen-wrap", box);
  tv.tabIndex = 0;
  tv.onkeydown = (e) => {
    const d = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (!d || !S.preview) return;
    e.preventDefault();
    S.hi = (S.hi + d + S.preview.buttons) % Math.max(1, S.preview.buttons);
    refreshPreview();
  };
  tv.onclick = (e) => {
    if (!S.preview?.rects) return;
    const r = tv.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
    const hit = S.preview.rects.findIndex(([a, b, c, d]) => x >= a && x <= c && y >= b && y <= d);
    if (hit >= 0) { S.hi = hit; refreshPreview(); }
  };

  const os_ = $("[data-open-setup]", box);
  if (os_) os_.onclick = () => openSettings({ focus: "tools", onClose: async () => {
    const r = await must("author_info").catch(() => null);
    if (r) { info.tools = r.tools; redraw(); }
  } });
  $("[data-reset]", box).onclick = () => { S.proj = { ...blank(), out_dir: info.out_dir }; S.page = 0; S.hi = 0; S.gallery = null; redraw(); };
  $("[data-start]", box).onclick = start;
}

function pickFromLibrary(done) {
  const items = [];
  for (const t of store.titles) for (const f of t.allFiles || []) {
    if (f.kind === "video" && f.exists !== false) items.push({ t, f });
  }
  const m = modal(`<h2>Vídeos do acervo</h2>
    <p class="lead">Arquivos locais e extraídos que já estão no PhysicFlix.</p>
    <input class="input" data-q placeholder="Filtrar…" style="margin-bottom:12px">
    <div class="cr-libs">${items.map(({ t, f }, i) => `<label class="cr-lib"><input type="checkbox" data-k="${i}">
      <span><b>${esc(t.title)}</b>${f.season_number ? ` · T${f.season_number}${f.episode ? `E${f.episode}` : ""}` : ""}<small>${esc(f.path)}</small></span>
      <em>${fmtDur(f.duration_s)}</em></label>`).join("") || `<p class="hint">Nenhum arquivo de vídeo no acervo ainda.</p>`}</div>
    <div class="foot"><button class="btn btn-ghost" data-cancel>Cancelar</button><button class="btn btn-primary" data-ok>Adicionar</button></div>`);
  const s = m.sheet;
  $("[data-q]", s).oninput = (e) => {
    const q = e.target.value.toLowerCase();
    $$(".cr-lib", s).forEach((l) => (l.style.display = l.textContent.toLowerCase().includes(q) ? "" : "none"));
  };
  $("[data-cancel]", s).onclick = m.close;
  $("[data-ok]", s).onclick = async () => {
    const picked = $$("[data-k]:checked", s).map((c) => items[+c.dataset.k]);
    m.close();
    if (!picked.length) return;
    await probe(picked.map((p) => p.f.path));
    for (const { t, f } of picked) {
      const v = S.proj.videos.find((x) => x.path === f.path);
      if (v && f.episode) v.name = `${t.title} · T${f.season_number || 1}E${f.episode}`;
      else if (v && picked.length === 1) v.name = t.title;
    }
    if (picked.length && !S.proj.title_id) {
      const t = picked[0].t;
      Object.assign(S.proj, { title_id: t.id, backdrop_url: t.backdrop_url, poster_url: t.poster_url, title: t.title,
        subtitle: [t.year].filter(Boolean).join(" · ") });
      if (!S.proj.name || S.proj.name === picked[0].f.name) S.proj.name = t.title;
    }
    done();
  };
}

// --------------------------------------------------------------- servidor --
function refreshAll() { refreshEstimate(); refreshPreview(); refreshGallery(); }

const refreshEstimate = debounce(async () => {
  const out = $("[data-est]"), bar = $(".cr-meter i");
  if (!out) return;
  if (!S.proj.videos.length) { out.textContent = "Adicione vídeos para ver quanto cabe."; bar.style.width = "0"; return; }
  const r = await must("author_estimate", S.proj).catch((e) => ({ error: e.message }));
  if (r.error) { out.textContent = r.error; return; }
  S.est = r;
  const kb = r.video_kbps;
  const rate = S.proj.format === "dvd" ? Math.min(1, kb / 8000) : Math.min(1, kb / 30000);
  bar.style.width = `${Math.max(4, rate * 100)}%`;
  bar.parentElement.dataset.q = r.quality;
  out.innerHTML = r.fits
    ? `${fmtDur(r.total_s)} em ${CAP[S.proj.disc_size].split(" · ")[0]} · qualidade <b>${esc(r.quality)}</b> (${(kb / 1000).toFixed(1).replace(".", ",")} Mbps)`
    : `<b style="color:var(--rose)">Não cabe</b> · ${fmtDur(r.total_s)} é demais para ${CAP[S.proj.disc_size].split(" · ")[0]}`;
  const sum = $(".cr-summary");
  if (sum) sum.outerHTML = chaptersSummary();
}, 350);

let prevSeq = 0;
const refreshPreview = debounce(async () => {
  const img = $("[data-prev]");
  if (!img) return;
  const seq = ++prevSeq;
  img.parentElement.classList.add("loading");
  const r = await must("author_preview", S.proj, S.page, S.hi).catch((e) => { toast(e.message, "error"); return null; });
  if (seq !== prevSeq || !r) return;
  img.parentElement.classList.remove("loading");
  S.preview = r;
  if (S.page !== r.page) { S.page = r.page; S.hi = 0; }
  img.src = r.image;
  const pages = $("[data-pages]");
  if (pages) {
    pages.innerHTML = r.pages.map((p, i) => `<button class="chip ${i === r.page ? "violet" : ""}" data-pg="${i}">${esc(p.label)}</button>`).join("");
    $$("[data-pg]", pages).forEach((b) => (b.onclick = () => { S.page = +b.dataset.pg; S.hi = 0; refreshPreview(); }));
  }
}, 220);

const refreshGallery = debounce(async () => {
  if (!$(".cr-gallery")) return;
  const r = await must("author_gallery", S.proj).catch(() => null);
  if (!r) return;
  S.gallery = r.images;
  $$("[data-tpl]").forEach((b) => { $(".img", b).innerHTML = `<img src="${r.images[b.dataset.tpl]}" alt="">`; });
}, 600);

// ------------------------------------------------------------------ gravar --
async function start() {
  const P = S.proj;
  if (!P.name.trim()) return toast("Dê um nome ao disco.", "error");
  if (S.est && !S.est.fits) return toast("Os vídeos não cabem nesse disco. Escolha um maior ou tire algum vídeo.", "error", 6000);
  const r = await must("author_start", P).catch(fail);
  if (!r) return;
  showJob(r.job);
  watch();
}

function watch() {
  clearInterval(poller);
  const tick = async () => {
    const r = await must("author_status").catch(() => null);
    if (!r) return;
    showJob(r.job);
    paintChip(r.job);
    if (!r.job.running) {
      clearInterval(poller); poller = null;
      if (r.job.phase === "done") { toast(`Disco criado: ${r.job.label}.`); refresh(); }
      else if (r.job.phase === "error") toast(`A criação falhou: ${r.job.error}`, "error", 7000);
    }
  };
  poller = setInterval(tick, 1200);
  tick();
}

function paintChip(j) {
  const chip = document.getElementById("author-chip");
  if (!chip) return;
  chip.classList.toggle("hidden", !j.running);
  if (j.running) {
    chip.querySelector("b").textContent = `${Math.floor(j.percent)}%`;
    chip.querySelector("i").style.width = `${j.percent}%`;
    chip.title = `Criando ${j.label}: ${j.message}`;
  }
}

export async function initAuthorChip() {
  const r = await must("author_status").catch(() => null);
  if (r?.job.running) watch();
}

function showJob(j) {
  const box = $("[data-job]");
  if (!box) return;
  const btn = $("[data-start]");
  if (btn) btn.disabled = j.running || !S.proj.videos.length;
  if (j.phase === "idle") { box.innerHTML = ""; return; }
  const eta = j.eta != null ? ` · faltam ~${fmtDur(j.eta)}` : "";
  box.innerHTML = `<div class="cr-job ${j.phase}">
    <div class="rip-head"><b>${j.running ? esc(j.message || "Trabalhando…") : j.phase === "done" ? "Disco pronto!" : j.phase === "cancelled" ? "Cancelado" : "Falhou"}</b>
      <span>${Math.floor(j.percent)}%${j.running ? eta : ""}</span></div>
    <div class="bar"><i style="width:${j.percent}%"></i></div>
    ${j.error ? `<p class="err">${esc(j.error)}</p>` : ""}
    ${j.outputs?.length ? `<div class="cr-outs">${j.outputs.map((o) => `<div><span class="chip teal">${o.kind === "iso" ? "ISO" : o.kind === "bd-folder" ? "BDMV" : "VIDEO_TS"}</span>
      <code>${esc(o.path)}</code><small>${fmtGB(o.size)}</small></div>`).join("")}</div>` : ""}
    <details><summary>Registro</summary><pre>${esc((j.log || []).slice(-40).join("\n"))}</pre></details>
    ${j.running ? `<button class="btn btn-glass btn-sm" data-cancel-job>Cancelar</button>` : ""}
  </div>`;
  const c = $("[data-cancel-job]", box);
  if (c) c.onclick = async () => { await must("author_cancel").catch(fail); };
}
