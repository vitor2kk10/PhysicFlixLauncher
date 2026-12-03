// Extração de discos (dumper): títulos em MKV, imagem ISO ou cópia da pasta.
import { must, native } from "../api.js";
import { refresh } from "../store.js";
import { $, $$, esc, fail, fmtDur, icon, modal, toast } from "../ui.js";

const fmtBytes = (n) => {
  n = +n || 0;
  for (const u of ["B", "KB", "MB", "GB", "TB"]) { if (n < 1024 || u === "TB") return u === "B" ? `${n} B` : `${n.toFixed(1).replace(".", ",")} ${u}`; n /= 1024; }
};
const langs = (list) => [...new Set((list || []).map((x) => (x.lang || "?").toUpperCase()))].join(" · ") || "—";

let poller = null;
let progressView = null; // função que repinta o modal aberto

export function watchJob() {
  clearInterval(poller);
  const tick = async () => {
    const r = await must("rip_status").catch(() => null);
    if (!r) return;
    const j = r.job;
    paintChip(j);
    progressView?.(j);
    if (!j.running) {
      clearInterval(poller); poller = null;
      if (j.phase === "done") { toast(`Extração concluída: ${j.label}.`); refresh(); }
      else if (j.phase === "error") toast(`Extração falhou: ${j.error}`, "error", 7000);
    }
  };
  poller = setInterval(tick, 1200);
  tick();
}

function paintChip(j) {
  const chip = document.getElementById("job-chip");
  if (!chip) return;
  chip.classList.toggle("hidden", !j.running);
  if (j.running) {
    chip.querySelector("b").textContent = `${Math.floor(j.percent)}%`;
    chip.querySelector("i").style.width = `${j.percent}%`;
    chip.title = `${j.label}: ${j.message}`;
  }
}

export async function initJobChip() {
  const r = await must("rip_status").catch(() => null);
  if (r?.job.running) watchJob();
}

