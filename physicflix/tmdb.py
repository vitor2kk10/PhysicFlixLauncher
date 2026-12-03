"""tmdb.py — Busca de informações no TMDB (The Movie Database), em pt-BR.

Chave gratuita (API Key v3): themoviedb.org > Configurações > API.
Fica em data/config.json, chave "tmdb_api_key" (ou variável TMDB_API_KEY).
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from . import config

IMG = "https://image.tmdb.org/t/p/"
_cache = {}


def api_key():
    return os.environ.get("TMDB_API_KEY") or config.get("tmdb_api_key") or None


def _img(path, size="w500"):
    return f"{IMG}{size}{path}" if path else None


def _round(v):
    return round(v, 1) if isinstance(v, (int, float)) else None


def _get(path, params=None):
    key = api_key()
    if not key:
        return {"error": "Configure a chave do TMDB em Configurações."}
    query = urllib.parse.urlencode({"api_key": key, "language": "pt-BR", **(params or {})})
    url = f"https://api.themoviedb.org/3/{path}?{query}"
    if url in _cache:
        return _cache[url]
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PhysicFlix/2"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"error": f"Falha ao consultar o TMDB: {e}"}
    if len(_cache) > 300:
        _cache.clear()
    _cache[url] = data
    return data


def _item(it, kind):
    tv = kind == "series"
    title = it.get("name" if tv else "title")
    orig = it.get("original_name" if tv else "original_title")
    return {
        "tmdb_id": it.get("id"),
        "kind": kind,
        "title": title,
        "original_title": orig if orig and orig != title else None,
        "year": (it.get("first_air_date" if tv else "release_date") or "")[:4],
        "synopsis": it.get("overview") or None,
        "tmdb_rating": _round(it.get("vote_average")),
        "poster_url": _img(it.get("poster_path")),
        "backdrop_url": _img(it.get("backdrop_path"), "w1280"),
    }


def search(query, kind="movie", page=1, year=None):
    if not (query or "").strip():
        return {"error": "Digite um título para buscar."}
    params = {"query": query.strip(), "page": page or 1, "include_adult": "false"}
    if year:
        params["year" if kind == "movie" else "first_air_date_year"] = year
    data = _get(f"search/{'tv' if kind == 'series' else 'movie'}", params)
    if "error" in data:
        return data
    return {"results": [_item(i, kind) for i in data.get("results", [])],
            "page": data.get("page", 1), "total_pages": data.get("total_pages", 1)}


def details(tmdb_id, kind="movie"):
    """Detalhes completos; para séries inclui a lista de temporadas."""
    path = f"{'tv' if kind == 'series' else 'movie'}/{int(tmdb_id)}"
    data = _get(path)
    if "error" in data:
        return data
    out = _item(data, kind)
    out["genres"] = ", ".join(g["name"] for g in data.get("genres", []))
    if kind == "series":
        out["runtime"] = (data.get("episode_run_time") or [None])[0]
        out["seasons"] = [{
            "season_number": s.get("season_number"),
            "name": s.get("name") or f"Temporada {s.get('season_number')}",
            "synopsis": s.get("overview") or None,
            "poster_url": _img(s.get("poster_path")),
            "episode_count": s.get("episode_count"),
            "year": (s.get("air_date") or "")[:4],
        } for s in data.get("seasons", []) if s.get("season_number") is not None]
    else:
        out["runtime"] = data.get("runtime")
    return out


def season_episodes(tmdb_id, season_number):
    data = _get(f"tv/{int(tmdb_id)}/season/{int(season_number)}")
    if "error" in data:
        return data
    return {"episodes": [{
        "episode_number": e.get("episode_number"), "name": e.get("name"),
        "synopsis": e.get("overview"), "still_url": _img(e.get("still_path"), "w300"),
        "runtime": e.get("runtime"),
    } for e in data.get("episodes", [])]}


def test_key(key):
    """Confere uma chave antes de salvar. -> {"ok": bool, "error": str}."""
    key = (key or "").strip().strip('"')
    if not key:
        return {"ok": False, "error": "Cole a chave da API."}
    if key.startswith("eyJ"):
        return {"ok": False, "error": "Esse é o “Token de leitura da API”. Use a “Chave da API” (a mais curta, com 32 letras e números)."}
    url = "https://api.themoviedb.org/3/configuration?" + urllib.parse.urlencode({"api_key": key})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PhysicFlix/2"})
        with urllib.request.urlopen(req, timeout=10):
            return {"ok": True}
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return {"ok": False, "error": "O TMDB recusou essa chave. Confira se copiou a “Chave da API” inteira."}
        return {"ok": False, "error": f"O TMDB respondeu com erro {e.code}. Tente de novo em instantes."}
    except OSError:
        return {"ok": False, "error": "Sem conexão com o TMDB agora (internet?). A chave pode ser salva assim mesmo."}
