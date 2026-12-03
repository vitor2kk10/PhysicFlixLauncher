// Primeiros passos: aparece na primeira abertura (e pelo botão em Configurações).
// Programas (VLC + ferramentas de disco), TMDB, pastas de filmes, rede, inicialização e atualizações.
import { must, native } from "../api.js";
import { focusEl, focusables } from "../input.js";
import { $, esc, fail, icon, toast } from "../ui.js";
import { bindPrefs, mountNetwork, mountSetup, optRow } from "./system.js";

const STEPS = [
  ["hello", "Boas-vindas", "sparkle"],
  ["apps", "Programas", "download"],
  ["tmdb", "Capas e sinopses", "star"],
  ["folders", "Pastas de filmes", "folder"],
  ["network", "Rede", "net"],
  ["startup", "Inicialização", "screen"],
  ["done", "Pronto", "play"],
];
const TMDB_URL = "https://www.themoviedb.org/settings/api";

export async function welcomeScreen(app, { onDone } = {}) {
  let info = await must("app_info");
  let step = 0;
  let folders = [...(info.settings.movie_folders || [])];

  app.innerHTML = `<div class="wz">
    <aside class="wz-rail">
      <div class="logo"><span class="disc"></span><span>physic<b>flix</b></span></div>
      <ol data-steps></ol>
      <span class="hint">Dá para refazer tudo depois em Configurações › Primeiros passos.</span>
    </aside>
    <main class="wz-main"><section class="wz-body" data-body></section>
      <footer class="wz-foot">
        <button class="btn btn-ghost" data-back>${icon("left")} Voltar</button>
        <span class="grow"></span>
        <button class="btn btn-ghost" data-skip>Pular</button>
        <button class="btn btn-primary" data-next>Continuar ${icon("right")}</button>
      </footer></main></div>`;
  const body = $("[data-body]", app);

  const paintRail = () => {
    $("[data-steps]", app).innerHTML = STEPS.map(([, label, ic], i) =>
      `<li class="${i === step ? "on" : i < step ? "done" : ""}">${icon(i < step ? "check" : ic)}<span>${label}</span></li>`).join("");
    $("[data-back]", app).style.visibility = step ? "visible" : "hidden";
    const key = STEPS[step][0];
    $("[data-skip]", app).style.display = ["apps", "tmdb", "network"].includes(key) ? "" : "none";
    $("[data-next]", app).innerHTML = key === "hello" ? `Começar ${icon("right")}` : key === "done" ? `Abrir o PhysicFlix ${icon("play")}` : `Continuar ${icon("right")}`;
  };

  const views = {
    hello: () => `<div class="wz-hero"><span class="disc big"></span>
        <h1>Bem-vindo ao PhysicFlix</h1>
        <p class="lead">Seu acervo de DVDs, Blu-rays e filmes do computador com cara de streaming. Vamos deixar tudo pronto em poucos passos: os programas que ele usa, as capas do TMDB, as pastas de filmes, a rede e o jeito de abrir.</p>
        ${info.legacy_import?.ok ? `<p class="wz-note">${icon("check")} Achei o acervo da versão antiga e importei ${info.legacy_import.discs} discos e ${info.legacy_import.series} séries (o arquivo original não foi alterado).</p>` : ""}
        <p class="hint">Com controle: use o direcional e o botão A. Tudo aqui pode ser pulado.</p></div>`,
    apps: () => `<h2>Programas</h2>
        <p class="lead">O <b>VLC</b> toca os discos e os arquivos. As <b>ferramentas de disco</b> servem para extrair DVDs/Blu-rays e criar discos com menu. Clique em instalar e pode seguir para o próximo passo enquanto baixa.</p>
        <div class="setup-box" data-setup></div>
        <div class="wz-row"><span class="hint">${info.vlc ? `VLC em uso: ${esc(info.vlc)}` : "Já tem o VLC em outro lugar?"}</span>
          ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick-vlc>Escolher vlc.exe…</button>` : ""}</div>
        <p class="hint">O MakeMKV (opcional, para alguns Blu-rays) é instalado à parte, pelo site makemkv.com.</p>`,
    tmdb: () => `<h2>Capas, sinopses e notas (TMDB)</h2>
        <p class="lead">O PhysicFlix busca as informações no The Movie Database. A chave é grátis:</p>
        <ol class="wz-howto"><li>Crie uma conta em themoviedb.org e entre nela.</li>
          <li>Vá em <b>Configurações › API</b> e peça uma chave de <b>uso pessoal</b>.</li>
          <li>Copie a <b>Chave da API</b> (a mais curta) e cole aqui.</li></ol>
        <div class="wz-row"><button class="btn btn-glass btn-sm" data-open-tmdb>${icon("link")} Abrir o site do TMDB</button></div>
        <div class="search-row"><input class="input" data-tmdb value="${esc(info.settings.tmdb_api_key)}" placeholder="cole a chave da API aqui" spellcheck="false">
          <button class="btn btn-primary btn-sm" data-tmdb-test>Testar e salvar</button></div>
        <p class="hint" data-tmdb-msg>${info.tmdb_ready ? `${icon("check")} Chave configurada.` : ""}</p>`,
    folders: () => `<h2>Pastas de filmes e séries</h2>
        <p class="lead">Vídeos, ISOs e cópias de disco (VIDEO_TS/BDMV) nessas pastas entram no acervo. Pode ser em outro HD ou em outro PC da rede (ex.: <b>\\\\SALA\\Filmes</b>).</p>
        <div class="file-list" data-folders></div>
        <div class="search-row" style="margin-top:12px"><input class="input" data-new-folder placeholder="D:\\Filmes  ou  \\\\OUTRO-PC\\Filmes">
          ${native.ready ? `<button class="btn btn-glass btn-sm" data-pick-folder>Escolher…</button>` : ""}
          <button class="btn btn-glass btn-sm" data-add-folder>${icon("plus")} Adicionar</button></div>`,
    network: () => `<h2>Filmes na rede</h2>
        <p class="lead">Libere a pasta Filmes (e as outras pastas deste PC) para os outros computadores da casa assistirem ou mandarem filmes para cá.</p>
        <div class="net-box" data-net></div>`,
    startup: () => `<h2>Inicialização e atualizações</h2>
        <p class="lead">Escolha como o PhysicFlix abre e como ele se mantém atualizado.</p>
        <div class="opts">
          ${optRow("start_bigpicture", "Abrir direto no modo Big Picture", "Tela cheia, feito para controle. Bom para PC ligado na TV.", info.prefs.start_bigpicture)}
          ${optRow("start_fullscreen", "Abrir em tela cheia", "Mesmo fora do Big Picture. F11 liga/desliga a qualquer hora.", info.prefs.start_fullscreen)}
          ${optRow("update_auto", "Procurar e baixar atualizações sozinho", "Confere ao abrir e a cada 6 horas. Instala só quando você mandar.", info.prefs.update_auto)}
          ${optRow("update_beta", "Receber versões de teste", "Saem antes das estáveis, mas podem ter problemas.", info.prefs.update_beta)}
        </div>`,
    done: () => {
      const row = (ok, text) => `<li class="${ok ? "ok" : ""}">${icon(ok ? "check" : "x")}<span>${text}</span></li>`;
      return `<div class="wz-hero"><span class="disc big"></span><h1>Tudo pronto!</h1>
        <ul class="wz-summary">
          ${row(!!info.vlc, info.vlc ? "VLC encontrado" : "VLC ainda não instalado (Configurações › Ferramentas)")}
          ${row(info.tmdb_ready, info.tmdb_ready ? "TMDB configurado" : "Sem chave do TMDB: os filmes ficam sem capa por enquanto")}
          ${row(true, `${folders.length + 1} pasta${folders.length ? "s" : ""} de filmes`)}
          ${row(true, info.prefs.start_bigpicture ? "Abre no modo Big Picture" : "Abre no modo normal (Start no controle entra no Big Picture)")}
        </ul></div>`;
    },
  };

  const paintFolders = () => {
    const box = $("[data-folders]", body);
    if (!box) return;
    box.innerHTML = `<div class="file">${icon("folder")}<span class="grow">${esc(info.settings.default_movies_dir)}</span>
        <button class="btn btn-glass btn-sm" data-open-default>Abrir</button><span class="hint">padrão</span></div>` +
      folders.map((f, i) => `<div class="file">${icon(f.startsWith("\\\\") ? "net" : "folder")}<span class="grow">${esc(f)}</span>
        <button class="icon-btn" data-rm="${i}" title="Remover">${icon("x")}</button></div>`).join("");
    box.querySelectorAll("[data-rm]").forEach((b) => (b.onclick = () => { folders.splice(+b.dataset.rm, 1); paintFolders(); }));
    $("[data-open-default]", box).onclick = () => must("open_folder", info.settings.default_movies_dir);
  };
  const addFolder = (p) => {
    p = (p || "").trim().replace(/^"|"$/g, "");
    if (p && !folders.includes(p)) folders.push(p);
    const inp = $("[data-new-folder]", body);
    if (inp) inp.value = "";
    paintFolders();
  };

  const bind = {
    apps: () => {
      mountSetup($("[data-setup]", body), { compact: true, onChange: async () => { info = await must("app_info"); } });
      const pv = $("[data-pick-vlc]", body);
      if (pv) pv.onclick = async () => {
        const p = await native.chooseFile("exe");
        if (!p) return;
        try { info = await must("settings_save", { vlc_path: p }); toast("VLC configurado."); render(); } catch (e) { fail(e); }
      };
    },
    tmdb: () => {
      $("[data-open-tmdb]", body).onclick = () => must("open_url", TMDB_URL);
      $("[data-tmdb-test]", body).onclick = saveTmdb;
    },
    folders: () => {
      paintFolders();
      $("[data-add-folder]", body).onclick = () => addFolder($("[data-new-folder]", body).value);
      const pf = $("[data-pick-folder]", body);
      if (pf) pf.onclick = async () => addFolder(await native.chooseFolder());
    },
    network: () => mountNetwork($("[data-net]", body)),
    startup: () => {
      bindPrefs(body);
      body.querySelectorAll("[data-pref]").forEach((c) => c.addEventListener("change", () => { info.prefs[c.dataset.pref] = c.checked; }));
    },
  };

  async function saveTmdb() {
    const key = $("[data-tmdb]", body).value.trim();
    const msg = $("[data-tmdb-msg]", body);
    if (!key) return true;
    msg.innerHTML = `<span class="spinner"></span> Testando…`;
    const t = await must("tmdb_test", key).catch((e) => ({ ok: false, error: e.message }));
    if (!t.ok && !/Sem conexão/.test(t.error || "")) { msg.innerHTML = `<span class="err">${esc(t.error)}</span>`; return false; }
    try {
      info = await must("settings_save", { tmdb_api_key: key });
      msg.innerHTML = t.ok ? `${icon("check")} Chave funcionando e salva.` : esc(t.error);
      return true;
    } catch (e) { fail(e); return false; }
  }

  async function leave(key) {
    // salva o que foi digitado antes de seguir
    if (key === "tmdb") {
      const v = $("[data-tmdb]", body).value.trim();
      if (v && v !== info.settings.tmdb_api_key) return saveTmdb();
    }
    if (key === "folders") {
      const pending = $("[data-new-folder]", body).value.trim();
      if (pending) addFolder(pending);
      try { info = await must("settings_save", { movie_folders: folders }); } catch (e) { fail(e); return false; }
    }
    return true;
  }

  function render() {
    const key = STEPS[step][0];
    paintRail();
    body.innerHTML = views[key]();
    body.classList.remove("in");
    void body.offsetWidth;
    body.classList.add("in");
    bind[key]?.();
    const first = focusables(app).find((el) => body.contains(el) && el.tagName !== "INPUT") || $("[data-next]", app);
    if (first) focusEl($("[data-next]", app));
  }

  $("[data-back]", app).onclick = () => { if (step) { step--; render(); } };
  $("[data-skip]", app).onclick = () => { step++; render(); };
  $("[data-next]", app).onclick = async () => {
    const key = STEPS[step][0];
    if (!(await leave(key))) return;
    if (key === "done") {
      await must("wizard_done").catch(() => {});
      return onDone?.(info);
    }
    step++;
    if (STEPS[step][0] === "done") info = await must("app_info");
    render();
  };
  render();
}
