"""library.py — Acervo: obras, discos, arquivos, perfis e dados por perfil."""

import json
import os
import threading

from . import db, fsprobe, legacy, naming, scanner, tmdb

AVATAR_MAX = 400_000  # ~300 KB de imagem em data URL


class LibError(Exception):
    pass


def _norm(text):
    return (text or "").strip().casefold()


# ================================================================ perfis ==
def list_profiles():
    with db.tx() as c:
        out = db.rows(c.execute("SELECT * FROM profiles ORDER BY COALESCE(last_used_at, created_at) DESC"))
        pending = bool(legacy.pending_userdata(c))
    return {"profiles": out, "legacy_pending": pending}


def _check_profile(name, avatar):
    name = (name or "").strip()
    if not name:
        raise LibError("Dê um nome ao perfil.")
    if len(name) > 24:
        raise LibError("Nome muito longo (máx. 24 letras).")
    if not avatar or len(avatar) > AVATAR_MAX:
        raise LibError("Escolha um avatar (imagens até ~300 KB).")
    return name


def create_profile(name, avatar, claim_legacy=True):
    name = _check_profile(name, avatar)
    with db.tx() as c:
        pid = c.execute("INSERT INTO profiles (name, avatar, created_at) VALUES (?, ?, ?)",
                        (name, avatar, db.now())).lastrowid
        claimed = legacy.claim_userdata(c, pid) if claim_legacy else False
    return {"id": pid, "claimed_legacy": claimed}


def update_profile(pid, name, avatar):
    name = _check_profile(name, avatar)
    with db.tx() as c:
        c.execute("UPDATE profiles SET name = ?, avatar = ? WHERE id = ?", (name, avatar, pid))


def delete_profile(pid):
    with db.tx() as c:
        c.execute("DELETE FROM profiles WHERE id = ?", (pid,))


def use_profile(pid):
    with db.tx() as c:
        row = c.execute("SELECT * FROM profiles WHERE id = ?", (pid,)).fetchone()
        if not row:
            raise LibError("Perfil não encontrado.")
        c.execute("UPDATE profiles SET last_used_at = ? WHERE id = ?", (db.now(), pid))
        return dict(row)


def claim_legacy(pid):
    with db.tx() as c:
        return legacy.claim_userdata(c, pid)


# ================================================================ drives ==
_live = {"drives": [], "by_disc": {}}


def sync_drives():
    """Lê os drives, cadastra discos de vídeo novos e devolve o estado ao vivo."""
    drives = scanner.scan()
    by_disc = {}
    with db.tx() as c:
        for d in drives:
            if not (d["disc_present"] and d["label"] and d["disc_type"] in ("dvd", "bluray")):
                continue
            row = None
            if d["serial"]:
                row = c.execute("SELECT id FROM discs WHERE label = ? AND serial = ?",
                                (d["label"], d["serial"])).fetchone()
            if row is None:  # disco antigo (sem serial) com o mesmo rótulo: adota o serial
                row = c.execute("SELECT id FROM discs WHERE label = ? AND serial IS NULL", (d["label"],)).fetchone()
                if row and d["serial"]:
                    c.execute("UPDATE discs SET serial = ? WHERE id = ?", (d["serial"], row[0]))
            if row is None:
                did = c.execute(
                    "INSERT INTO discs (label, serial, disc_type, guessed_title, drive, added_at, last_seen_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (d["label"], d["serial"], d["disc_type"], d["guessed_title"], d["drive"], db.now(),
                     db.now())).lastrowid
            else:
                did = row[0]
                c.execute("UPDATE discs SET drive = ?, disc_type = ?, last_seen_at = ? WHERE id = ?",
                          (d["drive"], d["disc_type"], db.now(), did))
            d["disc_id"] = did
            by_disc[did] = d
    _live["drives"], _live["by_disc"] = drives, by_disc
    return drives


def live_drive(disc_id):
    d = _live["by_disc"].get(disc_id)
    return d["drive"] if d else None


