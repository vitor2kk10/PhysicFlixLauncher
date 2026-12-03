"""dump/ripper.py — Extração de discos: leitura, seleção de títulos e cópia.

Motores:
  native   PhysicFlix: lê a estrutura do disco (IFO / MPLS) e extrai com ffmpeg.
           DVD sem CSS: lê as células direto dos VOBs. Blu-ray sem AACS: junta os
           clipes .m2ts. Discos protegidos: usa o ffmpeg com dvdvideo/libdvdcss ou
           libbluray/libaacs, quando o usuário tem essas bibliotecas instaladas.
  makemkv  MakeMKV instalado no PC (makemkvcon).

Modos:
  mkv      títulos escolhidos viram arquivos .mkv (capítulos, áudios, legendas)
  iso      imagem ISO fiel do disco, setor a setor, com SHA-256 e relatório
  folder   cópia da pasta do disco (VIDEO_TS / BDMV)
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time

from .. import config, tools
from . import bluray, dvd, makemkv

LANG3 = {"pt": "por", "en": "eng", "es": "spa", "fr": "fre", "de": "ger", "it": "ita", "ja": "jpn", "zh": "chi",
         "ko": "kor", "ru": "rus", "nl": "dut", "pl": "pol", "sv": "swe", "da": "dan", "fi": "fin", "no": "nor",
         "cs": "cze", "hu": "hun", "el": "gre", "tr": "tur", "he": "heb", "ar": "ara", "th": "tha", "hi": "hin"}
MIN_EPISODE = 15 * 60


class RipError(Exception):
    pass


class _Cancelled(Exception):
    pass


def safe_name(text):
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text or "").strip(" .")
    return cleaned or "disco"


def fmt_bytes(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def lang3(code):
    if not code:
        return None
    code = code.lower()
    return LANG3.get(code, code if len(code) == 3 else None)


# ===================================================================== scan ==
_scans = {}


def disc_root(drive, mount=None):
    root = mount or drive
    if root and len(root) == 2 and root[1] == ":":
        root += "\\"
    return root


def suggest(titles):
    if not titles:
        return {"main": None, "episodes": [], "series_like": False}
    main = max(titles, key=lambda t: (t["duration_s"], t["size_bytes"]))["id"]
    longs = [t for t in titles if t["duration_s"] >= MIN_EPISODE]
    eps = []
    if len(longs) >= 2:
        ds = sorted(t["duration_s"] for t in longs)
        med = ds[len(ds) // 2]
        eps = [t["id"] for t in longs if 0.6 * med <= t["duration_s"] <= 1.5 * med]
    return {"main": main, "episodes": eps, "series_like": len(eps) >= 2}


def scan(source, engine="native"):
    """source = {disc_id, label, drive, mount, disc_type}. Devolve títulos e avisos."""
    root = disc_root(source.get("drive"), source.get("mount"))
    if engine == "makemkv":
        return _scan_makemkv(source)
    if not root or not os.path.isdir(root):
        raise RipError("Não consigo ler o disco. Ele está no drive?")
    caps = tools.ffmpeg_caps()
    notes = []
    if os.path.isdir(os.path.join(root, "BDMV")) or os.path.basename(root.rstrip("\\/")).upper() == "BDMV" \
            or bluray._find(root, "BDMV"):
        kind = "bluray"
        info = bluray.read_disc(root)
        titles = info["titles"]
        first = next((p for t in titles for p in t["clip_paths"] if p), None)
        protected = info["aacs"] or (first and bluray.clip_is_encrypted(first))
        for t in titles:
            t["name"] = f"Playlist {t['playlist']}"
        method = "concat"
        if protected:
            if caps["bluray"]:
                method = "libbluray"
                notes.append("Blu-ray com AACS: a extração usa o ffmpeg com libbluray. Ela só funciona se a libaacs e a sua base de chaves (KEYDB.cfg) estiverem instaladas.")
            else:
                method = None
                notes.append("Blu-ray com proteção AACS. Use o motor MakeMKV, ou um ffmpeg com libbluray e a libaacs com sua base de chaves.")
    elif dvd._find(root, "VIDEO_TS"):
        kind = "dvd"
        info = dvd.read_disc(root)
        titles = [t for t in info["titles"] if t["duration_s"] > 0]
        for t in titles:
            t["name"] = f"Título {t['id']}"
        main = max(titles, key=lambda t: t["duration_s"], default=None)
        protected = False
        if main:
            try:
                protected = dvd.title_is_scrambled(root, main)
            except OSError:
                protected = True  # o drive recusa ler setores protegidos sem autenticação
        method = "dvdvideo" if caps["dvdvideo"] else "vob"
        if protected:
            if caps["dvdvideo"]:
                notes.append("DVD com CSS: a extração usa o ffmpeg (dvdvideo). Ela só funciona se a libdvdcss estiver instalada no seu sistema.")
            else:
                method = None
                notes.append("DVD com proteção CSS. Use o motor MakeMKV, ou um ffmpeg 7+ com dvdvideo e a libdvdcss instalada.")
    else:
        raise RipError("Esse disco não tem VIDEO_TS nem BDMV.")
    if not tools.ffmpeg():
        notes.append("ffmpeg não encontrado: necessário para extrair em MKV. A imagem ISO e a cópia da pasta funcionam sem ele.")
    key = source.get("disc_id") or root
    _scans[key] = {"root": root, "kind": kind, "titles": {t["id"]: t for t in titles}, "method": method}
    public = [{k: t.get(k) for k in ("id", "name", "duration_s", "chapters", "size_bytes", "audio", "subs", "angles")}
              for t in titles]
    return {"engine": "native", "kind": kind, "protected": bool(protected), "method": method,
            "titles": public, "suggest": suggest(titles), "notes": notes,
            "total_bytes": _disc_size(root), "ffmpeg": bool(tools.ffmpeg())}


def _disc_size(root):
    try:
        return shutil.disk_usage(root).total
    except OSError:
        return 0


def _tree_size(root):
    total = 0
    try:
        for n in os.listdir(root):
            if n.upper() in ("VIDEO_TS", "AUDIO_TS", "BDMV", "CERTIFICATE"):
                for cur, _, fs in os.walk(os.path.join(root, n)):
                    total += sum(os.path.getsize(os.path.join(cur, f)) for f in fs)
    except OSError:
        pass
    return total


def _scan_makemkv(source):
    exe = makemkv.exe()
    if not exe:
        raise RipError("MakeMKV não encontrado. Instale ou indique o makemkvcon nas Configurações.")
    _, lines = _run_lines([exe, "-r", "--cache=1", "info", "disc:9999"], 90)
    drv = makemkv.pick_drive(makemkv.parse_drives(lines), source.get("label"), source.get("drive"))
    if drv is None:
        raise RipError("O MakeMKV não achou o disco nos drives.")
    _, lines = _run_lines([exe, "-r", "--cache=16", "info", f"disc:{drv['index']}"], 900)
    titles = makemkv.parse_disc(lines)
    if not titles:
        msgs = makemkv.last_messages(lines)
        raise RipError("O MakeMKV não encontrou títulos" + (f" ({' · '.join(msgs)})" if msgs else "") + ".")
    key = source.get("disc_id") or source.get("drive")
    _scans[key] = {"engine": "makemkv", "disc_index": drv["index"], "titles": {t["id"]: t for t in titles}}
    for t in titles:
        t["name"] = t["name"] or f"Título {t['id']}"
    return {"engine": "makemkv", "kind": source.get("disc_type"), "protected": None, "method": "makemkv",
            "titles": titles, "suggest": suggest(titles), "notes": [], "total_bytes": 0, "ffmpeg": True}


def _run_lines(cmd, timeout):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, **tools.NOWIN)
    except subprocess.TimeoutExpired:
        raise RipError("A ferramenta demorou demais para responder.")
    except OSError as e:
        raise RipError(f"Não consegui executar {os.path.basename(cmd[0])}: {e}")
    return p.returncode, (p.stdout or "").splitlines()


# ===================================================================== job ==
_lock = threading.Lock()
_cancel = threading.Event()
_proc = None
_job = None


def _new_job(**kw):
    j = {"phase": "idle", "running": False, "percent": 0.0, "item": 0, "items": 0, "message": "", "error": None,
         "files": [], "log": [], "label": "", "disc_id": None, "mode": "mkv", "engine": "native", "outdir": "",
         "started_at": None, "finished_at": None, "report": None}
    j.update(kw)
    return j


def status():
    with _lock:
        j = dict(_job) if _job else _new_job()
        j["log"] = list(j["log"])
        j["files"] = [dict(f) for f in j["files"]]
    st = j.get("started_at")
    elapsed = int((j.get("finished_at") or time.time()) - st) if st else 0
    j["elapsed"] = elapsed
    j["eta"] = int(elapsed * (100 - j["percent"]) / j["percent"]) if j["running"] and j["percent"] >= 2 else None
    return j


def _set(job, **kw):
    with _lock:
        job.update(kw)


def _log(job, text):
    text = (text or "").strip()
    if not text:
        return
    with _lock:
        job["log"].append(text)
        del job["log"][:-60]


def _pct(job, value):
    with _lock:
        job["percent"] = max(job["percent"], round(min(100.0, value), 1))


def cancel():
    with _lock:
        running, proc = bool(_job and _job["running"]), _proc
    if not running:
        return False
    _cancel.set()
    if proc is not None:
        _kill(proc)
    return True


def _kill(proc):
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    except OSError:
        pass


def _popen(cmd, **kw):
    global _proc
    try:
        p = subprocess.Popen(cmd, **kw, **tools.NOWIN)
    except OSError as e:
        raise RipError(f"Não consegui executar {os.path.basename(cmd[0])}: {e}")
    with _lock:
        _proc = p
    return p


def _drain(job, stream, on_line=None):
    tail = []
    for raw in iter(stream.readline, b""):
        line = raw.decode("utf-8", "replace").rstrip()
        if not line:
            continue
        if on_line and on_line(line):
            continue
        if not re.match(r"^[a-z_0-9]+=", line):
            tail.append(line)
            del tail[:-20]
            _log(job, line)
        if _cancel.is_set():
            break
    return tail


def _chapters_file(path, times, total):
    pts = [int(t * 1000) for t in (times or [0])] + [int(total * 1000)]
    with open(path, "w", encoding="utf-8") as f:
        f.write(";FFMETADATA1\n")
        for i in range(len(pts) - 1):
            if pts[i + 1] <= pts[i]:
                continue
            f.write(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={pts[i]}\nEND={pts[i + 1]}\ntitle=Capítulo {i + 1}\n")


def start(opts, on_finish=None):
    """opts: disc_id, label, drive, mount, engine, mode, titles[], dest_root, as_episodes."""
    global _job
    with _lock:
        if _job and _job["running"]:
            raise RipError("Já existe uma extração em andamento.")
    mode = opts.get("mode", "mkv")
    engine = opts.get("engine", "native")
    if mode not in ("mkv", "iso", "folder"):
        raise RipError("Modo inválido.")
    label = opts.get("label") or "disco"
    key = opts.get("disc_id") or disc_root(opts.get("drive"), opts.get("mount"))
    scanned = _scans.get(key)
    titles = [int(t) for t in (opts.get("titles") or [])]
    if mode == "mkv":
        if not scanned:
            raise RipError("Leia o disco antes de extrair.")
        if not titles:
            raise RipError("Selecione ao menos um título.")
        if engine == "native" and not tools.ffmpeg():
            raise RipError("ffmpeg não encontrado. Instale o ffmpeg ou indique a pasta dele nas Configurações.")
        if engine == "native" and not scanned.get("method"):
            raise RipError("Este disco é protegido e não há como lê-lo com o motor nativo. Use o MakeMKV.")
    dest_root = (opts.get("dest_root") or "").strip() or config.get("dump_dir") or config.default_dump_dir()
    outdir = os.path.join(dest_root, safe_name(label))
    try:
        os.makedirs(outdir, exist_ok=True)
    except OSError as e:
        raise RipError(f"Não consegui criar a pasta de destino: {e}")
    root = disc_root(opts.get("drive"), opts.get("mount"))
    if mode == "mkv":
        need = sum(scanned["titles"][t].get("size_bytes", 0) for t in titles if t in scanned["titles"])
    elif mode == "folder":
        need = _tree_size(root)
    else:
        need = _disc_size(root) if root and os.path.isdir(root) else 0
    free = shutil.disk_usage(outdir).free
    if need and free < need * 1.03:
        raise RipError(f"Espaço insuficiente: precisa de ~{fmt_bytes(need)} e há {fmt_bytes(free)} livres.")
    _cancel.clear()
    job = _new_job(phase="starting", running=True, label=label, disc_id=opts.get("disc_id"), mode=mode,
                   engine=engine, outdir=outdir, items=len(titles) if mode == "mkv" else 1,
                   started_at=time.time(), message="Preparando…", as_episodes=bool(opts.get("as_episodes")))
    with _lock:
        _job = job
    threading.Thread(target=_run, args=(job, opts, scanned, titles, outdir, on_finish), daemon=True).start()
    return status()


def _run(job, opts, scanned, titles, outdir, on_finish):
    global _proc
    try:
        mode, engine = job["mode"], job["engine"]
        root = disc_root(opts.get("drive"), opts.get("mount"))
        if mode == "iso":
            _rip_iso(job, opts, outdir)
        elif mode == "folder":
            _rip_folder(job, root, outdir)
        elif engine == "makemkv":
            _rip_makemkv(job, scanned, titles, outdir)
        else:
            for n, tid in enumerate(titles):
                t = scanned["titles"][tid]
                _set(job, phase="ripping", item=n + 1, message=f"{t.get('name')} ({n + 1}/{len(titles)})…")
                base = safe_name(job["label"]) + (f"_t{tid:02d}" if len(titles) > 1 else "")
                out = os.path.join(outdir, base + ".mkv")
                if scanned["kind"] == "dvd":
                    _rip_dvd_title(job, scanned, t, out, n, len(titles))
                else:
                    _rip_bd_title(job, scanned, t, out, n, len(titles))
                job["files"].append({"kind": "video", "path": out, "title_id": tid, "name": t.get("name"),
                                     "duration_s": t.get("duration_s"), "size_bytes": os.path.getsize(out)})
        _set(job, phase="done", running=False, percent=100.0, finished_at=time.time(),
             message=f"Concluído: {len(job['files'])} arquivo(s).")
    except _Cancelled:
        _set(job, phase="cancelled", running=False, message="Extração cancelada.", finished_at=time.time())
    except RipError as e:
        _set(job, phase="error", running=False, error=str(e), finished_at=time.time())
    except Exception as e:  # nunca deixa a thread morrer calada
        _set(job, phase="error", running=False, error=f"Erro inesperado: {e}", finished_at=time.time())
    finally:
        with _lock:
            _proc = None
    if on_finish:
        try:
            on_finish(status())
        except Exception as e:
            _log(job, f"Falha ao registrar no acervo: {e}")


def _finish_proc(job, proc, tail, out_path, what):
    rc = proc.wait()
    if _cancel.is_set():
        _rm(out_path)
        raise _Cancelled()
    if rc != 0 or not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
        _rm(out_path)
        raise RipError(f"O ffmpeg falhou ao extrair {what}. " + " · ".join(tail[-2:]))


def _rm(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _lang_args(streams, kind_letter):
    args = []
    for i, s in enumerate(streams):
        l3 = lang3(s.get("lang"))
        if l3:
            args += [f"-metadata:s:{kind_letter}:{i}", f"language={l3}"]
    return args


def _rip_dvd_title(job, scanned, t, out, n, total_items):
    ff = tools.ffmpeg()
    root = scanned["root"]
    chap = out + ".chapters.txt"
    _chapters_file(chap, t.get("chapter_times"), t["duration_s"])
    maps = ["-map", "0:v:0"]
    for a in t["audio"]:
        maps += ["-map", f"0:i:{a['stream_id']:#x}?"]
    for s in t["subs"]:
        maps += ["-map", f"0:i:{s['stream_id']:#x}?"]
    meta = _lang_args(t["audio"], "a") + _lang_args(t["subs"], "s")
    if scanned["method"] == "dvdvideo":
        cmd = [ff, "-y", "-hide_banner", "-nostats", "-progress", "pipe:1", "-f", "dvdvideo", "-preindex", "1",
               "-title", str(t["id"]), "-i", root, "-map", "0", "-c", "copy", out]
        proc = _popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        dur = max(1, t["duration_s"])

        def on_line(line):
            m = re.match(r"out_time_(?:us|ms)=(\d+)", line)
            if m:
                _pct(job, (n + min(1.0, int(m.group(1)) / 1e6 / dur)) / total_items * 100)
                return True
            return False
        tail = _drain(job, proc.stdout, on_line)
        _finish_proc(job, proc, tail, out, t["name"])
        _rm(chap)
        return
    # leitura própria das células dos VOBs (DVD sem CSS)
    cmd = [ff, "-y", "-hide_banner", "-nostats", "-fflags", "+genpts", "-analyzeduration", "100M", "-probesize", "100M",
           "-f", "mpeg", "-i", "pipe:0", "-f", "ffmetadata", "-i", chap, *maps, "-map_metadata", "1", "-map_chapters", "1",
           "-c", "copy", *meta, out]
    proc = _popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    tail_box = {}
    th = threading.Thread(target=lambda: tail_box.setdefault("t", _drain(job, proc.stdout)), daemon=True)
    th.start()
    reader = dvd.VobReader(root, t["vts"])
    total = max(1, sum(c["last"] - c["first"] + 1 for c in t["cells"]))
    done = 0
    try:
        for c in t["cells"]:
            s = c["first"]
            while s <= c["last"]:
                if _cancel.is_set():
                    raise _Cancelled()
                cnt = min(512, c["last"] - s + 1)
                data = reader.read(s, cnt)
                if not data:
                    raise RipError(f"Falha de leitura no setor {s}.")
                if dvd.is_scrambled(data[:dvd.SECTOR]):
                    raise RipError("Setores protegidos (CSS) encontrados no meio do título. Use o MakeMKV ou o ffmpeg com libdvdcss.")
                proc.stdin.write(data)
                s += cnt
                done += cnt
                _pct(job, (n + done / total) / total_items * 100)
        proc.stdin.close()
    except (BrokenPipeError, OSError) as e:
        if _cancel.is_set():
            raise _Cancelled()
        th.join(5)
        raise RipError(f"O ffmpeg parou de receber dados ({e}). " + " · ".join(tail_box.get("t", [])[-2:]))
    except _Cancelled:
        _kill(proc)
        _rm(out)
        _rm(chap)
        raise
    finally:
        reader.close()
    th.join()
    _finish_proc(job, proc, tail_box.get("t", []), out, t["name"])
    _rm(chap)


def _rip_bd_title(job, scanned, t, out, n, total_items):
    ff = tools.ffmpeg()
    root = scanned["root"]
    chap = out + ".chapters.txt"
    _chapters_file(chap, t.get("chapter_times"), t["duration_s"])
    maps = []
    for v in t.get("video", [])[:1]:
        maps += ["-map", f"0:i:{v['pid']:#x}?"] if v.get("pid") else ["-map", "0:v:0"]
    if not maps:
        maps = ["-map", "0:v:0"]
    for a in t["audio"]:
        if a.get("pid"):
            maps += ["-map", f"0:i:{a['pid']:#x}?"]
    for s in t["subs"]:
        if s.get("pid"):
            maps += ["-map", f"0:i:{s['pid']:#x}?"]
    meta = _lang_args(t["audio"], "a") + _lang_args(t["subs"], "s")
    if scanned["method"] == "libbluray":
        src = ["-playlist", str(int(os.path.splitext(t["playlist"])[0])), "-i", "bluray:" + root]
        list_file = None
    else:
        missing = [c for c, p in zip(t["clips"], t["clip_paths"]) if not p]
        if missing:
            raise RipError(f"Clipes não encontrados no disco: {', '.join(missing)}.")
        list_file = out + ".concat.txt"
        with open(list_file, "w", encoding="utf-8") as f:
            f.write("ffconcat version 1.0\n")
            for p in t["clip_paths"]:
                f.write("file '" + p.replace("\\", "/").replace("'", "'\\''") + "'\n")
        src = ["-f", "concat", "-safe", "0", "-i", list_file]
    cmd = [ff, "-y", "-hide_banner", "-nostats", "-progress", "pipe:1", "-analyzeduration", "30M", "-probesize", "50M",
           *src, "-f", "ffmetadata", "-i", chap, *maps, "-map_metadata", "1", "-map_chapters", "1", "-c", "copy", *meta, out]
    proc = _popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    dur = max(1, t["duration_s"])

    def on_line(line):
        m = re.match(r"out_time_(?:us|ms)=(\d+)", line)
        if m:
            _pct(job, (n + min(1.0, int(m.group(1)) / 1e6 / dur)) / total_items * 100)
            return True
        return False
    tail = _drain(job, proc.stdout, on_line)
    try:
        _finish_proc(job, proc, tail, out, t["name"])
    finally:
        _rm(chap)
        if list_file:
            _rm(list_file)


# ------------------------------------------------------------- ISO / pasta --
def _raw_device(opts):
    drive = opts.get("drive") or ""
    if len(drive) >= 2 and drive[1] == ":":
        return r"\\.\%s:" % drive[0]
    return drive


def _rip_iso(job, opts, outdir):
    """Imagem setor a setor com hash. Setores ilegíveis: 3 tentativas, depois zeros + relatório."""
    dev = _raw_device(opts)
    root = disc_root(opts.get("drive"), opts.get("mount"))
    size = _disc_size(root) if root and os.path.isdir(root) else 0
    sector = 2048
    out = os.path.join(outdir, safe_name(job["label"]) + ".iso")
    _set(job, phase="ripping", item=1, message="Lendo o disco setor a setor…")
    bad = []
    h = hashlib.sha256()
    try:
        src = open(dev, "rb", buffering=0)
    except OSError as e:
        raise RipError(f"Não consegui abrir o drive para leitura direta ({e}).")
    try:
        if not size:
            try:
                size = src.seek(0, 2)
                src.seek(0)
            except OSError:
                size = 0
        if not size:
            raise RipError("Não consegui descobrir o tamanho do disco.")
        total = size // sector
        pos = 0
        chunk = 32
        with open(out, "wb") as dst:
            while pos < total:
                if _cancel.is_set():
                    raise _Cancelled()
                cnt = min(chunk, total - pos)
                try:
                    src.seek(pos * sector)
                    data = src.read(cnt * sector)
                    if len(data) != cnt * sector:
                        raise OSError("leitura curta")
                except OSError:
                    data = bytearray()
                    for s in range(pos, pos + cnt):
                        got = None
                        for _ in range(3):
                            try:
                                src.seek(s * sector)
                                got = src.read(sector)
                                if len(got) == sector:
                                    break
                            except OSError:
                                got = None
                        if not got or len(got) != sector:
                            bad.append(s)
                            got = b"\x00" * sector
                        data += got
                    data = bytes(data)
                dst.write(data)
                h.update(data)
                pos += cnt
                _pct(job, pos / total * 100)
                if pos % 5120 == 0:
                    _set(job, message=f"Lendo o disco… {fmt_bytes(pos * sector)} de {fmt_bytes(size)}" +
                         (f" · {len(bad)} setores ilegíveis" if bad else ""))
    except _Cancelled:
        src.close()
        _rm(out)
        raise
    finally:
        try:
            src.close()
        except OSError:
            pass
    report = {"file": out, "bytes": total * sector, "sha256": h.hexdigest(), "bad_sectors": len(bad),
              "bad_list": bad[:5000], "created_at": time.strftime("%Y-%m-%d %H:%M:%S"), "label": job["label"]}
    with open(out + ".sha256", "w", encoding="utf-8") as f:
        f.write(f"{report['sha256']} *{os.path.basename(out)}\n")
    with open(os.path.join(outdir, "relatorio_dump.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    if bad:
        _log(job, f"{len(bad)} setores não puderam ser lidos e foram preenchidos com zeros (veja relatorio_dump.json).")
    _set(job, report={k: v for k, v in report.items() if k != "bad_list"})
    job["files"].append({"kind": "iso", "path": out, "title_id": None, "name": "Imagem ISO", "duration_s": 0,
                         "size_bytes": size})


def _rip_folder(job, root, outdir):
    if not root or not os.path.isdir(root):
        raise RipError("Disco não encontrado no drive.")
    wanted = [n for n in os.listdir(root) if n.upper() in ("VIDEO_TS", "AUDIO_TS", "BDMV", "CERTIFICATE")]
    if not wanted:
        raise RipError("Não há VIDEO_TS nem BDMV neste disco.")
    files = []
    for n in wanted:
        for cur, _, fs in os.walk(os.path.join(root, n)):
            for f in fs:
                p = os.path.join(cur, f)
                files.append((p, os.path.relpath(p, root), os.path.getsize(p)))
    total = max(1, sum(s for *_, s in files))
    done = 0
    _set(job, phase="ripping", item=1, message="Copiando a estrutura do disco…")
    for src, rel, size in files:
        dst = os.path.join(outdir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            with open(src, "rb") as fi, open(dst, "wb") as fo:
                while True:
                    if _cancel.is_set():
                        raise _Cancelled()
                    buf = fi.read(4 * 1024 * 1024)
                    if not buf:
                        break
                    fo.write(buf)
                    done += len(buf)
                    _pct(job, done / total * 100)
        except OSError as e:
            raise RipError(f"Falha ao copiar {rel}: {e}. Se o disco é protegido, use o modo MKV com MakeMKV.")
    job["files"].append({"kind": "folder", "path": outdir, "title_id": None, "name": "Cópia do disco",
                         "duration_s": 0, "size_bytes": total})


# ----------------------------------------------------------------- MakeMKV --
def _rip_makemkv(job, scanned, titles, outdir):
    exe = makemkv.exe()
    if not exe:
        raise RipError("MakeMKV não encontrado.")
    idx = scanned["disc_index"]
    for n, tid in enumerate(titles):
        _set(job, phase="ripping", item=n + 1, message=f"Título {tid} ({n + 1}/{len(titles)})…")
        before = {e.name: (e.stat().st_mtime, e.stat().st_size) for e in os.scandir(outdir) if e.is_file()}
        proc = _popen([exe, "-r", "--progress=-same", "--cache=128", "mkv", f"disc:{idx}", str(tid), outdir],
                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

        def on_line(line, n=n):
            k, f = makemkv.parse_line(line)
            if k == "PRGV" and len(f) >= 3:
                cur, mx = makemkv._int(f[1], 0), makemkv._int(f[2], 0)
                if mx:
                    _pct(job, (n + min(1.0, cur / mx)) / len(titles) * 100)
                return True
            if k in ("PRGC", "PRGT") and len(f) >= 3 and f[2].strip():
                _set(job, message=f[2].strip())
                return True
            if k == "MSG" and len(f) >= 4:
                _log(job, f[3])
                return True
            return True
        _drain(job, proc.stdout, on_line)
        rc = proc.wait()
        new = sorted(os.path.join(outdir, e.name) for e in os.scandir(outdir)
                     if e.is_file() and e.name.lower().endswith(".mkv") and before.get(e.name) != (e.stat().st_mtime, e.stat().st_size))
        if _cancel.is_set():
            for p in new:
                _rm(p)
            raise _Cancelled()
        if rc != 0 or not new:
            for p in new:
                _rm(p)
            raise RipError(f"O MakeMKV falhou no título {tid}. " + " · ".join(job["log"][-2:]))
        info = scanned["titles"].get(tid, {})
        for p in new:
            job["files"].append({"kind": "video", "path": p, "title_id": tid, "name": info.get("name") or os.path.basename(p),
                                 "duration_s": info.get("duration_s", 0), "size_bytes": os.path.getsize(p)})
