// Controle (Gamepad API) e navegação espacial por foco.
// Emite window "pf:input" com detail.action:
//   up down left right ok back x y lb rb start select

const MAP = { 0: "ok", 1: "back", 2: "x", 3: "y", 4: "lb", 5: "rb", 8: "select", 9: "start", 12: "up", 13: "down", 14: "left", 15: "right" };
const REPEAT = new Set(["up", "down", "left", "right"]);
const state = { held: {}, running: false, connected: 0 };

export const emit = (action) => window.dispatchEvent(new CustomEvent("pf:input", { detail: { action } }));

function press(action, now) {
  const h = state.held[action];
  if (!h) { state.held[action] = { t: now, next: now + 380 }; emit(action); return; }
  if (REPEAT.has(action) && now >= h.next) { h.next = now + 110; emit(action); }
}

function loop(now) {
  const pads = navigator.getGamepads ? [...navigator.getGamepads()].filter(Boolean) : [];
  if (!pads.length) { state.running = false; return; }
  const active = new Set();
  for (const p of pads) {
    p.buttons.forEach((b, i) => { if (MAP[i] && (b.pressed || b.value > 0.6)) active.add(MAP[i]); });
    const [x = 0, y = 0] = p.axes;
    if (x < -0.55) active.add("left"); else if (x > 0.55) active.add("right");
    if (y < -0.55) active.add("up"); else if (y > 0.55) active.add("down");
  }
  for (const a of active) press(a, now);
  for (const a of Object.keys(state.held)) if (!active.has(a)) delete state.held[a];
  requestAnimationFrame(loop);
}

function start() {
  if (state.running) return;
  state.running = true;
  requestAnimationFrame(loop);
}

export function initGamepad() {
  window.addEventListener("gamepadconnected", () => {
    state.connected++;
    window.dispatchEvent(new CustomEvent("pf:gamepad", { detail: { connected: true } }));
    start();
  });
  window.addEventListener("gamepaddisconnected", () => { state.connected = Math.max(0, state.connected - 1); });
  if (navigator.getGamepads && [...navigator.getGamepads()].some(Boolean)) start();
}

export const hasGamepad = () => !!(navigator.getGamepads && [...navigator.getGamepads()].some(Boolean));

// ---------------------------------------------------------- foco espacial --
const FOCUSABLE = "button:not([disabled]), [tabindex='0'], input:not([type=hidden]), select, textarea, a[href]";

export function focusables(scope) {
  return [...scope.querySelectorAll(FOCUSABLE)].filter((el) => {
    if (el.closest(".hidden") || el.getAttribute("tabindex") === "-1") return false; // -1: só para o mouse
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  });
}

export function moveFocus(dir, scope) {
  const items = focusables(scope);
  if (!items.length) return;
  const cur = scope.contains(document.activeElement) && document.activeElement !== scope ? document.activeElement : null;
  if (!cur) { focusEl(items[0]); return; }
  const a = cur.getBoundingClientRect();
  const ax = a.left + a.width / 2, ay = a.top + a.height / 2;
  let best = null, bestScore = Infinity;
  for (const el of items) {
    if (el === cur) continue;
    const b = el.getBoundingClientRect();
    const bx = b.left + b.width / 2, by = b.top + b.height / 2;
    const dx = bx - ax, dy = by - ay;
    let main, cross;
    if (dir === "right") { if (b.left < a.right - 4 && dx <= 4) continue; main = dx; cross = dy; }
    else if (dir === "left") { if (b.right > a.left + 4 && dx >= -4) continue; main = -dx; cross = dy; }
    else if (dir === "down") { if (b.top < a.bottom - 4 && dy <= 4) continue; main = dy; cross = dx; }
    else { if (b.bottom > a.top + 4 && dy >= -4) continue; main = -dy; cross = dx; }
    if (main <= 0) continue;
    const score = main + Math.abs(cross) * 2.2;
    if (score < bestScore) { bestScore = score; best = el; }
  }
  if (best) focusEl(best);
}

export function focusEl(el) {
  el.focus({ preventScroll: true });
  el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
}

// ◀ ▶ do controle em campos de valor: muda o valor em vez de sair do campo.
// select: opção anterior/seguinte · número: -1/+1 · [data-spin]: avisa com o evento "pf:spin" (detail = -1 ou 1)
export function adjustValue(el, dir) {
  if (!el) return false;
  const d = dir === "left" ? -1 : dir === "right" ? 1 : 0;
  if (!d) return false;
  if (el.tagName === "SELECT") {
    const n = el.options.length;
    if (!n) return true;
    let i = el.selectedIndex;
    do { i += d; } while (i >= 0 && i < n && el.options[i].disabled);
    if (i < 0 || i >= n) return true;
    el.selectedIndex = i;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return true;
  }
  if (el.tagName === "INPUT" && el.type === "number") {
    if (!el.value) el.value = el.min || "0";
    try { d > 0 ? el.stepUp() : el.stepDown(); } catch { el.value = String((+el.value || 0) + d); }
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    return true;
  }
  if (el.hasAttribute?.("data-spin")) {
    el.dispatchEvent(new CustomEvent("pf:spin", { detail: d }));
    return true;
  }
  return false;
}