# =============================================================== catálogo ==
def _user_title_map(c, pid):
    return {r["title_id"]: dict(r) for r in c.execute("SELECT * FROM user_titles WHERE profile_id = ?", (pid,))}


def catalog(pid):
    with db.tx() as c:
        titles = db.rows(c.execute("SELECT * FROM titles ORDER BY created_at DESC"))
        seasons = db.rows(c.execute("SELECT * FROM seasons ORDER BY season_number"))
        discs = db.rows(c.execute(
            "SELECT d.*, ud.watched AS u_watched, ud.watched_episodes AS u_eps, ud.last_played_at AS u_played "
            "FROM discs d LEFT JOIN user_discs ud ON ud.disc_id = d.id AND ud.profile_id = ? "
            "ORDER BY d.season_number, d.disc_number, d.added_at", (pid,)))
        files = db.rows(c.execute(
            "SELECT f.*, p.position_s, p.duration_s AS p_duration, p.finished, p.updated_at AS p_updated "
            "FROM files f LEFT JOIN progress p ON p.file_id = f.id AND p.profile_id = ? "
            "ORDER BY f.season_number, f.episode, f.name", (pid,)))
        users = _user_title_map(c, pid)

    present = fsprobe.exists_many([f["path"] for f in files])
    for f in files:
        f["exists"] = present[f["path"]]
        f["progress"] = None
        upd = f.pop("p_updated")
        if upd is not None:
            f["progress"] = {"position_s": f["position_s"], "duration_s": f["p_duration"],
                             "finished": bool(f["finished"]), "updated_at": upd}
        for k in ("position_s", "p_duration", "finished"):
            f.pop(k, None)

    files_by_disc, files_by_title = {}, {}
    for f in files:
        if f["disc_id"]:
            files_by_disc.setdefault(f["disc_id"], []).append(f)
        elif f["title_id"]:
            files_by_title.setdefault(f["title_id"], []).append(f)

    discs_by_title, unidentified = {}, []
    for d in discs:
        try:
            eps = json.loads(d.pop("u_eps") or "[]")
        except ValueError:
            eps = []
        d["user"] = {"watched": bool(d.pop("u_watched")), "watched_episodes": eps,
                     "last_played_at": d.pop("u_played")}
        d["in_drive"] = d["id"] in _live["by_disc"]
        d["files"] = files_by_disc.get(d["id"], [])
        d["confirmed"] = bool(d["confirmed"])
        if d["title_id"]:
            discs_by_title.setdefault(d["title_id"], []).append(d)
        else:
            d["guess"] = naming.guess_disc(d["label"])
            unidentified.append(d)

    seasons_by_title = {}
    for s in seasons:
        seasons_by_title.setdefault(s["title_id"], []).append(s)

    blank = {"in_list": 0, "to_watch": 0, "rating": None, "watched": 0, "watched_at": None}
    for t in titles:
        u = users.get(t["id"], blank)
        t["user"] = {k: u.get(k) for k in blank}
        for k in ("in_list", "to_watch", "watched"):
            t["user"][k] = bool(t["user"][k])
        t["seasons"] = seasons_by_title.get(t["id"], [])
        t["discs"] = discs_by_title.get(t["id"], [])
        t["files"] = files_by_title.get(t["id"], [])
    return {"titles": titles, "unidentified": unidentified,
            "drives": _live["drives"], "tmdb_ready": bool(tmdb.api_key())}


# ======================================================= obras e discos ==
_TITLE_COLS = ("title", "original_title", "year", "synopsis", "tmdb_id", "tmdb_rating",
               "poster_url", "backdrop_url", "genres", "runtime")


def _find_title(c, kind, tmdb_id=None, title=None):
    if tmdb_id:
        row = c.execute("SELECT id FROM titles WHERE kind = ? AND tmdb_id = ?", (kind, tmdb_id)).fetchone()
        if row:
            return row[0]
    if title:
        for tid, t in c.execute("SELECT id, title FROM titles WHERE kind = ?", (kind,)):
            if _norm(t) == _norm(title):
                return tid
    return None


