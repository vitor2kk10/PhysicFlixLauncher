// Tela "Quem está assistindo?" e editor de perfil.
import { must } from "../api.js";
import { AVATARS, photoToAvatar } from "../avatars.js";
import { $, $$, confirmBox, el, esc, fail, icon, modal, toast } from "../ui.js";

export async function profilesScreen(app, { onPick, manage = false }) {
  const { profiles, legacy_pending } = await must("profiles_list");
  const screen = el(`<div class="screen enter"><div class="profiles">
      <div class="logo"><span class="disc"></span><span>physic<b>flix</b></span></div>
      <h1>${profiles.length ? (manage ? "Gerenciar <b>perfis</b>" : "Quem está <b>assistindo?</b>") : "Vamos criar <b>seu perfil</b>"}</h1>
      <div class="profile-grid"></div>
      ${profiles.length ? `<button class="btn btn-glass" data-manage>${manage ? "Concluído" : `${icon("edit")} Gerenciar perfis`}</button>` : ""}
    </div></div>`);
  const grid = $(".profile-grid", screen);

  profiles.forEach((p, i) => {
    const tile = el(`<button class="profile-tile" style="animation-delay:${i * 60}ms">
      <div class="pic"><img src="${esc(p.avatar)}" alt="">${manage ? `<div class="edit-badge">${icon("edit")}</div>` : ""}</div>
      <span>${esc(p.name)}</span></button>`);
    tile.onclick = () => manage
      ? editProfile(p, () => profilesScreen(app, { onPick, manage: true }))
      : onPick(p);
    grid.appendChild(tile);
  });
  if (profiles.length < 8) {
    const add = el(`<button class="profile-tile add" style="animation-delay:${profiles.length * 60}ms">
      <div class="pic">${icon("plus")}</div><span>Novo perfil</span></button>`);
    add.onclick = () => editProfile(null, async (created) => {
      if (created && !manage) {
        if (created.claimed_legacy) toast("Seu histórico da versão antiga foi trazido para este perfil.");
        const { profiles: all } = await must("profiles_list");
        onPick(all.find((x) => x.id === created.id));
      } else profilesScreen(app, { onPick, manage });
    }, { legacyPending: legacy_pending && !profiles.length });
    grid.appendChild(add);
  }
  const mg = $("[data-manage]", screen);
  if (mg) mg.onclick = () => profilesScreen(app, { onPick, manage: !manage });
  app.replaceChildren(screen);
  $(".profile-tile", screen)?.focus();
  if (!profiles.length) setTimeout(() => $(".profile-tile.add", screen)?.click(), 500);
}

export function editProfile(p, done, { legacyPending = false } = {}) {
  let avatar = p?.avatar || AVATARS[Math.floor(Math.random() * AVATARS.length)];
  const m = modal(`
    <h2>${p ? "Editar perfil" : "Novo perfil"}</h2>
    <p class="lead">${p ? "" : "Sem conta, sem senha: só um nome e um avatar. Cada perfil tem sua própria lista, notas e histórico."}
      ${legacyPending ? "<br>O histórico da versão antiga (assistidos e Minha lista) vem junto com este primeiro perfil." : ""}</p>
    <div style="display:flex;gap:22px;align-items:center;margin-bottom:22px">
      <div class="avatar-preview"><img alt=""></div>
      <label class="field" style="flex:1">Nome<input class="input" maxlength="24" placeholder="Como você quer ser chamado?" value="${esc(p?.name || "")}"></label>
    </div>
    <div class="avatar-grid"></div>
    <div style="margin-top:14px"><label class="btn btn-glass btn-sm">${icon("upload")} Usar uma foto<input type="file" accept="image/*" hidden></label></div>
    <p class="err hidden"></p>
    <div class="foot">
      ${p ? `<button class="btn btn-ghost btn-danger left" data-del>${icon("trash")} Excluir perfil</button>` : ""}
      <button class="btn btn-ghost" data-cancel>Cancelar</button>
      <button class="btn btn-primary" data-save>${p ? "Salvar" : "Criar perfil"}</button>
    </div>`, { narrow: false });
  const s = m.sheet;
  const prev = $(".avatar-preview img", s);
  const grid = $(".avatar-grid", s);
  const paint = () => {
    prev.src = avatar;
    $$("button", grid).forEach((b) => b.classList.toggle("on", b.dataset.src === avatar));
  };
  AVATARS.forEach((src) => {
    const b = el(`<button data-src="${src}"><img src="${src}" alt=""></button>`);
    b.onclick = () => { avatar = src; paint(); };
    grid.appendChild(b);
  });
  paint();
  $("input[type=file]", s).onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try { avatar = await photoToAvatar(f); paint(); } catch (err) { fail(err); }
  };
  const name = $("input.input", s);
  setTimeout(() => name.focus(), 120);
  name.onkeydown = (e) => { if (e.key === "Enter") $("[data-save]", s).click(); };
  $("[data-cancel]", s).onclick = m.close;
  $("[data-save]", s).onclick = async () => {
    try {
      let created = null;
      if (p) await must("profile_update", p.id, name.value, avatar);
      else created = await must("profile_create", name.value, avatar);
      m.close();
      done(created);
    } catch (err) {
      const e = $(".err", s); e.textContent = err.message; e.classList.remove("hidden");
    }
  };
  const del = $("[data-del]", s);
  if (del) del.onclick = async () => {
    if (!(await confirmBox("Excluir perfil?", `A lista, as notas e o histórico de “${p.name}” serão apagados. O acervo continua intacto.`, "Excluir", true))) return;
    await must("profile_delete", p.id).catch(fail);
    m.close();
    done(null);
  };
}
