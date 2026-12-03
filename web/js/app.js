// Ponto de entrada: escolha de perfil, casca principal, controle e Big Picture.
import { launch, must } from "./api.js";
import { focusEl, focusables, initGamepad, moveFocus } from "./input.js";
import { refresh, store } from "./store.js";
import { $$, fail, toast } from "./ui.js";
import { bigPictureOpen, closeBigPicture, openBigPicture } from "./views/bigpicture.js";
import { shell } from "./views/browse.js";
import { profilesScreen } from "./views/profiles.js";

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
        shell(app, { onSwitchProfile: pickProfile, onBigPicture: enterBigPicture });
        watchToolSetup();
        if (launch.bp) { launch.bp = false; enterBigPicture(); }
      } catch (e) { fail(e); }
    },
  });
}

function enterBigPicture() {
  if (store.profile) openBigPicture({ onSwitchProfile: pickProfile });
}

// Ferramentas de disco sendo baixadas em segundo plano (pedido feito no instalador)
let setupWatched = false;
async function watchToolSetup() {
  if (setupWatched) return;
  const r = await must("setup_status").catch(() => null);
  if (!r?.job?.running) return;
  setupWatched = true;
  toast("Baixando as ferramentas de disco em segundo plano (ffmpeg, dvdauthor, tsMuxeR)…", "ok", 6000);
  const t = setInterval(async () => {
    const s = await must("setup_status").catch(() => null);
    if (!s || s.job.running) return;
    clearInterval(t);
    if (s.job.phase === "done") toast("Ferramentas de disco prontas.");
    else toast("Algumas ferramentas não foram baixadas. Tente de novo em Configurações › Ferramentas.", "error", 8000);
  }, 3000);
}

// Controle fora do Big Picture: move o foco entre botões e cartões
window.addEventListener("pf:input", (e) => {
  if (bigPictureOpen()) return;
  const a = e.detail.action;
  const overlays = $$(".overlay");
  const scope = overlays.at(-1) || app;
  if (["up", "down", "left", "right"].includes(a)) return moveFocus(a, scope);
  if (a === "ok") {
    const el = document.activeElement;
    if (el && scope.contains(el) && el !== document.body) el.click();
    else { const f = focusables(scope)[0]; if (f) focusEl(f); }
    return;
  }
  if (a === "back") {
    if (overlays.length) document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    return;
  }
  if (a === "start") enterBigPicture();
});

window.addEventListener("pf:gamepad", () => {
  if (store.profile && !bigPictureOpen()) toast("Controle conectado. Aperte Start para o modo Big Picture.");
});

initGamepad();

(async () => {
  try {
    store.info = await must("app_info");
    await pickProfile();
  } catch (e) {
    app.innerHTML = `<div class="empty" style="padding-top:20vh"><h3>Não consegui falar com o PhysicFlix</h3><p>${e.message}</p></div>`;
  }
})();
