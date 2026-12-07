// Blocos de sistema usados nos Primeiros passos e nas Configurações:
// programas (VLC + ferramentas de disco), rede, inicialização e atualizações.
import { must } from "../api.js";
import { $, $$, esc, fail, icon, toast } from "../ui.js";

const alive = (box) => document.body.contains(box);
const mb = (n) => `${(n / 1048576).toFixed(n > 1e8 ? 0 : 1)} MB`;

export const optRow = (key, title, desc, on) => `<label class="opt">
  <span class="grow"><b>${title}</b>${desc ? `<span class="hint">${desc}</span>` : ""}</span>
  <span class="switch"><input type="checkbox" data-pref="${key}" ${on ? "checked" : ""}><i></i></span></label>`;

// ------------------------------------------------------------------ programas --
// VLC (player) + ffmpeg, DVDStyler (dvdauthor/spumux/mkisofs) e tsMuxeR, baixados das fontes oficiais.
export function mountSetup(box, { compact = false, onChange } = {}) {
  let poll = null;
  let picked = null;
  const paint = (r) => {
    if (!alive(box)) return clearInterval(poll);
    if (!r.supported) {
      box.innerHTML = `<p class="hint">A instalação automática é para Windows 64 bits. Aqui, instale o VLC e as ferramentas pelo gerenciador de pacotes do sistema (ex.: apt install vlc ffmpeg dvdauthor genisoimage).</p>`;
      return;
    }
    const j = r.job;
    const missing = r.packages.filter((p) => !p.installed && !p.system);
    // o que vai ser instalado: começa com tudo que falta marcado; a pessoa desmarca o que não quer
    if (!picked) picked = new Set(missing.map((p) => p.key));
    for (const k of [...picked]) if (!missing.some((p) => p.key === k)) picked.delete(k);
    const labelFor = (n) => !missing.length ? "Reinstalar" : n === missing.length && n === r.packages.length ? "Instalar tudo"
      : n === 0 ? "Marque o que instalar" : `Instalar ${n === 1 ? "o marcado" : `os ${n} marcados`}`;
    const n = picked.size;
    const label = labelFor(n);
    box.innerHTML = `
      <div class="setup-head"><div><b>Instalação automática</b>
        <span class="hint">Marque só o que você quer. Baixa das fontes oficiais (videolan.org, ffmpeg.org, SourceForge, GitHub) e confere o SHA-256. O VLC usa o instalador oficial e o Windows pede permissão uma vez; o resto fica na pasta tools do PhysicFlix.</span></div>
        ${j.running ? `<button class="btn btn-glass btn-sm" data-setup-cancel>Cancelar</button>`
          : `<button class="btn ${missing.length ? "btn-primary" : "btn-glass"} btn-sm" data-setup-go ${missing.length && !n ? "disabled" : ""}>${icon("download")} ${label}</button>`}</div>
      <div class="setup-list">${r.packages.map((p) => {
        const res = j.results?.[p.key];
        const done = p.installed || p.system;
        const busy = j.running && j.current === p.key;
        const state = busy ? `<span class="spinner"></span>` : done ? icon("check") : res && res !== "ok" ? icon("x") : "";
        const box_ = !done && !j.running ? `<input type="checkbox" data-pick="${p.key}" ${picked.has(p.key) ? "checked" : ""} aria-label="Instalar ${esc(p.name)}">` : state;
        const where = p.system ? ` · já instalado no Windows` : "";
        return `<label class="setup-item ${done ? "ok" : ""} ${!done && !j.running ? "pickable" : ""}">${box_}<span class="grow"><b>${esc(p.name)}</b><span class="hint">${esc(p.for)}${where}${compact ? "" : ` · ${esc(p.license)}`}</span>
          ${res && res !== "ok" ? `<span class="err">${esc(res)}</span>` : ""}</span></label>`;
      }).join("")}</div>
      ${j.running ? `<div class="bar setup-bar"><i style="width:${j.percent}%"></i></div><span class="hint">${esc(j.log.at(-1) || "Começando…")}</span>` : ""}`;
    box.querySelectorAll("[data-pick]").forEach((c) => {
      c.onchange = () => {
        c.checked ? picked.add(c.dataset.pick) : picked.delete(c.dataset.pick);
        const b = $("[data-setup-go]", box);  // só o botão muda: o foco (mouse ou controle) fica onde está
        if (b) { b.disabled = !picked.size; b.innerHTML = `${icon("download")} ${labelFor(picked.size)}`; }
      };
    });
    const go = $("[data-setup-go]", box);
    if (go) go.onclick = async () => {
      const keys = missing.length ? [...picked] : r.packages.filter((p) => !p.system).map((p) => p.key);
      if (!keys.length) return;
      try { await must("setup_start", keys, !missing.length); watch(); } catch (e) { fail(e); }
    };
    const c = $("[data-setup-cancel]", box);
    if (c) c.onclick = () => must("setup_cancel").catch(fail);
  };
  const watch = () => {
    clearInterval(poll);
    const tick = async () => {
      const r = await must("setup_status").catch(() => null);
      if (!r || !alive(box)) { clearInterval(poll); return; }
      paint(r);
      if (!r.job.running) {
        clearInterval(poll);
        if (r.job.phase === "done") toast("Programas instalados.");
        else if (r.job.phase === "error") toast("Alguns programas não foram instalados. Veja os detalhes.", "error", 6000);
        onChange?.(r);
      }
    };
    poll = setInterval(tick, 1000);
    tick();
  };
  must("setup_status").then((r) => { paint(r); if (r.job.running) watch(); }).catch(() => {});
  return { refresh: () => must("setup_status").then(paint).catch(() => {}) };
}

