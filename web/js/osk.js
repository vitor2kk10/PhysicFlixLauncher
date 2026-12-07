// Teclado na tela: para digitar com o controle (busca, nome de perfil, identificar disco…).
// Abre por cima de tudo, escreve direto no campo de texto e avisa o campo a cada letra (evento "input").
//   A  aperta a tecla   B  fecha   X  apaga   Y  espaço   Start  confirma
// O teclado físico continua funcionando enquanto ele está aberto.
import { focusEl } from "./input.js";
import { $, $$, esc, icon, overlay } from "./ui.js";

const LAYOUTS = {
  abc: ["1234567890", "qwertyuiop", "asdfghjklç", "zxcvbnm-'."],
  acc: ["1234567890", "áàâãäéêèíî", "óôõöúüçñ&:", "!?,()/#+_@"],
};

let open = null;
export const keyboardOpen = () => !!open;

const isText = (el) => el && ((el.tagName === "INPUT" && !["checkbox", "radio", "range", "button", "submit", "file", "color", "number", "hidden"].includes(el.type)) || el.tagName === "TEXTAREA");
export const wantsKeyboard = isText;

export function openKeyboard(input, { title, onDone } = {}) {
  if (!isText(input) || open) return;
  const label = title || input.getAttribute("aria-label") || input.placeholder || input.closest("label")?.firstChild?.textContent?.trim() || "Digite";
  const st = { layer: "abc", caps: false, original: input.value };
  const m = overlay(`<div class="osk">
      <div class="osk-head"><span class="eyebrow">${esc(label)}</span><div class="osk-text" data-text></div></div>
      <div class="osk-keys" data-keys></div>
      <div class="osk-row osk-actions">
        <button class="osk-key wide" data-k="caps">⇧ Aa</button>
        <button class="osk-key wide" data-k="layer">áé!</button>
        <button class="osk-key space" data-k="space">espaço</button>
        <button class="osk-key wide" data-k="back">${icon("left")} Apagar</button>
        <button class="osk-key wide" data-k="clear">Limpar</button>
        <button class="osk-key wide ok" data-k="ok">${icon("check")} OK</button>
      </div>
      <div class="osk-hints"><span><i class="g a">A</i> Tecla</span><span><i class="g x">X</i> Apagar</span><span><i class="g y">Y</i> Espaço</span><span><i class="g">≡</i> OK</span><span><i class="g b">B</i> Fechar</span></div>
    </div>`, { sheetClass: "sheet osk-sheet", onClose: () => {
      window.removeEventListener("pf:input", onPad, true);
      window.removeEventListener("keydown", onKey, true);
      open = null;
      onDone?.(input.value);
      setTimeout(() => input.isConnected && input.focus({ preventScroll: true }), 30);
    } });
  open = m;
  const s = m.sheet;

  const text = () => { $("[data-text]", s).innerHTML = `${esc(input.value)}<i class="osk-caret"></i>`; };
  const emit = () => { input.dispatchEvent(new Event("input", { bubbles: true })); text(); };
  const type = (ch) => {
    if (input.maxLength > 0 && input.value.length >= input.maxLength) return;
    input.value += st.caps ? ch.toLocaleUpperCase("pt-BR") : ch;
    if (st.caps && st.once) { st.caps = false; st.once = false; paintKeys(); }
    emit();
  };
  const backspace = () => { input.value = [...input.value].slice(0, -1).join(""); emit(); };
  const done = () => {
    input.dispatchEvent(new Event("change", { bubbles: true }));
    m.close();
    // quem usa Enter para buscar/salvar continua funcionando
    setTimeout(() => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })), 260);
  };

  function paintKeys() {
    const focusedKey = document.activeElement?.closest?.(".osk-keys") ? [...$$(".osk-key", s)].indexOf(document.activeElement) : -1;
    $("[data-keys]", s).innerHTML = LAYOUTS[st.layer].map((row) => `<div class="osk-row">${[...row].map((ch) => {
      const shown = st.caps ? ch.toLocaleUpperCase("pt-BR") : ch;
      return `<button class="osk-key" data-ch="${esc(ch)}">${esc(shown)}</button>`;
    }).join("")}</div>`).join("");
    $("[data-k=caps]", s).classList.toggle("on", st.caps);
    $("[data-k=layer]", s).innerHTML = st.layer === "abc" ? "áé!" : "abc";
    if (focusedKey >= 0) { const k = $$(".osk-key", s)[focusedKey]; if (k) k.focus({ preventScroll: true }); }
  }

  s.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.ch) return type(b.dataset.ch);
    switch (b.dataset.k) {
      case "caps": st.caps = !st.caps; st.once = st.caps; return paintKeys();
      case "layer": st.layer = st.layer === "abc" ? "acc" : "abc"; return paintKeys();
      case "space": return type(" ");
      case "back": return backspace();
      case "clear": input.value = ""; return emit();
      case "ok": return done();
    }
  });

  // controle: atalhos próprios (as setas e o A ficam com a navegação comum dos pop-ups)
  const onPad = (e) => {
    const a = e.detail.action;
    if (a === "x") { e.stopImmediatePropagation(); backspace(); }
    else if (a === "y") { e.stopImmediatePropagation(); type(" "); }
    else if (a === "start") { e.stopImmediatePropagation(); done(); }
    else if (a === "lb" || a === "rb") { e.stopImmediatePropagation(); st.caps = !st.caps; st.once = false; paintKeys(); }
  };
  // teclado físico: digita direto, Enter confirma
  const onKey = (e) => {
    if (open !== m) return;
    if (e.key === "Enter" && !(document.activeElement?.closest?.(".osk"))) { e.preventDefault(); return done(); }
    if (e.key === "Enter" || e.key === "Escape" || e.key.startsWith("Arrow") || e.key === "Tab") return;
    if (e.key === "Backspace") { e.preventDefault(); return backspace(); }
    if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      input.value += e.key;
      emit();
    }
  };
  window.addEventListener("pf:input", onPad, true);
  window.addEventListener("keydown", onKey, true);
  paintKeys();
  text();
  setTimeout(() => focusEl($(".osk-key", s)), 40);
  return m;
}