def _save_seasons(c, title_id, seasons):
    for s in seasons or []:
        c.execute(
            "INSERT INTO seasons (title_id, season_number, name, synopsis, poster_url, episode_count, year) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(title_id, season_number) DO UPDATE SET "
            "name = excluded.name, synopsis = COALESCE(excluded.synopsis, synopsis), "
            "poster_url = COALESCE(excluded.poster_url, poster_url), episode_count = excluded.episode_count, "
            "year = excluded.year",
            (title_id, s["season_number"], s.get("name"), s.get("synopsis"), s.get("poster_url"),
             s.get("episode_count"), s.get("year")))


def upsert_title(c, kind, data):
    """Cria ou atualiza a obra; com tmdb_id, busca os detalhes completos."""
    if kind not in ("movie", "series"):
        raise LibError("Tipo inválido.")
    data = dict(data or {})
    if data.get("tmdb_id"):
        det = tmdb.details(data["tmdb_id"], kind)
        if "error" not in det:
            data = {**det, **{k: v for k, v in data.items() if v not in (None, "") and k not in det}}
    title = (data.get("title") or "").strip()
    if not title:
        raise LibError("Informe o título.")
    tid = _find_title(c, kind, data.get("tmdb_id"), title)
    vals = {k: data.get(k) for k in _TITLE_COLS}
    vals["title"] = title
    if tid:
        sets = [f"{k} = COALESCE(?, {k})" for k in vals]
        c.execute(f"UPDATE titles SET {', '.join(sets)} WHERE id = ?", (*vals.values(), tid))
    else:
        cols = ", ".join(vals) + ", kind, created_at"
        tid = c.execute(f"INSERT INTO titles ({cols}) VALUES ({', '.join('?' * (len(vals) + 2))})",
                        (*vals.values(), kind, db.now())).lastrowid
    if kind == "series":
        _save_seasons(c, tid, data.get("seasons"))
    return tid


def identify_disc(disc_id, payload):
    """Liga o disco a uma obra (nova, do TMDB, ou já existente no acervo)."""
    p = payload or {}
    kind = p.get("kind") or "movie"
    with db.tx() as c:
        if not c.execute("SELECT 1 FROM discs WHERE id = ?", (disc_id,)).fetchone():
            raise LibError("Disco não encontrado.")
        tid = p.get("title_id") or upsert_title(c, kind, p)
        kind = c.execute("SELECT kind FROM titles WHERE id = ?", (tid,)).fetchone()[0]
        season = _int(p.get("season_number")) if kind == "series" else None
        c.execute("UPDATE discs SET title_id = ?, season_number = ?, disc_number = ?, confirmed = 1, "
                  "note = COALESCE(?, note) WHERE id = ?",
                  (tid, season, _int(p.get("disc_number")), p.get("note") or None, disc_id))
        c.execute("UPDATE files SET title_id = ?, season_number = COALESCE(season_number, ?) WHERE disc_id = ?",
                  (tid, season, disc_id))
    return {"title_id": tid}


def update_disc(disc_id, payload):
    p = payload or {}
    with db.tx() as c:
        c.execute("UPDATE discs SET season_number = ?, disc_number = ?, episode_count = ?, first_episode = ?, "
                  "note = ? WHERE id = ?",
                  (_int(p.get("season_number")), _int(p.get("disc_number")), _int(p.get("episode_count")),
                   _int(p.get("first_episode")), (p.get("note") or "").strip() or None, disc_id))
        count = _int(p.get("episode_count"))
        if count:
            for r in c.execute("SELECT profile_id, watched_episodes FROM user_discs WHERE disc_id = ?",
                               (disc_id,)).fetchall():
                eps = [e for e in json.loads(r[1] or "[]") if e <= count]
                c.execute("UPDATE user_discs SET watched_episodes = ?, watched = ? WHERE profile_id = ? AND disc_id = ?",
                          (json.dumps(eps), 1 if set(range(1, count + 1)) <= set(eps) else 0, r[0], disc_id))


