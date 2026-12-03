// Configurações: TMDB, VLC, pastas de filmes locais, importação do acervo antigo.
import { must, native } from "../api.js";
import { refresh, store } from "../store.js";
import { $, $$, esc, fail, icon, modal, toast } from "../ui.js";

export async function openSettings(opts = {}) {
  const info = await must("app_info").catch(fail);
  if (!info) return;
  const S = info.settings;
  let folders = [...(S.movie_folders || [])];
  const m = modal(`<h2>Configurações</h2>
    <p class="lead">PhysicFlix ${esc(info.version)}</p>
    <div class="form-grid">
      <label class="field full">Chave da API do TMDB (v3)
        <input class="input" name="tmdb_api_key" value="${esc(S.tmdb_api_key)}" placeholder="cole a chave aqui">
        <span class="hint">Grátis em themoviedb.org › Configurações › API. ${info.tmdb_ready ? "✓ configurada" : ""}</span></label>
      <label class="field full">VLC (opcional, se não for achado sozinho)
        <div class="search-row"><input class="input" name="vlc_path" value="${esc(S.vlc_path)}" placeholder="${esc(info.vlc || "C:\\Program Files\\VideoLAN\\VLC\\vlc.exe")}">
        ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick-vlc>Escolher…</button>` : ""}</div>
        <span class="hint">${info.vlc ? `Usando: ${esc(info.vlc)}` : "VLC não encontrado. Instale em videolan.org."}</span></label>
    </div>

    <div class="section-title">Pastas de filmes e séries<span class="line"></span></div>
    <p class="hint">Vídeos, ISOs e cópias de disco (VIDEO_TS/BDMV) nessas pastas entram no acervo. Nomes como “Filme (2010).mkv” ou “Série S01E02.mkv” são reconhecidos sozinhos.</p>
    <div class="file-list" data-folders></div>
    <div class="search-row" style="margin-top:10px"><input class="input" data-new-folder placeholder="D:\\Filmes">
      ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick-folder>Escolher…</button>` : ""}
      <button class="btn btn-glass btn-sm" data-add-folder>${icon("plus")} Adicionar</button></div>
    <div style="display:flex;gap:10px;align-items:center;margin-top:12px"><button class="btn btn-glass btn-sm" data-scan-local>${icon("refresh")} Escanear pastas agora</button><span class="hint" data-scan-status></span></div>

    <div class="section-title">Ferramentas (extração e criação de discos)<span class="line"></span></div>
    <div class="setup-box" data-setup></div>
    <div class="file-list" data-tools><div class="loading"><span class="spinner"></span></div></div>
    <div class="form-grid" style="margin-top:10px">
      <label class="field full">Pasta com ffmpeg, dvdauthor, spumux, tsMuxeR…
        <div class="search-row"><input class="input" data-tools-dir placeholder="ex.: C:\\ffmpeg\\bin">
        ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick-tools>Escolher…</button>` : ""}</div>
        <span class="hint">Também procuro na pasta tools/ do app e no PATH.</span></label>
      <label class="field full">MakeMKV (makemkvcon64.exe), opcional
        <div class="search-row"><input class="input" data-mkv placeholder="C:\\Program Files (x86)\\MakeMKV\\makemkvcon64.exe">
        ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick-mkv>Escolher…</button>` : ""}</div></label>
    </div>

    <div class="section-title">Acervo antigo<span class="line"></span></div>
    <p class="hint">${info.legacy_import?.ok ? `Na primeira abertura foram importados ${info.legacy_import.discs} discos e ${info.legacy_import.series} séries da versão antiga.` : "Importe o acervo.db da versão anterior (o arquivo original não é alterado)."}</p>
    <div class="search-row" style="margin-top:10px"><input class="input" data-legacy placeholder="caminho do acervo.db (vazio = procurar ao lado)">
      ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick-db>Escolher…</button>` : ""}
      <button class="btn btn-glass btn-sm" data-import>${icon("upload")} Importar</button></div>
    <div class="foot"><button class="btn btn-ghost" data-cancel>Fechar</button><button class="btn btn-primary" data-save>Salvar</button></div>`, { onClose: opts.onClose });
  const s = m.sheet;
  if (opts.focus === "tools") setTimeout(() => $("[data-setup]", s)?.scrollIntoView({ behavior: "smooth", block: "start" }), 350);

  const paintFolders = () => {
    $("[data-folders]", s).innerHTML =
      `<div class="file">${icon("file")}<span class="grow">${esc(S.default_movies_dir)}</span><span class="hint">padrão</span></div>` +
      folders.map((f, i) => `<div class="file">${icon("file")}<span class="grow">${esc(f)}</span>
        <button class="icon-btn" data-rm="${i}" title="Remover">${icon("x")}</button></div>`).join("");
    $$("[data-rm]", s).forEach((b) => (b.onclick = () => { folders.splice(+b.dataset.rm, 1); paintFolders(); }));
  };
  paintFolders();
  const addFolder = (p) => {
    p = (p || "").trim().replace(/^"|"$/g, "");
    if (p && !folders.includes(p)) folders.push(p);
    $("[data-new-folder]", s).value = "";
    paintFolders();
  };
  $("[data-add-folder]", s).onclick = () => addFolder($("[data-new-folder]", s).value);
  const pf = $("[data-pick-folder]", s);
  if (pf) pf.onclick = async () => addFolder(await native.chooseFolder());

  let poll = null;
  const scanStatus = async () => {
    const r = await must("local_status").catch(() => null);
    if (!r) return;
    const st = r.status;
    $("[data-scan-status]", s).textContent = st.running ? `${st.message} (${st.found} encontrados)`
      : st.message ? `Última varredura: ${st.found} vídeos, ${st.added} novos, ${st.removed} removidos.` : "";
    if (!st.running && poll) { clearInterval(poll); poll = null; refresh(); }
  };
  $("[data-scan-local]", s).onclick = async () => {
    await must("local_scan").catch(fail);
    clearInterval(poll);
    poll = setInterval(scanStatus, 900);
    scanStatus();
  };
  scanStatus();

  const paintTools = (r) => {
    const T = r.tools;
    const row = (label, path, extra = "") => `<div class="file">${path ? icon("check") : icon("x")}<span class="grow"><b>${label}</b> <span class="hint">${esc(path || "não encontrado")}</span></span>${extra}</div>`;
    const caps = T.ffmpeg_caps || {};
    $("[data-tools]", s).innerHTML =
      row("ffmpeg", T.ffmpeg, T.ffmpeg ? `<span class="hint">${caps.dvdvideo ? "dvdvideo ✓" : "sem dvdvideo"} · ${caps.bluray ? "libbluray ✓" : "sem libbluray"}</span>` : "") +
      row("ffprobe", T.ffprobe) + row("MakeMKV", T.makemkvcon) + row("dvdauthor", T.dvdauthor) +
      row("spumux", T.spumux) + row("tsMuxeR", T.tsmuxer) + row("mkisofs / xorriso", T.mkisofs);
    $("[data-tools-dir]", s).value = T.tools_dir || "";
  };
  must("rip_info").then(paintTools).catch(() => {});

  // instalação automática (Windows): ffmpeg, DVDStyler (dvdauthor/spumux/mkisofs) e tsMuxeR
  let setupPoll = null;
  const paintSetup = (r) => {
    const box = $("[data-setup]", s);
    if (!r.supported) { box.innerHTML = `<p class="hint">A instalação automática é para Windows 64 bits. Aqui, use o gerenciador de pacotes do sistema.</p>`; return; }
    const j = r.job, missing = r.packages.filter((p) => !p.installed);
    box.innerHTML = `
      <div class="setup-head"><div><b>Instalação automática</b>
        <span class="hint">Baixa das fontes oficiais, confere o SHA-256 e guarda tudo na pasta tools do app. Não pede administrador.</span></div>
        ${j.running ? `<button class="btn btn-glass btn-sm" data-setup-cancel>Cancelar</button>`
          : `<button class="btn ${missing.length ? "btn-primary" : "btn-glass"} btn-sm" data-setup-go>${icon("upload")} ${missing.length ? "Instalar o que falta" : "Reinstalar"}</button>`}</div>
      <div class="setup-list">${r.packages.map((p) => {
        const res = j.results?.[p.key];
        const state = j.running && j.current === p.key ? `<span class="spinner"></span>` : p.installed ? icon("check") : res && res !== "ok" ? icon("x") : icon("disc");
        return `<div class="setup-item ${p.installed ? "ok" : ""}">${state}<span class="grow"><b>${esc(p.name)}</b><span class="hint">${esc(p.for)} · ${esc(p.license)}</span>
          ${res && res !== "ok" ? `<span class="err">${esc(res)}</span>` : ""}</span></div>`;
      }).join("")}</div>
      ${j.running ? `<div class="bar setup-bar"><i style="width:${j.percent}%"></i></div>` : ""}`;
    const go = $("[data-setup-go]", box);
    if (go) go.onclick = async () => {
      const keys = missing.length ? missing.map((p) => p.key) : r.packages.map((p) => p.key);
      try { await must("setup_start", keys, !missing.length); watchSetup(); } catch (e) { fail(e); }
    };
    const c = $("[data-setup-cancel]", box);
    if (c) c.onclick = () => must("setup_cancel").catch(fail);
  };
  const watchSetup = () => {
    clearInterval(setupPoll);
    const tick = async () => {
      const r = await must("setup_status").catch(() => null);
      if (!r || !document.body.contains(s)) { clearInterval(setupPoll); return; }
      paintSetup(r);
      if (!r.job.running) {
        clearInterval(setupPoll);
        if (r.job.phase === "done") { toast("Ferramentas instaladas."); must("rip_info").then(paintTools).catch(() => {}); }
        else if (r.job.phase === "error") toast("Algumas ferramentas não foram instaladas. Veja os detalhes.", "error", 6000);
      }
    };
    setupPoll = setInterval(tick, 1000);
    tick();
  };
  must("setup_status").then((r) => { paintSetup(r); if (r.job.running) watchSetup(); }).catch(() => {});
  const ptd = $("[data-pick-tools]", s);
  if (ptd) ptd.onclick = async () => { const p = await native.chooseFolder(); if (p) $("[data-tools-dir]", s).value = p; };
  const pmk = $("[data-pick-mkv]", s);
  if (pmk) pmk.onclick = async () => { const p = await native.chooseFile("exe"); if (p) $("[data-mkv]", s).value = p; };

  $("[data-cancel]", s).onclick = () => { clearInterval(poll); m.close(); };
  const pv = $("[data-pick-vlc]", s);
  if (pv) pv.onclick = async () => { const p = await native.chooseFile("exe"); if (p) $("[name=vlc_path]", s).value = p; };
  const pd = $("[data-pick-db]", s);
  if (pd) pd.onclick = async () => { const p = await native.chooseFile("db"); if (p) $("[data-legacy]", s).value = p; };
  $("[data-import]", s).onclick = async () => {
    try {
      const r = await must("legacy_import", $("[data-legacy]", s).value);
      toast(`Importados: ${r.discs} discos, ${r.titles} filmes, ${r.series} séries.`);
      if (store.profile) await must("profile_claim_legacy", store.profile.id);
      await refresh();
    } catch (e) { fail(e); }
  };
  $("[data-save]", s).onclick = async () => {
    try {
      const pending = $("[data-new-folder]", s).value.trim();
      if (pending) addFolder(pending);
      await must("settings_save", {
        tmdb_api_key: $("[name=tmdb_api_key]", s).value,
        vlc_path: $("[name=vlc_path]", s).value,
        movie_folders: folders,
      });
      const mkv = $("[data-mkv]", s).value.trim();
      await must("tools_save", { tools_dir: $("[data-tools-dir]", s).value, paths: mkv ? { makemkvcon64: mkv } : {} });
      toast("Configurações salvas.");
      clearInterval(poll);
      m.close();
      setTimeout(refresh, 1500);
    } catch (e) { fail(e); }
  };
}