// ----------------------------------------------------------------------- rede --
export function mountNetwork(box) {
  box.innerHTML = `<div class="loading"><span class="spinner"></span></div>`;
  let st = null;
  const paint = () => {
    if (!alive(box)) return;
    if (!st.supported) {
      box.innerHTML = `<p class="hint">Compartilhar pastas na rede pelo PhysicFlix só funciona no Windows.</p>`;
      return;
    }
    const shared = st.folders.filter((f) => f.shared);
    box.innerHTML = `
      <p class="hint">Cria um compartilhamento do Windows para cada pasta marcada. No outro PC, abra o Explorador de Arquivos e digite o endereço (ex.: <b>\\\\${esc(st.computer)}\\PhysicFlix-Filmes</b>). Entre com o usuário e a senha da conta deste PC${st.user ? ` (<b>${esc(st.user)}</b>)` : ""}; se for conta Microsoft, use o e-mail e a senha dela. O Windows vai pedir permissão de administrador uma vez.</p>
      <div class="net-list">${st.folders.map((f, i) => `<label class="net-row ${f.shared ? "on" : ""}">
        <input type="checkbox" data-net="${i}" ${f.shared || f.default ? "checked" : ""}>
        <span class="grow"><b>${esc(f.default ? "Pasta Filmes do PhysicFlix" : f.path)}</b>
          <span class="hint">${esc(f.default ? f.path : "pasta extra")}${f.exists ? "" : " · não encontrada"}</span>
          ${f.shared ? `<span class="unc">${icon("net")} ${esc(f.unc)}</span>` : ""}</span>
        ${f.shared ? `<span class="chip teal">na rede</span>` : ""}</label>`).join("")}</div>
      <div class="net-opts">
        <label class="field">Acesso pelos outros PCs
          <select class="input" data-net-access>
            <option value="full" ${st.access === "full" ? "selected" : ""}>Leitura e escrita (dá para mandar filmes para cá)</option>
            <option value="read" ${st.access === "read" ? "selected" : ""}>Só leitura (só assistir e copiar)</option>
          </select></label>
        ${st.public ? `<label class="check"><input type="checkbox" data-net-private checked> <span>A rede deste PC está como Pública: mudar para Privada (rede de casa)</span></label>` : ""}
      </div>
      <div class="net-actions">
        <button class="btn btn-primary btn-sm" data-net-on>${icon("net")} ${shared.length ? "Atualizar compartilhamento" : "Compartilhar na rede"}</button>
        ${shared.length ? `<button class="btn btn-glass btn-sm" data-net-off>Parar de compartilhar</button>` : ""}
        <span class="hint">Este PC: ${esc(st.computer)}${st.ips.length ? ` · ${esc(st.ips.join(", "))}` : ""}</span>
      </div>
      <p class="hint">Para usar filmes que estão em <b>outro</b> PC, adicione o endereço dele (ex.: \\\\OUTRO-PC\\Filmes) em “Pastas de filmes e séries”.</p>`;
    const picked = () => $$("[data-net]", box).filter((c) => c.checked).map((c) => st.folders[+c.dataset.net].path);
    $("[data-net-on]", box).onclick = async (e) => {
      const btn = e.currentTarget;
      const paths = picked();
      if (!paths.length) return toast("Marque ao menos uma pasta.", "error");
      btn.disabled = true;
      toast("Confirme o pedido de administrador do Windows…");
      try {
        const r = await must("net_enable", paths, $("[data-net-access]", box).value, !!$("[data-net-private]", box)?.checked);
        st = r; paint();
        toast(`Pronto! No outro PC: ${r.uncs[0]}`, "ok", 8000);
      } catch (err) { fail(err); btn.disabled = false; }
    };
    const off = $("[data-net-off]", box);
    if (off) off.onclick = async () => {
      try { st = await must("net_disable", null); paint(); toast("Compartilhamento desligado."); } catch (err) { fail(err); }
    };
  };
  must("net_status").then((r) => { st = r; paint(); }).catch((e) => { box.innerHTML = `<p class="hint">${esc(e.message)}</p>`; });
}

