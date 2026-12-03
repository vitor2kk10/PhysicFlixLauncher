"""author/common.py — Peças compartilhadas do criador: sondagem, trabalho em segundo plano, ffmpeg."""

import json
import os
import re
import subprocess
import threading
import time

from .. import tools

# capacidade útil (bytes) já com folga para o sistema de arquivos e os menus
CAPACITY = {
    "dvd5": int(4_700_000_000 * 0.955),
    "dvd9": int(8_540_000_000 * 0.955),
    "bd25": int(25_025_314_816 * 0.94),
    "bd50": int(50_050_629_632 * 0.94),
}


class AuthorError(Exception):
    pass


class Cancelled(Exception):
    pass


def probe(path):
    """ffprobe em JSON: duração, streams (com idioma) e capítulos."""
    exe = tools.ffprobe()
    if not exe:
        raise AuthorError("ffprobe não encontrado. Configure o ffmpeg em Ajustes > Ferramentas.")
    try:
        out = subprocess.run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                              "-show_chapters", path], capture_output=True, timeout=120, **tools.NOWIN)
        data = json.loads(out.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise AuthorError(f"Não consegui ler {os.path.basename(path)}: {e}")
    fmt = data.get("format") or {}
    dur = float(fmt.get("duration") or 0)
    streams = {"video": [], "audio": [], "subtitle": []}
    for s in data.get("streams") or []:
        kind = s.get("codec_type")
        if kind not in streams:
            continue
        if kind == "video" and (s.get("disposition") or {}).get("attached_pic"):
            continue
        tags = s.get("tags") or {}
        item = {"index": s.get("index"), "n": len(streams[kind]), "codec": s.get("codec_name"),
                "lang": (tags.get("language") or "").lower(), "title": tags.get("title") or ""}
        if kind == "video":
            fr = s.get("avg_frame_rate") or s.get("r_frame_rate") or "0/1"
            try:
                a, b = fr.split("/")
                fps = float(a) / float(b) if float(b) else 0.0
            except ValueError:
                fps = 0.0
            dar = s.get("display_aspect_ratio") or ""
            w, h = s.get("width") or 0, s.get("height") or 0
            try:
                x, y = dar.split(":")
                aspect = float(x) / float(y)
            except ValueError:
                aspect = (w / h) if h else 16 / 9
            if not aspect or aspect <= 0:
                aspect = 16 / 9
            item.update(width=w, height=h, fps=round(fps, 3), aspect=round(aspect, 4), profile=s.get("profile"),
                        level=s.get("level"), pix_fmt=s.get("pix_fmt"), field_order=s.get("field_order"))
        elif kind == "audio":
            item.update(channels=s.get("channels") or 2, rate=int(s.get("sample_rate") or 48000),
                        bitrate=int(s.get("bit_rate") or 0))
        elif kind == "subtitle":
            item["image"] = s.get("codec_name") in ("hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub")
        streams[kind].append(item)
        if not dur and s.get("duration"):
            dur = float(s["duration"])
    chapters = sorted({round(float(c.get("start_time") or 0), 3) for c in data.get("chapters") or []})
    if not streams["video"]:
        raise AuthorError(f"{os.path.basename(path)} não tem vídeo.")
    return {"path": path, "duration": dur, "size": int(fmt.get("size") or 0), "video": streams["video"][0],
            "audio": streams["audio"], "subtitle": streams["subtitle"], "chapters": chapters}


def chapter_times(info, mode, interval_min):
    """Pontos de capítulo (segundos): os do arquivo ou a cada N minutos. Sempre começa em 0."""
    dur = info["duration"]
    if mode == "source" and len(info["chapters"]) > 1:
        pts = [t for t in info["chapters"] if t < dur - 5]
    else:
        step = max(0.25, float(interval_min or 5)) * 60
        pts = [i * step for i in range(int(max(dur - 30, 1) // step) + 1)]
    pts = sorted({0.0, *[round(t, 3) for t in pts]})
    # capítulos muito próximos atrapalham os menus de cenas
    out = []
    for t in pts:
        if not out or t - out[-1] >= 3:
            out.append(t)
    return out[:99]


def ts(sec):
    sec = max(0.0, sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:06.3f}"


def lang2(code):
    from ..dump.ripper import LANG3
    code = (code or "").lower()
    if len(code) == 2:
        return code
    for k, v in LANG3.items():
        if v == code or (code == "pob" and k == "pt") or (code == "deu" and k == "de") or (code == "fra" and k == "fr"):
            return k
    return ""


class Job:
    """Estado de um trabalho do criador (um por vez), lido pela interface via status()."""

    def __init__(self, **kw):
        self.lock = threading.Lock()
        self.cancel_ev = threading.Event()
        self.proc = None
        self.d = {"phase": "starting", "running": True, "percent": 0.0, "step": "", "message": "", "error": None,
                  "log": [], "outputs": [], "started_at": time.time(), "finished_at": None}
        self.d.update(kw)
        self.weights = []   # [(nome, peso)] para a barra geral
        self.done_w = 0.0

    # estado -----------------------------------------------------------
    def set(self, **kw):
        with self.lock:
            self.d.update(kw)

    def log(self, text):
        text = (text or "").strip()
        if text:
            with self.lock:
                self.d["log"].append(text)
                del self.d["log"][:-80]

    def plan(self, steps):
        self.weights = steps
        self.done_w = 0.0

    def stage(self, name, message):
        self.set(step=name, message=message)
        self.log(message)
        self.check()

    def advance(self, name, frac):
        total = sum(w for _, w in self.weights) or 1
        cur = dict(self.weights).get(name, 0)
        pct = (self.done_w + cur * max(0.0, min(1.0, frac))) / total * 100
        with self.lock:
            self.d["percent"] = max(self.d["percent"], round(min(99.9, pct), 1))

    def complete(self, name):
        self.done_w += dict(self.weights).get(name, 0)
        self.advance(name, 0)

    def snapshot(self):
        with self.lock:
            j = dict(self.d)
            j["log"] = list(j["log"])
            j["outputs"] = list(j["outputs"])
        st = j.get("started_at")
        el = int((j.get("finished_at") or time.time()) - st) if st else 0
        j["elapsed"] = el
        j["eta"] = int(el * (100 - j["percent"]) / j["percent"]) if j["running"] and j["percent"] >= 2 else None
        return j

    # processos --------------------------------------------------------
    def check(self):
        if self.cancel_ev.is_set():
            raise Cancelled()

    def cancel(self):
        self.cancel_ev.set()
        p = self.proc
        if p is not None:
            try:
                p.terminate()
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
            except OSError:
                pass

    def run(self, cmd, name=None, duration=None, cwd=None, env=None, stdin=None):
        """Executa e acompanha. Com ffmpeg (-progress pipe:1) atualiza a barra pelo tempo."""
        self.check()
        self.log("$ " + " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(cmd))[:600])
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=stdin or subprocess.DEVNULL,
                                 cwd=cwd, env=env, **tools.NOWIN)
        except OSError as e:
            raise AuthorError(f"Não consegui executar {os.path.basename(cmd[0])}: {e}")
        self.proc = p
        tail = []
        for raw in iter(p.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            m = re.match(r"^out_time_(?:us|ms)=(\d+)", line)
            if m:
                if name and duration:
                    self.advance(name, int(m.group(1)) / 1e6 / duration)
                continue
            if re.match(r"^[a-z_0-9]+=", line):
                continue
            tail.append(line)
            del tail[:-25]
            if not line.startswith(("STAT:", "  ")):
                self.log(line)
            pm = re.search(r"(\d{1,3}(?:\.\d+)?)%", line)
            if name and pm and not duration:
                self.advance(name, float(pm.group(1)) / 100)
            if self.cancel_ev.is_set():
                break
        p.wait()
        self.proc = None
        self.check()
        if p.returncode != 0:
            raise AuthorError(f"{os.path.basename(cmd[0])} falhou (código {p.returncode}): " + " | ".join(tail[-4:]))
        return tail


def ffmpeg_or_fail():
    ff = tools.ffmpeg()
    if not ff:
        raise AuthorError("ffmpeg não encontrado. Configure em Ajustes > Ferramentas.")
    return ff


def grab_frame(src, t, out, width=480):
    """Miniatura de um ponto do vídeo (para menus de cenas e prévia)."""
    ff = ffmpeg_or_fail()
    cmd = [ff, "-y", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", src, "-frames:v", "1",
           "-vf", f"scale={width}:-2", out]
    try:
        subprocess.run(cmd, capture_output=True, timeout=60, **tools.NOWIN)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out if os.path.exists(out) and os.path.getsize(out) > 0 else None