export async function openRip(disc) {
  const info = await must("rip_info").catch(fail);
  if (!info) return;
  if (info.job.running) return showProgress(info.job);
  const T = info.tools;
  const st = { mode: "mkv", engine: "native", scan: null, sel: new Set(), asEp: false };
  const m = modal(`
    <h2>Extrair disco</h2>
    <p class="lead"><span class="chip violet">${disc.disc_type === "bluray" ? "Blu-ray" : "DVD"}</span>
      <span class="chip" style="font-family:ui-monospace,Consolas,monospace">${esc(disc.label)}</span></p>
    <div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:14px">
      <div class="seg" data-mode><button data-v="mkv">Títulos em MKV</button><button data-v="iso">Imagem ISO</button><button data-v="folder">Cópia da pasta</button></div>
      <div class="seg" data-engine><button data-v="native">Motor PhysicFlix</button><button data-v="makemkv" ${T.makemkvcon ? "" : "disabled title='MakeMKV não encontrado'"}>MakeMKV</button></div>
    </div>
    <p class="hint" data-mode-hint></p>
    <div data-mkv>
      <div class="actions" style="margin:6px 0 10px"><button class="btn btn-accent btn-sm" data-read>${icon("disc")} Ler títulos do disco</button></div>
      <div data-notes></div>
      <div data-titles></div>
    </div>
    <label class="field" style="margin-top:16px">Salvar em
      <div class="search-row"><input class="input" data-dest value="${esc(info.dump_dir)}">
      ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick>Escolher…</button>` : ""}</div>
      <span class="hint">Cria uma subpasta com o rótulo do disco.</span></label>
    ${T.ffmpeg ? "" : `<p class="hint" style="color:var(--amber)">ffmpeg não encontrado: a extração em MKV pelo motor PhysicFlix precisa dele. Indique a pasta em Configurações › Ferramentas.</p>`}
    <p class="err hidden"></p>
    <div class="foot"><button class="btn btn-ghost" data-cancel>Fechar</button><button class="btn btn-primary" data-start>Extrair</button></div>`);
  const s = m.sheet;
  const err = (t) => { const e = $(".err", s); e.textContent = t || ""; e.classList.toggle("hidden", !t); };

  const hints = {
    mkv: "Cada título escolhido vira um .mkv com capítulos, todos os áudios e legendas, sem recompressão.",
    iso: "Cópia fiel setor a setor do disco, com SHA-256 e relatório de setores ilegíveis. Ideal para preservação. Discos protegidos podem recusar a leitura direta.",
    folder: "Copia VIDEO_TS ou BDMV como está no disco. Funciona em discos sem proteção.",
  };
  const paint = () => {
    $$("[data-mode] button", s).forEach((b) => b.classList.toggle("on", b.dataset.v === st.mode));
    $$("[data-engine] button", s).forEach((b) => b.classList.toggle("on", b.dataset.v === st.engine));
    $("[data-engine]", s).classList.toggle("hidden", st.mode !== "mkv");
    $("[data-mkv]", s).classList.toggle("hidden", st.mode !== "mkv");
    $("[data-mode-hint]", s).textContent = hints[st.mode];
    paintTitles();
  };
  const paintTitles = () => {
    const box = $("[data-titles]", s);
    if (!st.scan) { box.innerHTML = ""; return; }
    const sc = st.scan;
    const total = sc.titles.filter((t) => st.sel.has(t.id)).reduce((n, t) => n + (t.size_bytes || 0), 0);
    box.innerHTML = `
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin:8px 0 10px">
        <button class="btn btn-glass btn-sm" data-q="main">Filme principal</button>
        <button class="btn btn-glass btn-sm" data-q="eps" ${sc.suggest.episodes.length ? "" : "disabled"}>Episódios (${sc.suggest.episodes.length})</button>
        <button class="btn btn-glass btn-sm" data-q="all">Todos</button><button class="btn btn-ghost btn-sm" data-q="none">Nenhum</button>
        <label class="btn btn-ghost btn-sm"><input type="checkbox" data-asep ${st.asEp ? "checked" : ""}> Numerar como episódios</label>
      </div>
      <div class="rip-list">${sc.titles.map((t) => `
        <label class="rip-row ${st.sel.has(t.id) ? "on" : ""}">
          <input type="checkbox" data-t="${t.id}" ${st.sel.has(t.id) ? "checked" : ""}>
          <span class="nm"><b>${esc(t.name)}</b><small>${t.chapters || 0} capítulos${t.angles > 1 ? ` · ${t.angles} ângulos` : ""}</small></span>
          <span class="dur">${fmtDur(t.duration_s)}</span>
          <span class="sz">${t.size_bytes ? fmtBytes(t.size_bytes) : ""}</span>
          <span class="lg" title="Áudio">${icon("info")} ${esc(langs(t.audio))}</span>
          <span class="lg" title="Legendas">${esc(langs(t.subs))}</span>
        </label>`).join("")}</div>
      <p class="hint" style="margin-top:8px">${st.sel.size} título(s) · ~${fmtBytes(total)}</p>`;
    $$("[data-t]", box).forEach((c) => (c.onchange = () => { c.checked ? st.sel.add(+c.dataset.t) : st.sel.delete(+c.dataset.t); paintTitles(); }));
    $$("[data-q]", box).forEach((b) => (b.onclick = () => {
      const q = b.dataset.q;
      st.sel = new Set(q === "main" ? [sc.suggest.main] : q === "eps" ? sc.suggest.episodes : q === "all" ? sc.titles.map((t) => t.id) : []);
      if (q === "eps") st.asEp = true;
      paintTitles();
    }));
    $("[data-asep]", box).onchange = (e) => { st.asEp = e.target.checked; };
  };
  const read = async () => {
    err("");
    $("[data-titles]", s).innerHTML = `<div class="loading"><span class="spinner"></span> Lendo a estrutura do disco… ${st.engine === "makemkv" ? "(o MakeMKV pode levar alguns minutos)" : ""}</div>`;
    $("[data-notes]", s).innerHTML = "";
    try {
      const r = await must("rip_scan", disc.id, st.engine);
      st.scan = r;
      st.sel = new Set(r.suggest.series_like ? r.suggest.episodes : [r.suggest.main].filter((x) => x != null));
      st.asEp = r.suggest.series_like;
      $("[data-notes]", s).innerHTML = (r.notes || []).map((n) => `<p class="hint" style="color:var(--amber)">${esc(n)}</p>`).join("")
        + (r.engine === "native" ? `<p class="hint">${r.kind === "bluray" ? "Blu-ray" : "DVD"} · ${r.protected ? "protegido" : "sem proteção"} · leitura ${esc({ vob: "direta dos VOBs", dvdvideo: "ffmpeg dvdvideo", concat: "direta dos clipes", libbluray: "ffmpeg libbluray" }[r.method] || "indisponível")}</p>` : "");
    } catch (e) { st.scan = null; err(e.message); }
    paintTitles();
  };
  $$("[data-mode] button", s).forEach((b) => (b.onclick = () => { st.mode = b.dataset.v; paint(); }));
  $$("[data-engine] button", s).forEach((b) => (b.onclick = () => { if (b.disabled) return; st.engine = b.dataset.v; st.scan = null; paint(); }));
  $("[data-read]", s).onclick = read;
  const pk = $("[data-pick]", s);
  if (pk) pk.onclick = async () => { const p = await native.chooseFolder($("[data-dest]", s).value); if (p) $("[data-dest]", s).value = p; };
  $("[data-cancel]", s).onclick = m.close;
  $("[data-start]", s).onclick = async () => {
    err("");
    if (st.mode === "mkv" && !st.scan) return err("Leia os títulos do disco primeiro.");
    try {
      const r = await must("rip_start", disc.id, { mode: st.mode, engine: st.engine, titles: [...st.sel], as_episodes: st.asEp, dest_root: $("[data-dest]", s).value });
      m.close();
      showProgress(r.job);
      watchJob();
    } catch (e) { err(e.message); }
  };
  paint();
  if (disc.in_drive) read();
}

export function showProgress(job) {
  const m = modal(`<h2>Extraindo <span data-lbl></span></h2>
    <p class="lead" data-msg></p>
    <div class="rip-progress"><div class="bar"><i></i></div><b data-pct>0%</b></div>
    <p class="hint" data-time></p>
    <div class="rip-log" data-log></div>
    <div data-result></div>
    <div class="foot"><button class="btn btn-ghost btn-danger left" data-stop>${icon("x")} Cancelar extração</button>
      <button class="btn btn-primary" data-close>Continuar usando o app</button></div>`,
  { narrow: true, onClose: () => { progressView = null; } });
  const s = m.sheet;
  $("[data-close]", s).onclick = m.close;
  $("[data-stop]", s).onclick = async () => { await must("rip_cancel").catch(fail); };
  progressView = (j) => {
    $("[data-lbl]", s).textContent = j.label;
    $("h2", s).firstChild.textContent = j.running ? "Extraindo " : j.phase === "done" ? "Extração concluída: " : j.phase === "cancelled" ? "Extração cancelada: " : "Extração com erro: ";
    $("[data-msg]", s).textContent = j.error || j.message;
    $("[data-pct]", s).textContent = `${Math.floor(j.percent)}%`;
    $(".rip-progress i", s).style.width = `${j.percent}%`;
    $("[data-time]", s).textContent = `${fmtDur(j.elapsed)} decorridos${j.eta != null ? ` · faltam ~${fmtDur(j.eta)}` : ""}${j.items > 1 ? ` · item ${j.item} de ${j.items}` : ""}`;
    $("[data-log]", s).innerHTML = j.log.slice(-6).map((l) => `<div>${esc(l)}</div>`).join("");
    $("[data-stop]", s).classList.toggle("hidden", !j.running);
    if (!j.running) {
      $("[data-close]", s).textContent = "Fechar";
      const rep = j.report;
      $("[data-result]", s).innerHTML = j.phase === "done"
        ? `<div class="picked"><div><b>${j.files.length} arquivo(s) em</b><div class="hint" style="word-break:break-all">${esc(j.outdir)}</div>
            ${rep ? `<div class="hint" style="margin-top:6px">SHA-256: <code>${esc(rep.sha256)}</code><br>${rep.bad_sectors ? `${rep.bad_sectors} setores ilegíveis (veja relatorio_dump.json)` : "Nenhum setor com erro."}</div>` : ""}</div></div>`
        : j.phase === "error" ? `<p class="err">${esc(j.error)}</p>` : "";
    }
  };
  progressView(job);
}
