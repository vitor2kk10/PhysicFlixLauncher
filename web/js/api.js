// Ponte com o backend Python (servidor local). O token vem no #t= da URL.
const params = new URLSearchParams(location.hash.slice(1));
const token = params.get("t") || sessionStorage.getItem("pf-token");
// opções de abertura (ex.: atalho "PhysicFlix (Big Picture)" abre com bp=1)
export const launch = { bp: params.get("bp") === "1" || sessionStorage.getItem("pf-bp") === "1" };
if (params.get("bp") === "1") sessionStorage.setItem("pf-bp", "1");
if (token) { sessionStorage.setItem("pf-token", token); history.replaceState(null, "", location.pathname); }

export async function call(name, ...args) {
  const res = await fetch(`/api/${name}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-PF-Token": token || "" },
    body: JSON.stringify({ args }),
  });
  if (!res.ok) throw new Error(`Falha na API (${res.status})`);
  return res.json();
}

// Chama e lança erro com a mensagem do backend quando ok=false
export async function must(name, ...args) {
  const r = await call(name, ...args);
  if (r && r.ok === false) throw new Error(r.error || "Algo deu errado.");
  return r;
}

// Recursos que só existem na janela nativa (pywebview)
export const native = {
  get ready() { return !!(window.pywebview && window.pywebview.api); },
  async chooseFolder(start) { return this.ready ? window.pywebview.api.choose_folder(start || "") : null; },
  async chooseFile(kind) { return this.ready ? window.pywebview.api.choose_file(kind) : null; },
  async chooseFiles(kind) { return this.ready ? window.pywebview.api.choose_files(kind) : []; },
  // a tela cheia é controlada no Python, que sabe o estado real (a janela pode já abrir em tela cheia)
  async isFullscreen() {
    if (this.ready && window.pywebview.api.is_fullscreen) return !!(await window.pywebview.api.is_fullscreen());
    return !!document.fullscreenElement;
  },
  async setFullscreen(on) {
    try {
      if (this.ready) return !!(await window.pywebview.api.set_fullscreen(!!on));
      if (on && !document.fullscreenElement) await document.documentElement.requestFullscreen?.();
      else if (!on && document.fullscreenElement) await document.exitFullscreen?.();
    } catch { /* navegador pode negar sem gesto do usuário */ }
    return !!document.fullscreenElement;
  },
  async toggleFullscreen() { return this.setFullscreen(!(await this.isFullscreen())); },
  async quit() {
    // pelo servidor primeiro: funciona mesmo se a ponte nativa ainda não carregou
    try { await call("app_quit"); return; } catch { /* segue */ }
    if (this.ready && window.pywebview.api.quit) await window.pywebview.api.quit(); else window.close();
  },
};
