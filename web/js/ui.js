// Utilitários de interface: escape, ícones, toasts, sobreposições e menus.

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export function el(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const P = {
  play: '<path fill="currentColor" d="M8 5.5v13a1 1 0 0 0 1.5.86l11-6.5a1 1 0 0 0 0-1.72l-11-6.5A1 1 0 0 0 8 5.5z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
  disc: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/><path d="M12 3a9 9 0 0 1 9 9"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
  chevron: '<path d="M6 9l6 6 6-6"/>',
  left: '<path d="M15 5l-7 7 7 7"/>',
  right: '<path d="M9 5l7 7-7 7"/>',
  star: '<path fill="currentColor" stroke="none" d="M12 2.8l2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4-4.7-4.4 6.4-.8z"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M14 6l4 4"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M21.5 20a6.5 6.5 0 0 0-4-6"/>',
  bookmark: '<path d="M6 3h12v18l-6-4-6 4z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  unlink: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/><path d="M4 4l16 16"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  file: '<path d="M14 3H6v18h12V7z"/><path d="M14 3v4h4"/>',
  gamepad: '<rect x="2.5" y="7" width="19" height="11" rx="5.5"/><path d="M7 11v3M5.5 12.5h3"/><circle cx="16" cy="11.5" r=".8" fill="currentColor"/><circle cx="18" cy="13.5" r=".8" fill="currentColor"/>',
  logout: '<path d="M15 4h4v16h-4"/><path d="M10 8l-4 4 4 4M6 12h10"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v4h16v-4"/>',
  net: '<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-2h12v2"/>',
  download: '<path d="M12 4v12M7 11l5 5 5-5"/><path d="M4 16v4h16v-4"/>',
  screen: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  power: '<path d="M12 3v9"/><path d="M6.3 6.3a8 8 0 1 0 11.4 0"/>',
  folder: '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/>',
  sparkle: '<path d="M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z"/>',
  merge: '<path d="M7 4v5a5 5 0 0 0 5 5h5"/><path d="M14 11l3 3-3 3"/><path d="M7 20v-4"/>',
};

export function icon(name, cls = "") {
  return `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[name] || ""}</svg>`;
}

export function toast(text, kind = "ok", ms = 3600) {
  const box = document.getElementById("toasts");
  const t = el(`<div class="toast glass ${kind}"><span class="dot"></span><span>${esc(text)}</span></div>`);
  box.appendChild(t);
  setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 320); }, ms);
}

export const fail = (e) => toast(e?.message || String(e), "error", 5200);

// Abre uma sobreposição (painel/modal). Devolve {root, close}.
export function overlay(inner, { onClose, sheetClass = "sheet" } = {}) {
  const root = el(`<div class="overlay"><div class="${sheetClass}"></div></div>`);
  const sheet = root.firstElementChild;
  if (typeof inner === "string") sheet.innerHTML = inner; else sheet.appendChild(inner);
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    root.classList.add("closing");
    document.removeEventListener("keydown", onKey);
    setTimeout(() => { root.remove(); onClose?.(); }, 240);
  };
  const onKey = (e) => { if (e.key === "Escape" && root === $$(".overlay").at(-1)) close(); };
  root.addEventListener("mousedown", (e) => { if (e.target === root) close(); });
  document.addEventListener("keydown", onKey);
  document.body.appendChild(root);
  return { root, sheet, close };
}

export function modal(html, opts = {}) {
  return overlay(html, { ...opts, sheetClass: `sheet modal ${opts.narrow ? "narrow" : ""}` });
}

export function confirmBox(title, text, okLabel = "Confirmar", danger = false) {
  return new Promise((resolve) => {
    let answer = false;
    const m = modal(`<h2>${esc(title)}</h2><p class="lead">${esc(text)}</p>
      <div class="foot"><button class="btn btn-ghost" data-no>Cancelar</button>
      <button class="btn ${danger ? "btn-glass btn-danger" : "btn-primary"}" data-yes>${esc(okLabel)}</button></div>`,
      { narrow: true, onClose: () => resolve(answer) });
    $("[data-no]", m.sheet).onclick = m.close;
    $("[data-yes]", m.sheet).onclick = () => { answer = true; m.close(); };
    $("[data-yes]", m.sheet).focus();
  });
}

let openMenu = null;
export function popMenu(anchor, items) {
  openMenu?.remove();
  const m = el(`<div class="menu glass"></div>`);
  for (const it of items) {
    if (it === "-") { m.appendChild(el("<hr>")); continue; }
    const b = el(`<button>${it.img ? `<img src="${esc(it.img)}" alt="">` : icon(it.icon || "")}<span>${esc(it.label)}</span></button>`);
    b.onclick = () => { close(); it.run(); };
    m.appendChild(b);
  }
  document.body.appendChild(m);
  const r = anchor.getBoundingClientRect();
  m.style.top = `${r.bottom + 10}px`;
  m.style.right = `${Math.max(12, innerWidth - r.right)}px`;
  const close = () => { m.remove(); openMenu = null; document.removeEventListener("mousedown", away); };
  const away = (e) => { if (!m.contains(e.target) && !anchor.contains(e.target)) close(); };
  setTimeout(() => document.addEventListener("mousedown", away));
  openMenu = m;
}

export function imgLoad(root = document) {
  $$("img[data-src]", root).forEach((img) => {
    img.onload = () => img.classList.add("ok");
    img.onerror = () => img.remove();
    img.src = img.dataset.src;
    img.removeAttribute("data-src");
  });
}

export function fmtDur(s) {
  s = Math.round(s || 0);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  if (!h && !m) return `${s}s`;
  return h ? `${h}h ${String(m).padStart(2, "0")}min` : `${m}min`;
}

export function debounce(fn, ms = 250) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}
