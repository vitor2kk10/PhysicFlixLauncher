"""author/creator.py — Orquestra o criador de mídia: prévia, estimativa e gravação em segundo plano."""

import base64
import hashlib
import io
import os
import shutil
import threading
import time
import urllib.request

from PIL import Image

from .. import config, tools
from . import bluray, dvd, templates
from .common import CAPACITY, AuthorError, Cancelled, Job, chapter_times, grab_frame, probe

_lock = threading.Lock()
_job = None
_probe_cache = {}


def cache_dir():
    d = os.path.join(config.DATA_DIR, "cache", "author")
    os.makedirs(d, exist_ok=True)
    return d


def default_out_dir():
    return config.get("author_dir") or os.path.join(os.path.expanduser("~"), "Videos", "PhysicFlix", "Criados")


def tool_status():
    iso_name, iso_path = dvd.iso_tool()
    st = {
        "ffmpeg": tools.ffmpeg(), "ffprobe": tools.ffprobe(),
        "dvdauthor": tools.find("dvdauthor"), "spumux": tools.find("spumux"),
        "iso": iso_path, "iso_name": iso_name,
        "tsmuxer": tools.find("tsMuxeR") or tools.find("tsmuxer"),
    }
    st["dvd_ready"] = bool(st["ffmpeg"] and st["ffprobe"] and st["dvdauthor"] and st["spumux"])
    st["bd_ready"] = bool(st["ffmpeg"] and st["ffprobe"] and st["tsmuxer"])
    return st


def info():
    return {"tools": tool_status(), "out_dir": default_out_dir(), "job": status(),
            "templates": [{"key": k, "name": t["name"]} for k, t in templates.TEMPLATES.items()],
            "capacity": CAPACITY}


# ----------------------------------------------------------------------
# sondagem / estimativa
# ----------------------------------------------------------------------
def probe_cached(path):
    try:
        st = os.stat(path)
    except OSError:
        raise AuthorError(f"Arquivo não encontrado: {path}")
    key = (path, st.st_mtime, st.st_size)
    if key not in _probe_cache:
        _probe_cache[key] = probe(path)
    return _probe_cache[key]


def describe(path):
    i = probe_cached(path)
    v = i["video"]
    return {
        "path": path, "name": os.path.splitext(os.path.basename(path))[0], "duration": i["duration"], "size": i["size"],
        "video": {"codec": v["codec"], "width": v["width"], "height": v["height"], "fps": v["fps"], "aspect": v["aspect"]},
        "audio": [{"n": a["n"], "codec": a["codec"], "lang": a["lang"], "title": a["title"], "channels": a["channels"]} for a in i["audio"]],
        "subtitle": [{"n": s["n"], "codec": s["codec"], "lang": s["lang"], "title": s["title"], "image": s["image"]} for s in i["subtitle"]],
        "chapters": len(i["chapters"]),
    }


def normalize(proj):
    p = dict(proj or {})
    p["format"] = "bluray" if p.get("format") == "bluray" else "dvd"
    if p["format"] == "dvd":
        p["disc_size"] = p.get("disc_size") if p.get("disc_size") in ("dvd5", "dvd9") else "dvd5"
    else:
        p["disc_size"] = p.get("disc_size") if p.get("disc_size") in ("bd25", "bd50") else "bd25"
    p["standard"] = "pal" if p.get("standard") == "pal" else "ntsc"
    p["aspect"] = "4:3" if p.get("aspect") == "4:3" else "16:9"
    p["template"] = p.get("template") if p.get("template") in templates.TEMPLATES else "aurora"
    p["menu"] = dict({"enabled": True, "scenes": True, "motion": False, "motion_seconds": 20}, **(p.get("menu") or {}))
    vids = []
    for v in p.get("videos") or []:
        if not v.get("path"):
            continue
        v = dict(v)
        v["audio_sel"] = [int(a) for a in (v.get("audio_sel") if v.get("audio_sel") is not None else [0])]
        bs = v.get("burn_sub")
        v["burn_sub"] = int(bs) if bs not in (None, "", -1, "-1") else None
        v["chapters"] = "interval" if v.get("chapters") == "interval" else "source"
        try:
            v["interval"] = max(1, int(v.get("interval") or 5))
        except (TypeError, ValueError):
            v["interval"] = 5
        vids.append(v)
    p["videos"] = vids
    return p


def estimate(proj):
    p = normalize(proj)
    if not p["videos"]:
        return {"total_s": 0, "fits": True, "quality": "", "video_kbps": 0, "pages": 1}
    infos = [probe_cached(v["path"]) for v in p["videos"]]
    b = (bluray.budget if p["format"] == "bluray" else dvd.budget)(p, infos)
    b["pages"] = len(_pages(p, infos, thumbs=False)) if p["format"] == "dvd" and p["menu"]["enabled"] else 0
    b["chapters"] = [len(chapter_times(i, v["chapters"], v["interval"])) for v, i in zip(p["videos"], infos)]
    return b