// --------------------------------------------------------- inicialização --
export function mountStartup(box, prefs) {
  box.innerHTML =
    optRow("start_bigpicture", "Abrir direto no modo Big Picture", "Bom para PC ligado na TV com controle.", prefs.start_bigpicture) +
    optRow("start_fullscreen", "Abrir em tela cheia", "Mesmo fora do Big Picture. F11 liga/desliga a qualquer hora.", prefs.start_fullscreen) +
    optRow("bp_exit_fullscreen", "Sair da tela cheia ao fechar o Big Picture", "Desligado, a janela continua em tela cheia.", prefs.bp_exit_fullscreen) +
    optRow("lite_mode", "Modo leve", "Desliga animações contínuas e o efeito de vidro. Use se o PC travar ou ficar lento.", prefs.lite_mode);
  bindPrefs(box);
}

export function bindPrefs(box) {
  $$("[data-pref]", box).forEach((c) => (c.onchange = async () => {
    try {
      await must("prefs_save", { [c.dataset.pref]: c.checked });
      if (c.dataset.pref === "lite_mode") document.documentElement.classList.toggle("lite", c.checked);
    } catch (e) { fail(e); c.checked = !c.checked; }
  }));
}

// ---------------------------------------------------------- atualizações --
export function mountUpdates(box) {
  let poll = null;
  const paint = (u) => {
    if (!alive(box)) return clearInterval(poll);
    const L = u.latest;
    const msg = u.state === "downloading" && u.total ? `${u.msg} ${mb(u.done)} de ${mb(u.total)}` : u.msg;
    box.innerHTML = `
      <div class="upd-head"><div><b>Versão instalada: ${esc(u.current)}</b>
        <span class="hint">${u.portable ? "Versão portátil: avisa quando sai versão nova, mas a instalação é manual." : u.can_install ? "As atualizações vêm dos Releases do GitHub e são conferidas (SHA-256) antes de instalar." : "Rodando pelo código: só avisa quando sai versão nova."}</span></div>
        <button class="btn btn-glass btn-sm" data-upd-check ${u.busy ? "disabled" : ""}>${u.state === "checking" ? `<span class="spinner"></span>` : icon("refresh")} Procurar agora</button></div>
      ${msg ? `<p class="upd-msg ${u.state}">${esc(msg)}</p>` : ""}
      ${u.state === "downloading" && u.total ? `<div class="bar setup-bar"><i style="width:${(u.done / u.total * 100).toFixed(1)}%"></i></div>` : ""}
      ${L ? `<div class="upd-new"><b>${esc(L.label)}</b>${L.test ? ` <span class="chip amber">teste</span>` : ""}
          ${L.notes ? `<pre class="upd-notes">${esc(L.notes.slice(0, 900))}</pre>` : ""}
          <div class="net-actions">
            ${u.ready ? `<button class="btn btn-primary btn-sm" data-upd-install ${u.can_install ? "" : "disabled"}>${icon("download")} Instalar e reiniciar</button>`
              : u.can_install ? `<button class="btn btn-primary btn-sm" data-upd-dl ${u.busy ? "disabled" : ""}>${icon("download")} Baixar</button>` : ""}
            ${L.page ? `<button class="btn btn-glass btn-sm" data-upd-page>Ver no GitHub</button>` : ""}</div></div>` : ""}
      ${optRow("update_auto", "Procurar e baixar atualizações sozinho", "Confere ao abrir e a cada 6 horas. Só instala quando você mandar.", u.auto)}
      ${optRow("update_beta", "Receber versões de teste", "As versões “teste” do GitHub saem antes, mas podem ter problemas.", u.beta)}`;
    bindPrefs(box);
    $$("[data-pref]", box).forEach((c) => c.addEventListener("change", () => c.dataset.pref === "update_beta" && setTimeout(check, 300)));
    const ck = $("[data-upd-check]", box);
    if (ck) ck.onclick = check;
    const dl = $("[data-upd-dl]", box);
    if (dl) dl.onclick = async () => { try { paint(await must("update_download")); watch(); } catch (e) { fail(e); } };
    const ins = $("[data-upd-install]", box);
    if (ins) ins.onclick = () => installUpdate(false);
    const pg = $("[data-upd-page]", box);
    if (pg) pg.onclick = () => must("open_url", L.page);
  };
  const watch = () => {
    clearInterval(poll);
    poll = setInterval(async () => {
      const u = await must("update_status").catch(() => null);
      if (!u || !alive(box)) return clearInterval(poll);
      paint(u);
      if (!u.busy) clearInterval(poll);
    }, 700);
  };
  const check = async () => {
    paint({ ...(await must("update_status")), state: "checking", busy: true, msg: "Procurando atualizações…" });
    try { paint(await must("update_check")); } catch (e) { fail(e); }
  };
  must("update_status").then((u) => { paint(u); if (u.busy) watch(); }).catch(() => {});
}

export async function installUpdate(bigpicture = false) {
  try {
    await must("update_install", bigpicture === true);
    toast("Instalando a atualização. O PhysicFlix vai fechar e abrir de novo sozinho.", "ok", 8000);
  } catch (e) { fail(e); }
}

// Aviso discreto quando há atualização (ao abrir o app)
export async function updateNotice() {
  for (let i = 0; i < 12; i++) {
    await new Promise((r) => setTimeout(r, 10000));
    const u = await must("update_status").catch(() => null);
    if (!u) return;
    if (u.ready) return toast(`PhysicFlix ${u.ready_label} baixado. Instale em Configurações › Atualizações.`, "ok", 9000);
    if (u.state === "available" && !u.can_install) return toast(`Saiu o PhysicFlix ${u.latest.label}. Baixe em Configurações › Atualizações.`, "ok", 9000);
    if (["uptodate", "error"].includes(u.state)) return;
  }
}