def unlink_disc(disc_id):
    """Volta o disco para 'não identificado' (a obra continua no acervo)."""
    with db.tx() as c:
        c.execute("UPDATE discs SET title_id = NULL, season_number = NULL, disc_number = NULL, confirmed = 0 "
                  "WHERE id = ?", (disc_id,))
        c.execute("UPDATE files SET title_id = NULL WHERE disc_id = ?", (disc_id,))
        _drop_orphans(c)


def delete_disc(disc_id):
    """Remove o disco do acervo (arquivos no HD não são apagados)."""
    with db.tx() as c:
        c.execute("DELETE FROM discs WHERE id = ?", (disc_id,))
        _drop_orphans(c)


def _drop_orphans(c):
    c.execute("DELETE FROM titles WHERE id NOT IN (SELECT title_id FROM discs WHERE title_id IS NOT NULL) "
              "AND id NOT IN (SELECT title_id FROM files WHERE title_id IS NOT NULL)")


def update_title(title_id, payload):
    """Edita a obra. Se ganhar um tmdb_id, puxa os dados; se o tmdb/nome já
    existir em outra obra do mesmo tipo, as duas são juntadas."""
    p = payload or {}
    with db.tx() as c:
        row = c.execute("SELECT * FROM titles WHERE id = ?", (title_id,)).fetchone()
        if not row:
            raise LibError("Obra não encontrada.")
        kind = row["kind"]
        data = dict(p)
        if p.get("tmdb_id") and p.get("tmdb_id") != row["tmdb_id"]:
            det = tmdb.details(p["tmdb_id"], kind)
            if "error" in det:
                raise LibError(det["error"])
            data = {**det, **{k: v for k, v in p.items() if v not in (None, "")}}
        other = _find_title(c, kind, data.get("tmdb_id"), data.get("title"))
        if other and other != title_id:
            _merge_titles(c, keep=other, drop=title_id)
            title_id = other
        sets, vals = [], []
        for k in _TITLE_COLS:
            if k in data:
                sets.append(f"{k} = ?")
                vals.append(data[k] if data[k] != "" else None)
        if sets:
            c.execute(f"UPDATE titles SET {', '.join(sets)} WHERE id = ?", (*vals, title_id))
        if kind == "series" and data.get("seasons"):
            _save_seasons(c, title_id, data["seasons"])
    return {"title_id": title_id}


def _merge_titles(c, keep, drop):
    c.execute("UPDATE discs SET title_id = ? WHERE title_id = ?", (keep, drop))
    c.execute("UPDATE files SET title_id = ? WHERE title_id = ?", (keep, drop))
    c.execute("UPDATE OR IGNORE seasons SET title_id = ? WHERE title_id = ?", (keep, drop))
    for r in c.execute("SELECT * FROM user_titles WHERE title_id = ?", (drop,)).fetchall():
        c.execute("INSERT OR IGNORE INTO user_titles (profile_id, title_id) VALUES (?, ?)", (r["profile_id"], keep))
        c.execute("UPDATE user_titles SET in_list = MAX(in_list, ?), to_watch = MAX(to_watch, ?), "
                  "watched = MAX(watched, ?), rating = COALESCE(rating, ?) WHERE profile_id = ? AND title_id = ?",
                  (r["in_list"], r["to_watch"], r["watched"], r["rating"], r["profile_id"], keep))
    c.execute("DELETE FROM titles WHERE id = ?", (drop,))


def merge_titles(keep, drop):
    with db.tx() as c:
        kinds = {r[0] for r in c.execute("SELECT kind FROM titles WHERE id IN (?, ?)", (keep, drop))}
        if len(kinds) != 1:
            raise LibError("Só dá para juntar obras do mesmo tipo.")
        _merge_titles(c, keep, drop)


def update_season(title_id, season_number, payload):
    p = payload or {}
    with db.tx() as c:
        _save_seasons(c, title_id, [{"season_number": int(season_number), "name": p.get("name"),
                                     "synopsis": p.get("synopsis"), "poster_url": p.get("poster_url"),
                                     "episode_count": _int(p.get("episode_count"))}])