# ----------------------------------------------------------------------
# prévia dos menus
# ----------------------------------------------------------------------
def _thumb(path, t, width=480):
    h = hashlib.sha1(f"{path}|{os.path.getmtime(path)}|{round(t, 1)}|{width}".encode()).hexdigest()[:20]
    out = os.path.join(cache_dir(), f"th_{h}.jpg")
    if not os.path.exists(out):
        grab_frame(path, t, out, width)
    try:
        return Image.open(out) if os.path.exists(out) else None
    except OSError:
        return None


def _pages(p, infos, thumbs=True, only=None):
    vids = []
    for v, info in zip(p["videos"], infos):
        chs = chapter_times(info, v["chapters"], v["interval"])
        vids.append({"name": v.get("name") or os.path.splitext(os.path.basename(v["path"]))[0], "chapters": chs,
                     "thumbs": [], "cover": None, "_path": v["path"], "_dur": info["duration"]})
    pages = dvd.plan_menus(p, vids)
    if thumbs and only is not None and 0 <= only < len(pages):
        spec = pages[only]["spec"]
        if spec["kind"] == "scenes":
            # carrega só as miniaturas da página pedida
            key = pages[only]["key"]
            if key.startswith("sc"):
                vi, pi = (int(x) for x in key[2:].split("_"))
                v = vids[vi]
                items = range(pi * dvd.PER_PAGE, min(len(v["chapters"]), (pi + 1) * dvd.PER_PAGE))
                th = []
                for c in items:
                    t = v["chapters"][c]
                    nxt = v["chapters"][c + 1] if c + 1 < len(v["chapters"]) else v["_dur"]
                    th.append(_thumb(v["_path"], t + min(8.0, (nxt - t) / 3)))
                spec["thumbs"] = th
            elif key.startswith("list"):
                li = int(key[4:])
                spec["thumbs"] = [_thumb(vids[i]["_path"], vids[i]["_dur"] * 0.12)
                                  for i in range(li * dvd.PER_PAGE, min(len(vids), (li + 1) * dvd.PER_PAGE))]
    return pages


def _art(proj):
    """Fundo e pôster: arquivo escolhido pelo usuário ou arte da obra (TMDB, guardada em cache)."""
    bg = dvd._open(proj.get("background"))
    poster = dvd._open(proj.get("poster"))
    for key, url in (("bg", proj.get("backdrop_url")), ("poster", proj.get("poster_url"))):
        if (key == "bg" and bg) or (key == "poster" and poster) or not url:
            continue
        path = _download(url)
        if key == "bg":
            bg = dvd._open(path)
            if bg and proj.get("format") != "bluray":
                proj["background"] = path
        else:
            poster = dvd._open(path)
            if poster:
                proj["poster"] = path
    return bg, poster


def _download(url):
    if not url or not url.startswith("https://"):
        return None
    out = os.path.join(cache_dir(), "art_" + hashlib.sha1(url.encode()).hexdigest()[:20] + os.path.splitext(url)[1][:5])
    if os.path.exists(out):
        return out
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "PhysicFlix"}), timeout=15) as r:
            data = r.read(15_000_000)
        with open(out, "wb") as f:
            f.write(data)
        return out
    except OSError:
        return None


def _png_url(img, size=None, fmt="JPEG"):
    if size:
        img = img.resize(size, Image.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, fmt, quality=88)
    return f"data:image/{fmt.lower()};base64," + base64.b64encode(buf.getvalue()).decode()


def preview(proj, page=0, highlight=0):
    """Imagem da página de menu `page`, com o botão `highlight` aceso, como na TV."""
    p = normalize(proj)
    if not p["videos"]:
        p["videos"] = []
    infos = [probe_cached(v["path"]) for v in p["videos"]]
    if not infos:
        # sem vídeos ainda: mostra o menu principal de exemplo
        pages = [{"key": "main", "cmds": ["", ""], "spec": {"kind": "main", "title": p.get("title") or "Meu disco",
                                                              "subtitle": p.get("subtitle") or "", "buttons": ["Assistir", "Cenas"]}}]
    else:
        pages = _pages(p, infos, thumbs=True, only=page)
    page = max(0, min(int(page or 0), len(pages) - 1))
    bg, poster = _art(p)
    LW, LH = templates.logical_size(p["aspect"], p["standard"])
    size = (1280, 720) if p["aspect"] == "16:9" else (960, 720)
    spec = dict(pages[page]["spec"], image=bg, poster=poster)
    r = templates.render(p["template"], spec, size)
    img = templates.compose(r["bg"], r["fg"]).convert("RGBA")
    n = len(pages[page]["cmds"])
    if r["rects"] and n:
        hi = max(0, min(int(highlight or 0), n - 1))
        img.alpha_composite(templates.highlight_layer(r["t"]["hl"], [r["rects"][hi]], size, r["t"]["hl_color"], size[1] / 720))
    labels = [{"key": pg["key"], "label": _page_label(pg)} for pg in pages]
    return {"image": _png_url(img), "pages": labels, "page": page, "buttons": n,
            "dvd_size": [LW, LH], "rects": [[round(c / size[0 if i % 2 == 0 else 1], 4) for i, c in enumerate(rc)] for rc in r["rects"][:n]]}


