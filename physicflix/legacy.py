"""legacy.py — Importa o acervo.db da versão antiga (ACERVO/PhysicFlix 1).

O arquivo original nunca é alterado: ele é copiado para data/legacy/ e a
leitura é feita nessa cópia, em modo somente leitura.

Os dados pessoais antigos (assistido, episódios, minha lista, tocado em)
ficam guardados em meta.legacy_userdata e são entregues ao primeiro perfil
criado (ou a um perfil escolhido depois, em Configurações).
"""

import json
import os
import shutil
import sqlite3

from . import config, db


def find_legacy_db():
    for path in config.legacy_candidates():
        if path and os.path.isfile(path):
            return path
    return None


def _ro(path):
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _cols(conn, table):
    try:
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    except sqlite3.DatabaseError:
        return set()


def import_legacy(src_path, target_db=None) -> dict:
    """Copia e importa. Devolve um resumo do que entrou."""
    if not src_path or not os.path.isfile(src_path):
        return {"ok": False, "error": "acervo.db antigo não encontrado."}
    backup_dir = os.path.join(config.DATA_DIR, "legacy")
    os.makedirs(backup_dir, exist_ok=True)
    copy = os.path.join(backup_dir, "acervo_original.db")
    shutil.copy2(src_path, copy)

    old = _ro(copy)
    stats = {"titles": 0, "series": 0, "discs": 0, "files": 0}
    userdata = {"titles": {}, "discs": {}}
    try:
        dcols = _cols(old, "dvds")
        if not dcols:
            return {"ok": False, "error": "Esse arquivo não parece ser um acervo da versão antiga."}
        with db.tx(target_db) as c:
            series_map = {}
            if _cols(old, "series"):
                for s in old.execute("SELECT * FROM series"):
                    s = dict(s)
                    row = None
                    if s.get("tmdb_id"):
                        row = c.execute("SELECT id FROM titles WHERE kind='series' AND tmdb_id=?",
                                        (s["tmdb_id"],)).fetchone()
                    if row is None:
                        row = c.execute("SELECT id FROM titles WHERE kind='series' AND lower(title)=lower(?)",
                                        (s["title"],)).fetchone()
                    if row:
                        tid = row[0]
                    else:
                        tid = c.execute(
                            "INSERT INTO titles (kind, title, synopsis, tmdb_id, tmdb_rating, poster_url, created_at) "
                            "VALUES ('series', ?, ?, ?, ?, ?, ?)",
                            (s["title"], s.get("synopsis"), s.get("tmdb_id"), s.get("rating"),
                             s.get("poster_url"), db.now())).lastrowid
                        stats["series"] += 1
                    series_map[s["id"]] = tid
                    if s.get("in_list"):
                        userdata["titles"].setdefault(str(tid), {})["in_list"] = 1
            if _cols(old, "seasons"):
                for se in old.execute("SELECT * FROM seasons"):
                    tid = series_map.get(se["series_id"])
                    if tid:
                        c.execute("INSERT OR IGNORE INTO seasons (title_id, season_number, poster_url, synopsis) "
                                  "VALUES (?, ?, ?, ?)", (tid, se["season_number"], se["poster_url"], se["synopsis"]))

            disc_map = {}
            for d in old.execute("SELECT * FROM dvds ORDER BY id"):
                d = dict(d)
                label = d["label"]
                if c.execute("SELECT 1 FROM discs WHERE label=? AND serial IS NULL", (label,)).fetchone():
                    continue
                title_id = None
                if d.get("series_id"):
                    title_id = series_map.get(d["series_id"])
                elif d.get("confirmed"):
                    row = c.execute("SELECT id FROM titles WHERE kind='movie' AND lower(title)=lower(?)",
                                    (d["title"],)).fetchone()
                    if row:
                        title_id = row[0]
                    else:
                        title_id = c.execute(
                            "INSERT INTO titles (kind, title, synopsis, tmdb_rating, poster_url, created_at) "
                            "VALUES ('movie', ?, ?, ?, ?, ?)",
                            (d["title"], d.get("synopsis"), d.get("rating"), d.get("poster_url"),
                             d.get("added_at") or db.now())).lastrowid
                        stats["titles"] += 1
                    if d.get("in_list"):
                        userdata["titles"].setdefault(str(title_id), {})["in_list"] = 1
                    if d.get("watched"):
                        userdata["titles"].setdefault(str(title_id), {})["watched"] = 1
                did = c.execute(
                    "INSERT INTO discs (label, disc_type, guessed_title, title_id, season_number, disc_number, "
                    "episode_count, drive, confirmed, added_at) VALUES (?, 'dvd', ?, ?, ?, ?, ?, ?, ?, ?)",
                    (label, d["title"], title_id, d.get("season_number"), d.get("disc_number"),
                     d.get("episode_count"), d.get("drive"), 1 if d.get("confirmed") else 0,
                     d.get("added_at") or db.now())).lastrowid
                disc_map[label] = did
                stats["discs"] += 1
                eps = d.get("watched_episodes") or "[]"
                if d.get("watched") or eps not in ("[]", "") or d.get("last_played_at"):
                    userdata["discs"][str(did)] = {"watched": 1 if d.get("watched") else 0,
                                                   "watched_episodes": eps,
                                                   "last_played_at": d.get("last_played_at")}

            if _cols(old, "disc_files"):
                for f in old.execute("SELECT * FROM disc_files"):
                    did = disc_map.get(f["label"])
                    if not did:
                        continue
                    kind = "folder" if f["kind"] in ("folder", "authored") else "video"
                    source = "authored" if f["kind"] == "authored" else "dump"
                    tid = c.execute("SELECT title_id FROM discs WHERE id=?", (did,)).fetchone()[0]
                    c.execute(
                        "INSERT OR IGNORE INTO files (path, kind, source, disc_id, title_id, episode, name, "
                        "duration_s, size_bytes, added_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (f["path"], kind, source, did, tid, f["episode"], f["title"], f["duration_s"],
                         f["size_bytes"], f["added_at"]))
                    stats["files"] += 1

            db.meta_set(c, "legacy_imported_from", src_path)
            if userdata["titles"] or userdata["discs"]:
                db.meta_set(c, "legacy_userdata", json.dumps(userdata))
    finally:
        old.close()
    return {"ok": True, **stats}