# ============================================================ por perfil ==
def set_title_flags(pid, title_id, **flags):
    allowed = {"in_list", "to_watch", "watched", "rating"}
    with db.tx() as c:
        c.execute("INSERT OR IGNORE INTO user_titles (profile_id, title_id) VALUES (?, ?)", (pid, title_id))
        for k, v in flags.items():
            if k not in allowed:
                continue
            if k == "rating":
                v = None if v in (None, "", 0) else max(0.5, min(5.0, float(v)))
            else:
                v = 1 if v else 0
            c.execute(f"UPDATE user_titles SET {k} = ?, updated_at = ? WHERE profile_id = ? AND title_id = ?",
                      (v, db.now(), pid, title_id))
            if k == "watched":
                c.execute("UPDATE user_titles SET watched_at = ?, to_watch = CASE WHEN ? THEN 0 ELSE to_watch END "
                          "WHERE profile_id = ? AND title_id = ?", (db.now() if v else None, v, pid, title_id))
                # filme assistido: discos e arquivos acompanham
                kind = c.execute("SELECT kind FROM titles WHERE id = ?", (title_id,)).fetchone()
                if kind and kind[0] == "movie":
                    for (did,) in c.execute("SELECT id FROM discs WHERE title_id = ?", (title_id,)).fetchall():
                        _set_disc_watched(c, pid, did, bool(v))


def _ud(c, pid, did):
    c.execute("INSERT OR IGNORE INTO user_discs (profile_id, disc_id) VALUES (?, ?)", (pid, did))
    r = c.execute("SELECT watched, watched_episodes FROM user_discs WHERE profile_id = ? AND disc_id = ?",
                  (pid, did)).fetchone()
    return r[0], set(json.loads(r[1] or "[]"))


def _set_disc_watched(c, pid, did, watched):
    _ud(c, pid, did)
    count = c.execute("SELECT episode_count FROM discs WHERE id = ?", (did,)).fetchone()[0]
    eps = list(range(1, count + 1)) if (watched and count) else []
    c.execute("UPDATE user_discs SET watched = ?, watched_episodes = ? WHERE profile_id = ? AND disc_id = ?",
              (1 if watched else 0, json.dumps(eps), pid, did))


def _sync_series_watched(c, pid, did):
    """Série vira 'assistida' quando todos os discos dela estão assistidos."""
    row = c.execute("SELECT t.id, t.kind FROM discs d JOIN titles t ON t.id = d.title_id WHERE d.id = ?",
                    (did,)).fetchone()
    if not row or row[1] != "series":
        return
    tid = row[0]
    total = c.execute("SELECT COUNT(*) FROM discs WHERE title_id = ?", (tid,)).fetchone()[0]
    done = c.execute("SELECT COUNT(*) FROM discs d JOIN user_discs u ON u.disc_id = d.id "
                     "WHERE d.title_id = ? AND u.profile_id = ? AND u.watched = 1", (tid, pid)).fetchone()[0]
    c.execute("INSERT OR IGNORE INTO user_titles (profile_id, title_id) VALUES (?, ?)", (pid, tid))
    all_done = 1 if total and done == total else 0
    c.execute("UPDATE user_titles SET watched = ?, watched_at = CASE WHEN ? THEN COALESCE(watched_at, ?) END "
              "WHERE profile_id = ? AND title_id = ?", (all_done, all_done, db.now(), pid, tid))


def set_disc_watched(pid, did, watched):
    with db.tx() as c:
        _set_disc_watched(c, pid, did, bool(watched))
        _sync_series_watched(c, pid, did)


def toggle_episode(pid, did, episode):
    with db.tx() as c:
        _, eps = _ud(c, pid, did)
        eps ^= {int(episode)}
        count = c.execute("SELECT episode_count FROM discs WHERE id = ?", (did,)).fetchone()[0]
        watched = 1 if count and set(range(1, count + 1)) <= eps else 0
        c.execute("UPDATE user_discs SET watched_episodes = ?, watched = ? WHERE profile_id = ? AND disc_id = ?",
                  (json.dumps(sorted(eps)), watched, pid, did))
        _sync_series_watched(c, pid, did)


