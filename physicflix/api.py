"""api.py — Métodos que a interface chama (via /api/<nome> no servidor local)."""

import os
import threading
import time

from . import config, crashlog, legacy, library, localfiles, network, player, setup_tools, tmdb, tools, winutil
from .updater import updater
from .author.common import AuthorError
try:
    from .author import creator
except ImportError:  # Pillow ausente: o resto do app funciona, só o criador fica indisponível
    creator = None
from .dump import ripper

VERSION = config.version()

# preferências simples (liga/desliga) que a interface pode mudar
PREFS = {"start_bigpicture": False, "start_fullscreen": False, "update_auto": True, "update_beta": None,
         "bp_exit_fullscreen": True, "lite_mode": False}

# Leitura dos drives: uma por vez. Um DVD girando pode segurar a leitura por vários segundos; sem a trava, as
# consultas a cada 7 s se acumulavam (várias threads lendo o mesmo drive ao mesmo tempo).
_drive_lock = threading.Lock()
_drive_last = {"drives": [], "at": 0.0}


def prefs():
    cfg = config.load()
    out = {k: cfg.get(k, d) for k, d in PREFS.items()}
    if out["update_beta"] is None:
        out["update_beta"] = updater.beta()
    return out


hooks = {"quit": lambda: os._exit(0)}  # trocado pelo app.py para fechar a janela direitinho


def _ok(**kw):
    return {"ok": True, **kw}


_NO_PIL = {"ok": False, "error": "O criador de discos precisa do Pillow. Rode: pip install -r requirements.txt"}