def pending_userdata(c):
    raw = db.meta_get(c, "legacy_userdata")
    return json.loads(raw) if raw else None


def claim_userdata(c, profile_id) -> bool:
    """Entrega o histórico antigo para um perfil (só uma vez)."""
    data = pending_userdata(c)
    if not data:
        return False
    for tid, vals in data.get("titles", {}).items():
        c.execute("INSERT OR IGNORE INTO user_titles (profile_id, title_id) VALUES (?, ?)", (profile_id, int(tid)))
        c.execute("UPDATE user_titles SET in_list = MAX(in_list, ?), watched = MAX(watched, ?), updated_at = ? "
                  "WHERE profile_id = ? AND title_id = ?",
                  (vals.get("in_list", 0), vals.get("watched", 0), db.now(), profile_id, int(tid)))
    for did, vals in data.get("discs", {}).items():
        c.execute("INSERT OR REPLACE INTO user_discs (profile_id, disc_id, watched, watched_episodes, last_played_at) "
                  "VALUES (?, ?, ?, ?, ?)",
                  (profile_id, int(did), vals.get("watched", 0), vals.get("watched_episodes") or "[]",
                   vals.get("last_played_at")))
    db.meta_set(c, "legacy_userdata", None)
    c.execute("DELETE FROM meta WHERE key = 'legacy_userdata'")
    return True


def auto_import():
    """Na primeira abertura (banco vazio), importa o acervo antigo se existir."""
    with db.tx() as c:
        if db.meta_get(c, "legacy_checked"):
            return None
        db.meta_set(c, "legacy_checked", "1")
        has_data = c.execute("SELECT COUNT(*) FROM discs").fetchone()[0]
    if has_data:
        return None
    src = find_legacy_db()
    return import_legacy(src) if src else None