def mark_disc_played(pid, did):
    with db.tx() as c:
        _ud(c, pid, did)
        c.execute("UPDATE user_discs SET last_played_at = ? WHERE profile_id = ? AND disc_id = ?",
                  (db.now(), pid, did))


def save_progress(pid, file_id, position, duration):
    """Chamado pelo player. Passou de 92%: arquivo concluído (e episódio/filme marcado)."""
    position = float(position or 0)
    duration = float(duration or 0) or None
    finished = 1 if duration and position >= duration * 0.92 else 0
    with db.tx() as c:
        f = c.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
        if not f:
            return
        c.execute("INSERT INTO progress (profile_id, file_id, position_s, duration_s, finished, updated_at) "
                  "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(profile_id, file_id) DO UPDATE SET "
                  "position_s = excluded.position_s, duration_s = COALESCE(excluded.duration_s, duration_s), "
                  "finished = MAX(finished, excluded.finished), updated_at = excluded.updated_at",
                  (pid, file_id, 0 if finished else position, duration, finished, db.now()))
        if f["disc_id"]:
            c.execute("INSERT OR IGNORE INTO user_discs (profile_id, disc_id) VALUES (?, ?)", (pid, f["disc_id"]))
            c.execute("UPDATE user_discs SET last_played_at = ? WHERE profile_id = ? AND disc_id = ?",
                      (db.now(), pid, f["disc_id"]))
        if not finished:
            return
        if f["disc_id"] and f["episode"]:
            _, eps = _ud(c, pid, f["disc_id"])
            if f["episode"] not in eps:
                eps.add(f["episode"])
                count = c.execute("SELECT episode_count FROM discs WHERE id = ?", (f["disc_id"],)).fetchone()[0]
                c.execute("UPDATE user_discs SET watched_episodes = ?, watched = ? WHERE profile_id = ? AND disc_id = ?",
                          (json.dumps(sorted(eps)), 1 if count and set(range(1, count + 1)) <= eps else 0,
                           pid, f["disc_id"]))
                _sync_series_watched(c, pid, f["disc_id"])
        elif f["title_id"]:
            kind = c.execute("SELECT kind FROM titles WHERE id = ?", (f["title_id"],)).fetchone()
            if kind and kind[0] == "movie":
                c.execute("INSERT OR IGNORE INTO user_titles (profile_id, title_id) VALUES (?, ?)",
                          (pid, f["title_id"]))
                c.execute("UPDATE user_titles SET watched = 1, to_watch = 0, watched_at = ? "
                          "WHERE profile_id = ? AND title_id = ?", (db.now(), pid, f["title_id"]))


def get_progress(pid, file_id):
    with db.tx() as c:
        r = c.execute("SELECT position_s FROM progress WHERE profile_id = ? AND file_id = ? AND finished = 0",
                      (pid, file_id)).fetchone()
        return r[0] if r else 0


def get_file(file_id):
    with db.tx() as c:
        r = c.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
        return dict(r) if r else None


def get_disc(disc_id):
    with db.tx() as c:
        r = c.execute("SELECT * FROM discs WHERE id = ?", (disc_id,)).fetchone()
        return dict(r) if r else None


# ========================================================= enriquecimento ==
_enrich_lock = threading.Lock()


