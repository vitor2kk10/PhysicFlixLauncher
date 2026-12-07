// Ponto de entrada: escolha de perfil, casca principal, controle e Big Picture.
import { launch, must, native } from "./api.js";
import { adjustValue, focusEl, focusables, initGamepad, moveFocus } from "./input.js";
import { openKeyboard, wantsKeyboard } from "./osk.js";
import { refresh, store } from "./store.js";
import { $$, fail, toast } from "./ui.js";
import { bigPictureOpen, closeBigPicture, openBigPicture } from "./views/bigpicture.js";
import { shell } from "./views/browse.js";
import { profilesScreen } from "./views/profiles.js";
import { updateNotice } from "./views/system.js";
import { welcomeScreen } from "./views/welcome.js";

const app = document.getElementById("app");

async function pickProfile() {
  closeBigPicture();
  store.profile = null;
  await profilesScreen(app, {
    onPick: async (p) => {
      try {
        const r = await must("profile_use", p.id);
        store.profile = r.profile;
        await refresh();
        shell(app, { onSwitchProfile: pickProfile, onBigPicture: enterBigPicture, onWizard: openWizard });
        watchToolSetup();
        if (launch.bp) { launch.bp = false; enterBigPicture(!!store.info?.prefs?.start_fullscreen); }
      } catch (e) { fail(e); }
    },
  });
}

function enterBigPicture(restoreFull = null) {
  if (typeof restoreFull !== "boolean") restoreFull = null; // chamado por clique: recebe o evento
  if (store.profile) openBigPicture({ onSwitchProfile: pickProfile, onWizard: openWizard, restoreFull });
}

// Primeiros passos: na primeira abertura e pelo botão em Configurações / Big Picture
async function openWizard() {
  closeBigPicture();
  document.querySelectorAll(".overlay").forEach((o) => o.remove());
  try {
    await welcomeScreen(app, {
      onDone: async () => {
        store.info = await must("app_info");
        if (store.info.prefs.start_bigpicture) launch.bp = true;
        if (!store.profile) return pickProfile();
        await refresh();
        shell(app, { onSwitchProfile: pickProfile, onBigPicture: enterBigPicture, onWizard: openWizard });
        if (launch.bp) { launch.bp = false; enterBigPicture(); }
      },
    });
  } catch (e) { fail(e); pickProfile(); }
}

// Ferramentas de disco sendo baixadas em segundo plano (pedido feito no instalador)
let setupWatched = false;
async function watchToolSetup() {
  if (setupWatched) return;
  const r = await must("setup_status").catch(() => null);
  if (!r?.job?.running) return;
  setupWatched = true;
  toast("Baixando os programas em segundo plano (VLC, ffmpeg, dvdauthor, tsMuxeR)…", "ok", 6000);
  const t = setInterval(async () => {
    const s = await must("setup_status").catch(() => null);
    if (!s || s.job.running) return;
    clearInterval(t);
    if (s.job.phase === "done") toast("Programas prontos.");
    else toast("Alguns programas não foram baixados. Tente de novo em Configurações › Programas.", "error", 8000);
  }, 3000);
}

// Controle fora do Big Picture: move o foco entre botões e cartões
window.addEventListener("pf:input", (e) => {
  // no Big Picture o controle é dele, a não ser que um pop-up esteja aberto por cima
  if (bigPictureOpen() && !document.querySelector(".overlay")) return;
  const a = e.detail.action;
  const overlays = $$(".overlay");
  const scope = overlays.at(-1) || app;
  const cur = document.activeElement;
  const inScope = cur && cur !== document.body && scope.contains(cur);
  if ((a === "left" || a === "right") && inScope && adjustValue(cur, a)) return;
  if (["up", "down", "left", "right"].includes(a)) return moveFocus(a, scope);
  if (a === "ok") {
    const el = cur;
    if (inScope && wantsKeyboard(el)) openKeyboard(el);  // campo de texto: abre o teclado na tela
    else if (inScope && el.tagName === "SELECT") adjustValue(el, "right");
    else if (inScope && el.hasAttribute("data-spin")) el.dispatchEvent(new CustomEvent("pf:spin", { detail: 1 }));
    else if (inScope) el.click();
    else { const f = focusables(scope)[0]; if (f) focusEl(f); }
    return;
  }
  if (a === "back") {
    if (overlays.length) document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    return;
  }
  if (a === "start" && !overlays.length) enterBigPicture();
});

window.addEventListener("pf:gamepad", () => {
  if (store.profile && !bigPictureOpen()) toast("Controle conectado. Aperte Start para o modo Big Picture.");
});

// F11 liga/desliga a tela cheia em qualquer tela
window.addEventListener("keydown", (e) => {
  if (e.key === "F11") { e.preventDefault(); native.toggleFullscreen(); }
});

initGamepad();

// sinal de vida para o vigia de travamentos (data/logs/physicflix.log)
const beat = () => must("heartbeat", !document.hidden).catch(() => {});
setInterval(() => { if (!document.hidden) beat(); }, 5000);
document.addEventListener("visibilitychange", beat);

(async () => {
  try {
    store.info = await must("app_info");
    document.documentElement.classList.toggle("lite", !!store.info.prefs?.lite_mode);
    if (store.info.first_run) await openWizard();
    else await pickProfile();
    updateNotice();
  } catch (e) {
    app.innerHTML = `<div class="empty" style="padding-top:20vh"><h3>Não consegui falar com o PhysicFlix</h3><p>${e.message}</p></div>`;
  }
})();