class Api:
    def __init__(self):
        self._legacy_result = None

    # -------------------------------------------------------------- app --
    def startup(self):
        self._legacy_result = legacy.auto_import()
        _adopt_legacy_settings()
        # ler a unidade de disco pode demorar (disco girando): nada disso segura a abertura da janela
        threading.Thread(target=self._bg_startup, daemon=True, name="startup").start()
        updater.start()

    def _bg_startup(self):
        try:
            library.sync_drives()
        except Exception:
            pass
        try:
            localfiles.scan()
        except Exception:
            pass
        library.enrich_missing()

    def app_quit(self):
        """Fecha o app pelo servidor (funciona mesmo se a ponte da janela não carregou)."""
        hooks["quit"]()
        return _ok()

    def app_info(self):
        cfg = config.load()
        return _ok(version=VERSION, version_label=updater.current_label(), tmdb_ready=bool(tmdb.api_key()),
                   vlc=player.find_vlc(), legacy_import=self._legacy_result, windows=winutil.IS_WIN,
                   first_run=not cfg.get("setup_done"), prefs=prefs(), portable=config.PORTABLE,
                   settings={"tmdb_api_key": cfg.get("tmdb_api_key", ""), "vlc_path": cfg.get("vlc_path", ""),
                             "dump_dir": cfg.get("dump_dir") or config.default_dump_dir(),
                             "movie_folders": cfg.get("movie_folders", []),
                             "default_movies_dir": config.DEFAULT_MOVIES_DIR})

    def settings_save(self, values):
        values = values or {}
        allowed = {"tmdb_api_key", "vlc_path", "dump_dir", "movie_folders"}
        clean = {}
        for k, v in values.items():
            if k not in allowed:
                continue
            if isinstance(v, str):
                v = v.strip().strip('"') or None
            clean[k] = v
        if clean.get("vlc_path") and not os.path.isfile(clean["vlc_path"]):
            return {"ok": False, "error": "Não achei o VLC nesse caminho."}
        if "movie_folders" in clean:
            before = {os.path.normcase(os.path.normpath(f)) for f in config.get("movie_folders") or []}
            folders = list(dict.fromkeys(os.path.normpath(f.strip().strip('"'))
                                         for f in (clean["movie_folders"] or []) if f and f.strip()))
            # só confere as pastas novas: um HD externo ou PC da rede desligado não impede salvar o resto
            missing = [f for f in folders if os.path.normcase(f) not in before and not os.path.isdir(f)]
            if missing:
                hint = " Confira se o outro PC está ligado e se você já entrou nele pelo Explorador." if network.is_network_path(missing[0]) else ""
                return {"ok": False, "error": f"Pasta não encontrada: {missing[0]}.{hint}"}
            clean["movie_folders"] = folders
        config.update(**clean)
        if "movie_folders" in clean:
            threading.Thread(target=localfiles.scan, daemon=True).start()
        if "tmdb_api_key" in clean:
            threading.Thread(target=library.enrich_missing, daemon=True).start()
        return self.app_info()

    # ------------------------------------------- primeiros passos / preferências --
    def prefs_save(self, values):
        clean = {k: bool(v) for k, v in (values or {}).items() if k in PREFS}
        if clean:
            config.update(**clean)
        return _ok(prefs=prefs())

    def wizard_done(self):
        config.update(setup_done=VERSION)
        return _ok()

    def tmdb_test(self, key):
        return tmdb.test_key(key)

    def open_url(self, url):
        return _ok(opened=winutil.open_url(url))

    def heartbeat(self, visible=True):
        """Sinal de vida da interface (a cada 5 s). Com a janela escondida (VLC na frente, minimizada), o
        navegador segura os timers: aí o vigia de travamento fica desligado."""
        if visible:
            crashlog.beat()
        else:
            crashlog._state["beat"] = 0.0
        return _ok()

    def open_log(self):
        return _ok(opened=winutil.open_folder(crashlog.log_dir()), path=crashlog.path())

    def open_folder(self, path):
        return _ok(opened=winutil.open_folder(path))

    # ------------------------------------------------------------- rede --
    def net_status(self):
        return _ok(**network.status())

    def net_enable(self, paths, access="full", make_private=False):
        try:
            uncs = network.enable(paths, access, make_private)
        except network.NetError as e:
            return {"ok": False, "error": str(e)}
        return _ok(uncs=uncs, **network.status())

    def net_disable(self, paths=None):
        try:
            network.disable(paths)
        except network.NetError as e:
            return {"ok": False, "error": str(e)}
        return _ok(**network.status())

    # ------------------------------------------------------- atualizações --
    def update_status(self):
        return _ok(**updater.status())

    def update_check(self):
        updater.check()
        return _ok(**updater.status())

    def update_download(self):
        if not updater.download():
            return {"ok": False, "error": "Nada para baixar agora (procure atualizações primeiro)."}
        return _ok(**updater.status())

    def update_install(self, bigpicture=False):
        updater.relaunch_args = lambda: "--bigpicture" if bigpicture else ""
        ok, msg = updater.install()
        return _ok(**updater.status()) if ok else {"ok": False, "error": msg}

    def legacy_import(self, path=None):
        path = (path or "").strip().strip('"') or legacy.find_legacy_db()
        return legacy.import_legacy(path)

    # ----------------------------------------------------------- perfis --
    def profiles_list(self):
        return _ok(**library.list_profiles())

    def profile_create(self, name, avatar):
        return _ok(**library.create_profile(name, avatar))

    def profile_update(self, pid, name, avatar):
        library.update_profile(pid, name, avatar)
        return _ok()

    def profile_delete(self, pid):
        library.delete_profile(pid)
        return _ok()

    def profile_use(self, pid):
        return _ok(profile=library.use_profile(pid))

    def profile_claim_legacy(self, pid):
        return _ok(claimed=library.claim_legacy(pid))

    # --------------------------------------------------------- catálogo --
    def catalog(self, pid):
        return _ok(**library.catalog(pid))

    def scan_drives(self):
        if not _drive_lock.acquire(blocking=False):  # já tem uma leitura em andamento: devolve a última
            return _ok(drives=_drive_last["drives"], busy=True)
        try:
            drives = library.sync_drives()
            _drive_last.update(drives=drives, at=time.time())
        except RuntimeError as e:
            return {"ok": False, "error": str(e)}
        finally:
            _drive_lock.release()
        return _ok(drives=drives)

    def enrich(self):
        threading.Thread(target=library.enrich_missing, daemon=True).start()
        return _ok()

    # ------------------------------------------------------------ extração --
    def _rip_source(self, did):
        d = library.get_disc(did)
        if not d:
            raise library.LibError("Disco não encontrado.")
        live = library._live["by_disc"].get(did)
        if not live:
            library.sync_drives()
            live = library._live["by_disc"].get(did)
        if not live:
            raise library.LibError(f"Insira o disco “{d['label']}” no drive.")
        return {"disc_id": did, "label": d["label"], "drive": live["drive"], "mount": live.get("mount_point"),
                "disc_type": d["disc_type"]}

    def rip_info(self):
        st = tools.status()
        return _ok(tools=st, dump_dir=config.get("dump_dir") or config.default_dump_dir(), job=ripper.status())

    def rip_scan(self, did, engine="native"):
        src = self._rip_source(did)
        try:
            return _ok(**ripper.scan(src, engine), source=src)
        except (ripper.RipError, OSError) as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:  # estrutura estranha no disco
            return {"ok": False, "error": f"Não consegui ler a estrutura do disco: {e}"}

    def rip_start(self, did, opts):
        src = self._rip_source(did)
        o = {**(opts or {}), **src}
        if (o.get("dest_root") or "").strip():
            config.update(dump_dir=o["dest_root"].strip())
        try:
            st = ripper.start(o, on_finish=lambda s: library.register_dump(did, s.get("files"), s.get("as_episodes"))
                              if s.get("phase") == "done" else None)
        except ripper.RipError as e:
            return {"ok": False, "error": str(e)}
        return _ok(job=st)

    def rip_status(self):
        return _ok(job=ripper.status())

    def rip_cancel(self):
        return _ok(cancelled=ripper.cancel())

    # ----------------------------------------------- instalador de ferramentas --
    def setup_status(self):
        return _ok(**setup_tools.status())

    def setup_start(self, keys=None, force=False):
        try:
            return _ok(job=setup_tools.start(keys, force))
        except setup_tools.SetupError as e:
            return {"ok": False, "error": str(e)}

    def setup_cancel(self):
        setup_tools.cancel()
        return _ok()

    # ---------------------------------------------------------- criador --
    def author_info(self):
        if creator is None:
            return _NO_PIL
        return _ok(**creator.info(), draft=config.get("author_draft"))

    def author_draft_save(self, proj):
        config.update(author_draft=proj or None)
        return _ok()

    def author_probe(self, paths):
        if creator is None:
            return _NO_PIL
        out, errors = [], []
        for p in paths or []:
            try:
                out.append(creator.describe(p))
            except AuthorError as e:
                errors.append(str(e))
        return _ok(videos=out, errors=errors)

    def author_estimate(self, proj):
        if creator is None:
            return _NO_PIL
        try:
            return _ok(**creator.estimate(proj))
        except AuthorError as e:
            return {"ok": False, "error": str(e)}

    def author_preview(self, proj, page=0, highlight=0):
        if creator is None:
            return _NO_PIL
        try:
            return _ok(**creator.preview(proj, page, highlight))
        except AuthorError as e:
            return {"ok": False, "error": str(e)}

    def author_gallery(self, proj):
        if creator is None:
            return _NO_PIL
        return _ok(images=creator.gallery(proj))

    def author_start(self, proj):
        if creator is None:
            return _NO_PIL
        proj = proj or {}
        if (proj.get("out_dir") or "").strip():
            config.update(author_dir=proj["out_dir"].strip())
        try:
            st = creator.start(proj, on_finish=lambda p, s: library.register_authored(p.get("title_id"), s.get("outputs"), p.get("name")))
        except AuthorError as e:
            return {"ok": False, "error": str(e)}
        return _ok(job=st)

    def author_status(self):
        if creator is None:
            return _NO_PIL
        return _ok(job=creator.status())

    def author_cancel(self):
        if creator is None:
            return _NO_PIL
        return _ok(cancelled=creator.cancel())

    def file_remove(self, fid):
        library.remove_file(fid)
        return _ok()

    def tools_save(self, values):
        values = values or {}
        paths = dict(config.get("tool_paths") or {})
        for k, v in (values.get("paths") or {}).items():
            v = (v or "").strip().strip('"')
            if v and not os.path.isfile(v):
                return {"ok": False, "error": f"Arquivo não encontrado: {v}"}
            if v:
                paths[k] = v
            else:
                paths.pop(k, None)
        d = (values.get("tools_dir") or "").strip().strip('"')
        if d and not os.path.isdir(d):
            return {"ok": False, "error": f"Pasta não encontrada: {d}"}
        config.update(tool_paths=paths, tools_dir=d or None)
        tools._ff_caps.cache_clear()
        return self.rip_info()

    # ---------------------------------------------------- pastas locais --
    def local_scan(self):
        if localfiles.status()["running"]:
            return _ok(status=localfiles.status())
        threading.Thread(target=localfiles.scan, daemon=True).start()
        return _ok(status={**localfiles.status(), "running": True})

    def local_status(self):
        return _ok(status=localfiles.status(), roots=localfiles.roots())

    def file_reassign(self, fid, payload):
        p = payload or {}
        tid = p.get("title_id")
        if not tid:
            from . import db
            with db.tx() as c:
                tid = library.upsert_title(c, p.get("kind") or "movie", p)
        localfiles.reassign_file(fid, tid, library._int(p.get("season_number")), library._int(p.get("episode")))
        return _ok(title_id=tid)

    # ------------------------------------------------------------- TMDB --
    def tmdb_search(self, query, kind="movie", page=1, year=None):
        res = tmdb.search(query, kind, page, year)
        return {"ok": "error" not in res, **res}

    def tmdb_details(self, tmdb_id, kind="movie"):
        res = tmdb.details(tmdb_id, kind)
        return {"ok": "error" not in res, **res}

    def tmdb_season(self, tmdb_id, season):
        res = tmdb.season_episodes(tmdb_id, season)
        return {"ok": "error" not in res, **res}

    # ---------------------------------------------------- obras / discos --
    def disc_identify(self, did, payload):
        return _ok(**library.identify_disc(did, payload))

    def disc_update(self, did, payload):
        library.update_disc(did, payload)
        return _ok()

    def disc_unlink(self, did):
        library.unlink_disc(did)
        return _ok()

    def disc_delete(self, did):
        library.delete_disc(did)
        return _ok()

    def title_update(self, tid, payload):
        return _ok(**library.update_title(tid, payload))

    def title_merge(self, keep, drop):
        library.merge_titles(keep, drop)
        return _ok()

    def season_update(self, tid, season, payload):
        library.update_season(tid, season, payload)
        return _ok()

    # -------------------------------------------------------- por perfil --
    def title_flags(self, pid, tid, flags):
        library.set_title_flags(pid, tid, **(flags or {}))
        return _ok()

    def disc_watched(self, pid, did, watched):
        library.set_disc_watched(pid, did, watched)
        return _ok()

    def episode_toggle(self, pid, did, episode):
        library.toggle_episode(pid, did, episode)
        return _ok()

    # ------------------------------------------------------- reprodução --
    def play_disc(self, pid, did):
        drive = library.live_drive(did)
        if not drive:
            library.sync_drives()
            drive = library.live_drive(did)
        if not drive:
            d = library.get_disc(did)
            return {"ok": False, "error": f"Insira o disco “{d['label'] if d else ''}” no drive."}
        res = player.play_disc(drive)
        if res.get("ok"):
            library.mark_disc_played(pid, did)
        return res

    def play_file(self, pid, fid, from_start=False):
        f = library.get_file(fid)
        if not f:
            return {"ok": False, "error": "Arquivo não encontrado no acervo."}
        start = 0 if from_start else library.get_progress(pid, fid)
        res = player.play_file(f["path"], start,
                               on_progress=lambda pos, dur: library.save_progress(pid, fid, pos, dur))
        if res.get("ok") and f.get("disc_id") and os.path.isdir(f["path"]):
            library.mark_disc_played(pid, f["disc_id"])
        return res


def _adopt_legacy_settings():
    """Traz a chave do TMDB do config.json da versão antiga, se ainda não houver."""
    if config.get("tmdb_api_key"):
        return
    import json
    for db_path in config.legacy_candidates():
        cfg_path = os.path.join(os.path.dirname(db_path), "config.json")
        try:
            with open(cfg_path, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            continue
        key = old.get("tmdb_api_key")
        if key and key != "COLE_SUA_CHAVE_DO_TMDB_AQUI":
            config.update(tmdb_api_key=key)
            return