def _page_label(pg):
    s = pg["spec"]
    if pg["key"] == "main":
        return "Menu principal"
    if pg["key"].startswith("list"):
        return "Vídeos " + (s.get("page") or "")
    head = "Cenas" if s.get("heading") == "Cenas" else f"Cenas · {s.get('heading')}"
    return head + (f" {s['page']}" if s.get("page") else "")


def gallery(proj):
    """Miniatura do menu principal em cada template, com o título atual."""
    p = normalize(proj)
    bg, poster = _art(p)
    out = {}
    for key, t in templates.TEMPLATES.items():
        spec = {"kind": "main", "title": p.get("title") or "Meu disco", "subtitle": p.get("subtitle") or "",
                "buttons": ["Reproduzir tudo", "Cenas"] if len(p["videos"]) != 1 else ["Assistir", "Cenas"],
                "image": bg, "poster": poster}
        r = templates.render(key, spec, (640, 360))
        img = templates.compose(r["bg"], r["fg"]).convert("RGBA")
        if r["rects"]:
            img.alpha_composite(templates.highlight_layer(t["hl"], r["rects"][:1], (640, 360), t["hl_color"], 0.5))
        out[key] = _png_url(img)
    return out


# ----------------------------------------------------------------------
# gravação
# ----------------------------------------------------------------------
def status():
    with _lock:
        j = _job
    if not j:
        return {"phase": "idle", "running": False, "percent": 0, "log": [], "outputs": []}
    return j.snapshot()


def cancel():
    with _lock:
        j = _job
    if j and j.d["running"]:
        j.cancel()
        return True
    return False


def start(proj, on_finish=None):
    global _job
    p = normalize(proj)
    with _lock:
        if _job and _job.d["running"]:
            raise AuthorError("Já existe uma gravação em andamento.")
    if not p["videos"]:
        raise AuthorError("Adicione pelo menos um vídeo.")
    st = tool_status()
    if p["format"] == "dvd" and not st["dvd_ready"]:
        raise AuthorError("Faltam ferramentas para DVD: ffmpeg, dvdauthor e spumux (veja Ajustes > Ferramentas).")
    if p["format"] == "bluray" and not st["bd_ready"]:
        raise AuthorError("Faltam ferramentas para Blu-ray: ffmpeg e tsMuxeR (veja Ajustes > Ferramentas).")
    infos = [probe_cached(v["path"]) for v in p["videos"]]
    outdir = p.get("out_dir") or default_out_dir()
    os.makedirs(outdir, exist_ok=True)
    dest = os.path.join(outdir, dvd.safe_label(p))
    if os.path.exists(dest) or os.path.exists(dest + ".iso"):
        raise AuthorError(f"Já existe \"{os.path.basename(dest)}\" na pasta de saída. Mude o nome do projeto.")
    need = sum(i["duration"] for i in infos) * (1.2 if p["format"] == "dvd" else 4.5) * 1_000_000
    need = min(need, CAPACITY[p["disc_size"]]) * (2.2 if p.get("make_iso") else 1.2)
    free = shutil.disk_usage(outdir).free
    if free < need:
        raise AuthorError(f"Pouco espaço livre em {outdir}: precisa de uns {need / 1e9:.1f} GB.")
    _art(p)  # baixa a arte antes (fica no projeto como arquivo)
    job = Job(label=p.get("name") or p.get("title") or "", format=p["format"], out_dir=outdir)
    with _lock:
        _job = job
    threading.Thread(target=_run, args=(job, p, infos, outdir, on_finish), daemon=True).start()
    return job.snapshot()


def _run(job, p, infos, outdir, on_finish):
    work = os.path.join(outdir, "." + dvd.safe_label(p) + ".trabalho")
    os.makedirs(work, exist_ok=True)
    ok = False
    try:
        builder = bluray.build if p["format"] == "bluray" else dvd.build
        outputs = builder(job, p, infos, work, outdir)
        job.set(outputs=outputs, phase="done", percent=100.0, message="Pronto!")
        job.log("Pronto. " + " | ".join(o["path"] for o in outputs))
        ok = True
    except Cancelled:
        job.set(phase="cancelled", message="Gravação cancelada.")
    except AuthorError as e:
        job.set(phase="error", error=str(e), message=str(e))
        job.log("ERRO: " + str(e))
    except Exception as e:  # noqa: BLE001 — qualquer falha precisa aparecer na tela
        job.set(phase="error", error=f"Erro inesperado: {e}", message=f"Erro inesperado: {e}")
        job.log("ERRO: " + repr(e))
    finally:
        job.set(running=False, finished_at=time.time())
        if ok or not p.get("keep_work"):
            shutil.rmtree(work, ignore_errors=True)
        if ok and on_finish:
            try:
                on_finish(p, job.snapshot())
            except Exception as e:  # noqa: BLE001
                job.log(f"Não consegui registrar no acervo: {e}")
