"""tools.py — Localiza ferramentas externas (ffmpeg, dvdauthor, tsMuxeR, MakeMKV…).

Ordem de busca: caminho salvo em Configurações → pasta tools/ do app →
pasta de ferramentas configurada → PATH → pastas comuns do Windows.
"""

import functools
import os
import shutil
import subprocess
import sys

from . import config

WIN = sys.platform.startswith("win")
NOWIN = {"creationflags": subprocess.CREATE_NO_WINDOW} if WIN else {}

_EXTRA_DIRS = {
    "ffmpeg": [r"ffmpeg\bin", r"C:\ffmpeg\bin", r"C:\Program Files\ffmpeg\bin"],
    "ffprobe": [r"ffmpeg\bin", r"C:\ffmpeg\bin", r"C:\Program Files\ffmpeg\bin"],
    "dvdauthor": ["DVDStyler", r"DVDStyler\bin"],
    "spumux": ["DVDStyler", r"DVDStyler\bin"],
    "mkisofs": ["DVDStyler", r"DVDStyler\bin"],
    "tsMuxeR": ["tsMuxeR"],
    "tsmuxer": ["tsMuxeR"],
    "makemkvcon64": ["MakeMKV"],
    "makemkvcon": ["MakeMKV"],
}


def _program_dirs():
    out = []
    for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        root = os.environ.get(var)
        if root:
            out.append(root)
    return list(dict.fromkeys(out))


def find(name):
    saved = (config.get("tool_paths") or {}).get(name)
    if saved and os.path.isfile(saved):
        return saved
    dirs = [config.TOOLS_DIR, os.path.join(config.TOOLS_DIR, "bin"), os.path.join(config.APP_DIR, "tools"), config.get("tools_dir")]
    for d in _EXTRA_DIRS.get(name, []):
        if os.path.isabs(d):
            dirs.append(d)
        else:
            # instalado pelo PhysicFlix (tools/<pacote>) ou no Arquivos de Programas
            dirs += [os.path.join(config.TOOLS_DIR, d)] + [os.path.join(p, d) for p in _program_dirs()]
    for d in dirs:
        if not d:
            continue
        for ext in ("", ".exe"):
            p = os.path.join(d, name + ext)
            if os.path.isfile(p):
                return p
    found = shutil.which(name)
    if found:
        return found
    if name.startswith("makemkvcon"):
        mac = "/Applications/MakeMKV.app/Contents/MacOS/makemkvcon"
        return mac if os.path.isfile(mac) else None
    return None


def ffmpeg():
    return find("ffmpeg")


def ffprobe():
    return find("ffprobe")


@functools.lru_cache(maxsize=4)
def _ff_caps(exe):
    caps = {"dvdvideo": False, "bluray": False, "version": ""}
    if not exe:
        return caps
    try:
        out = subprocess.run([exe, "-hide_banner", "-demuxers"], capture_output=True, text=True, timeout=15, **NOWIN).stdout
        caps["dvdvideo"] = any(l.split()[1:2] == ["dvdvideo"] for l in out.splitlines() if l.strip())
        out = subprocess.run([exe, "-hide_banner", "-protocols"], capture_output=True, text=True, timeout=15, **NOWIN).stdout
        caps["bluray"] = any(l.strip() == "bluray" for l in out.splitlines())
        ver = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=15, **NOWIN).stdout
        caps["version"] = (ver.splitlines() or [""])[0]
    except (OSError, subprocess.TimeoutExpired, IndexError):
        pass
    return caps


def ffmpeg_caps():
    return _ff_caps(ffmpeg())


def makemkvcon():
    return find("makemkvcon64") or find("makemkvcon")


def status():
    return {
        "ffmpeg": ffmpeg(), "ffprobe": ffprobe(), "ffmpeg_caps": ffmpeg_caps(),
        "makemkvcon": makemkvcon(), "dvdauthor": find("dvdauthor"), "spumux": find("spumux"),
        "tsmuxer": find("tsMuxeR") or find("tsmuxer"), "mkisofs": find("mkisofs") or find("genisoimage") or find("xorriso"),
        "tools_dir": config.get("tools_dir") or "",
    }


def probe_duration(path) -> float:
    exe = ffprobe()
    if not exe:
        return 0.0
    try:
        out = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                             capture_output=True, text=True, timeout=60, **NOWIN).stdout
        return float(out.strip().split()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return 0.0
