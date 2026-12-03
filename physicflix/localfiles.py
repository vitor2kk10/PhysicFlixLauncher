"""localfiles.py — Filmes e séries em pastas do computador.

Varre a pasta filmes/ (na raiz do app) e as pastas extras configuradas.
Cada vídeo vira um arquivo do acervo ligado a uma obra:
  * "Matrix (1999).mkv"            -> filme Matrix (1999)
  * "Dark S01E03.mkv"              -> série Dark, temporada 1, episódio 3
  * pasta com VIDEO_TS ou BDMV     -> cópia de disco (abre com menus no VLC)
  * .iso                           -> imagem de disco
A obra é ligada ao TMDB só quando o nome bate com segurança; senão fica com
o nome do arquivo e pode ser corrigida em "Editar informações".
"""

import os
import re
import threading

from . import config, db, naming, tmdb

VIDEO_EXT = {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".wmv", ".ts", ".m2ts", ".mpg", ".mpeg", ".webm", ".iso"}
SKIP_DIRS = {"sample", "samples", "extras", "featurettes", "$recycle.bin", "system volume information"}
MIN_SIZE = 40 * 1024 * 1024  # ignora trailers/amostras pequenos

_lock = threading.Lock()
_status = {"running": False, "found": 0, "added": 0, "removed": 0, "message": ""}


def roots():
    out = [config.DEFAULT_MOVIES_DIR] + list(config.get("movie_folders") or [])
    return [r for r in dict.fromkeys(os.path.normpath(r) for r in out if r)]


def status():
    return dict(_status)


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").casefold()).strip()


def _walk(root):
    """Gera (caminho, tipo) para vídeos e pastas de disco."""
    for cur, dirs, files in os.walk(root):
        names = {d.upper() for d in dirs}
        if "VIDEO_TS" in names or "BDMV" in names:
            yield cur, "folder"
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d.casefold() not in SKIP_DIRS and not d.startswith(".")]
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext not in VIDEO_EXT:
                continue
            path = os.path.join(cur, f)
            try:
                if ext != ".iso" and os.path.getsize(path) < MIN_SIZE:
                    continue
            except OSError:
                continue
            yield path, "iso" if ext == ".iso" else "video"


def _guess(path, kind, root):
    """Usa o nome do arquivo; se não tiver ano/episódio, tenta o da pasta-mãe."""
    name = os.path.basename(path)
    g = naming.parse_filename(name if kind != "folder" else name + ".mkv")
    parent = os.path.basename(os.path.dirname(path))
    if os.path.dirname(path) != root and parent:
        pg = naming.parse_filename(parent + ".mkv")
        if g["season"] is None and pg["season"] is not None:
            g["season"] = pg["season"]
        if not g["year"] and pg["year"] and g["season"] is None:
            g = {**g, "title": pg["title"], "year": pg["year"]}
        if g["episode"] is not None and (len(g["title"]) < 3 or re.fullmatch(r"(?i)(ep|episodio|episode)?\s*\d*", g["title"])):
            g["title"] = pg["title"]
        # pasta "Série/Temporada 1/arquivo": sobe mais um nível para o nome
        if g["episode"] is not None and re.match(r"(?i)^(temporada|season|s)\s*\d+$", parent.strip()):
            gp = os.path.basename(os.path.dirname(os.path.dirname(path)))
            if gp and os.path.dirname(os.path.dirname(path)) != os.path.dirname(root):
                g["title"] = naming.parse_filename(gp + ".mkv")["title"]
    return g


def _match_tmdb(title, year, kind):
    if not tmdb.api_key():
        return None
    res = tmdb.search(title, kind, 1, year)
    results = res.get("results") or []
    if not results and year:
        results = tmdb.search(title, kind).get("results") or []
    key = _norm(title)
    for r in results[:5]:
        if key in (_norm(r["title"]), _norm(r["original_title"])):
            if not year or not r["year"] or abs(int(r["year"]) - int(year)) <= 1:
                return r
    if len(results) == 1 and year and results[0]["year"] == year:
        return results[0]
    return None


def scan(progress=None):
    """Varre todas as pastas. Devolve um resumo."""
    if not _lock.acquire(blocking=False):
        return {"ok": False, "error": "Já existe uma varredura em andamento."}
    from .library import upsert_title  # evita import circular
    try:
        _status.update(running=True, found=0, added=0, removed=0, message="Procurando vídeos…")
        seen = set()
        cache = {}
        with db.tx() as c:
            rows = c.execute("SELECT id, path, library_root FROM files WHERE source = 'local'").fetchall()
            known = {r["path"]: r["id"] for r in rows}
            root_of = {r["path"]: r["library_root"] for r in rows}
        offline = set()
        for root in roots():
            if not os.path.isdir(root):
                offline.add(root)  # HD desligado ou PC da rede fora do ar: não some nada do acervo
                continue
            for path, kind in _walk(root):
                seen.add(path)
                _status["found"] += 1
                if path in known:
                    continue
                g = _guess(path, kind, root)
                tkind = "series" if g["episode"] is not None else "movie"
                ck = (tkind, _norm(g["title"]), g["year"] if tkind == "movie" else None)
                _status["message"] = f"Identificando {g['title']}…"
                if ck not in cache:
                    match = _match_tmdb(g["title"], g["year"], tkind)
                    data = dict(match) if match else {"title": g["title"], "year": g["year"]}
                    with db.tx() as c:
                        cache[ck] = upsert_title(c, tkind, data)
                tid = cache[ck]
                try:
                    size = os.path.getsize(path) if kind != "folder" else None
                except OSError:
                    size = None
                with db.tx() as c:
                    c.execute(
                        "INSERT OR IGNORE INTO files (path, kind, source, title_id, season_number, episode, name, "
                        "size_bytes, library_root, guessed_title, guessed_year, added_at) "
                        "VALUES (?, ?, 'local', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (path, kind, tid, g["season"] if tkind == "series" else None, g["episode"],
                         os.path.basename(path), size, root, g["title"], g["year"], db.now()))
                _status["added"] += 1
        # arquivos que sumiram das pastas configuradas saem do acervo
        def reachable(p):
            r = root_of.get(p)
            if r in offline:
                return False
            return not r or os.path.isdir(r)
        gone = [fid for p, fid in known.items() if p not in seen and reachable(p) and not os.path.exists(p)]
        with db.tx() as c:
            for fid in gone:
                c.execute("DELETE FROM files WHERE id = ?", (fid,))
            c.execute("DELETE FROM titles WHERE id NOT IN (SELECT title_id FROM discs WHERE title_id IS NOT NULL) "
                      "AND id NOT IN (SELECT title_id FROM files WHERE title_id IS NOT NULL)")
        _status.update(removed=len(gone), message="Concluído.")
        return {"ok": True, **{k: _status[k] for k in ("found", "added", "removed")}}
    finally:
        _status["running"] = False
        _lock.release()


def reassign_file(file_id, title_id, season=None, episode=None):
    with db.tx() as c:
        c.execute("UPDATE files SET title_id = ?, season_number = ?, episode = ? WHERE id = ?",
                  (title_id, season, episode, file_id))
        c.execute("DELETE FROM titles WHERE id NOT IN (SELECT title_id FROM discs WHERE title_id IS NOT NULL) "
                  "AND id NOT IN (SELECT title_id FROM files WHERE title_id IS NOT NULL)")