def enrich_missing():
    """Em segundo plano: completa capa de fundo/gêneros/temporadas pelo TMDB.
    Filmes antigos sem tmdb_id só são ligados quando o título bate exatamente."""
    if not tmdb.api_key() or not _enrich_lock.acquire(blocking=False):
        return
    try:
        with db.tx() as c:
            todo = db.rows(c.execute("SELECT id, kind, title, tmdb_id FROM titles WHERE backdrop_url IS NULL"))
        for t in todo:
            tmdb_id = t["tmdb_id"]
            if not tmdb_id:
                res = tmdb.search(t["title"], t["kind"])
                exact = [r for r in res.get("results", [])
                         if _norm(r["title"]) == _norm(t["title"]) or _norm(r["original_title"]) == _norm(t["title"])]
                if len(exact) < 1:
                    continue
                tmdb_id = exact[0]["tmdb_id"]
            det = tmdb.details(tmdb_id, t["kind"])
            if "error" in det:
                continue
            with db.tx() as c:
                if c.execute("SELECT id FROM titles WHERE kind = ? AND tmdb_id = ? AND id != ?",
                             (t["kind"], tmdb_id, t["id"])).fetchone():
                    continue
                c.execute("UPDATE titles SET tmdb_id = ?, backdrop_url = ?, genres = COALESCE(genres, ?), "
                          "runtime = COALESCE(runtime, ?), year = COALESCE(year, ?), "
                          "original_title = COALESCE(original_title, ?), synopsis = COALESCE(synopsis, ?), "
                          "poster_url = COALESCE(poster_url, ?), tmdb_rating = COALESCE(tmdb_rating, ?) WHERE id = ?",
                          (tmdb_id, det.get("backdrop_url") or "", det.get("genres"), det.get("runtime"),
                           det.get("year"), det.get("original_title"), det.get("synopsis"), det.get("poster_url"),
                           det.get("tmdb_rating"), t["id"]))
                if t["kind"] == "series":
                    _save_seasons(c, t["id"], det.get("seasons"))
    finally:
        _enrich_lock.release()


def _int(v):
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


# ============================================================ extrações ==
def register_dump(disc_id, files, as_episodes=False):
    """Coloca no acervo os arquivos gerados pela extração (só o banco; nada é apagado do HD)."""
    if not disc_id or not files:
        return
    with db.tx() as c:
        d = c.execute("SELECT title_id, season_number, episode_count FROM discs WHERE id = ?", (disc_id,)).fetchone()
        if not d:
            return
        vids = sorted([f for f in files if f["kind"] == "video"], key=lambda f: (f.get("title_id") is None, f.get("title_id"), f["path"]))
        numbered = as_episodes and len(vids) > 1
        for i, f in enumerate(vids):
            c.execute("DELETE FROM files WHERE path = ?", (f["path"],))
            c.execute("INSERT INTO files (path, kind, source, disc_id, title_id, season_number, episode, name, duration_s, "
                      "size_bytes, added_at) VALUES (?, 'video', 'dump', ?, ?, ?, ?, ?, ?, ?, ?)",
                      (f["path"], disc_id, d["title_id"], d["season_number"], (i + 1) if numbered else None,
                       f.get("name"), f.get("duration_s"), f.get("size_bytes"), db.now()))
        for f in files:
            if f["kind"] in ("iso", "folder"):
                c.execute("DELETE FROM files WHERE path = ?", (f["path"],))
                c.execute("INSERT INTO files (path, kind, source, disc_id, title_id, name, size_bytes, added_at) "
                          "VALUES (?, ?, 'dump', ?, ?, ?, ?, ?)",
                          (f["path"], f["kind"], disc_id, d["title_id"], f.get("name"), f.get("size_bytes"), db.now()))
        if numbered and not d["episode_count"]:
            c.execute("UPDATE discs SET episode_count = ? WHERE id = ?", (len(vids), disc_id))


def register_authored(title_id, outputs, name=None):
    """Discos criados no PhysicFlix entram no acervo ligados à obra escolhida (se houver)."""
    if not outputs:
        return
    with db.tx() as c:
        if title_id and not c.execute("SELECT 1 FROM titles WHERE id = ?", (title_id,)).fetchone():
            title_id = None
        for o in outputs:
            kind = "iso" if o.get("kind") == "iso" else "folder"
            c.execute("DELETE FROM files WHERE path = ?", (o["path"],))
            c.execute("INSERT INTO files (path, kind, source, title_id, name, size_bytes, added_at) "
                      "VALUES (?, ?, 'authored', ?, ?, ?, ?)",
                      (o["path"], kind, title_id, name or os.path.basename(o["path"]), o.get("size"), db.now()))


def remove_file(file_id):
    """Tira um arquivo do acervo (o arquivo continua no HD)."""
    with db.tx() as c:
        c.execute("DELETE FROM files WHERE id = ?", (file_id,))
