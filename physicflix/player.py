"""player.py — Reprodução pelo VLC, com retomada e progresso.

Para arquivos, o VLC é aberto com a interface HTTP local ligada (porta
aleatória, senha aleatória, só 127.0.0.1). Uma thread lê a posição a cada
poucos segundos e grava no perfil; ao fechar, grava a posição final.
Discos e pastas de disco abrem direto (com os menus originais).
"""

import base64
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request

from . import config

_WIN_PATHS = (r"C:\Program Files\VideoLAN\VLC\vlc.exe", r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe")
_state = {"proc": None, "info": None}
_lock = threading.Lock()


def find_vlc():
    saved = config.get("vlc_path")
    portable = os.path.join(config.TOOLS_DIR, "VLC", "vlc.exe")  # baixado por versões antigas do instalador automático
    in_tools = saved and os.path.normcase(os.path.abspath(saved)).startswith(os.path.normcase(os.path.abspath(config.TOOLS_DIR)))
    if saved and os.path.isfile(saved) and not in_tools:
        return saved
    exe = shutil.which("vlc")
    if exe:
        return exe
    # o VLC instalado no Windows vem antes do portátil: o portátil não tocava o filme de alguns DVDs
    for p in _WIN_PATHS + (portable,):
        if os.path.isfile(p):
            return p
    mac = "/Applications/VLC.app/Contents/MacOS/VLC"
    return mac if os.path.isfile(mac) else None


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _status(port, password, command=None):
    token = base64.b64encode(f":{password}".encode()).decode()
    url = f"http://127.0.0.1:{port}/requests/status.json" + (f"?command={command}" if command else "")
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {token}"})
    with urllib.request.urlopen(req, timeout=2) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _base_args(vlc):
    # --no-qt-privacy-ask: o VLC portátil abre uma janela de privacidade na 1ª vez, que atrapalhava a tela cheia
    args = [vlc, "--fullscreen", "--play-and-exit", "--no-video-title-show", "--no-qt-privacy-ask"]
    if config.get("vlc_one_instance", False) is False:
        args.append("--no-one-instance")
    return args


def _http_args():
    port, password = _free_port(), secrets.token_hex(8)
    return port, password, ["--extraintf=http", "--http-host=127.0.0.1", f"--http-port={port}",
                            f"--http-password={password}"]


def _force_fullscreen(proc, port, password, seconds=25):
    """O --fullscreen às vezes é ignorado (preferências salvas do VLC, menu de DVD, 1ª abertura). Nos primeiros
    segundos de reprodução, confere pela interface HTTP local e manda o VLC para a tela cheia se precisar."""
    end = time.time() + seconds
    playing = 0
    while time.time() < end and proc.poll() is None:
        time.sleep(1.5)
        try:
            st = _status(port, password)
        except Exception:
            continue
        if st.get("state") != "playing":
            playing = 0
            continue
        playing += 1
        if st.get("fullscreen") in (True, 1, "true", "1"):
            return
        if playing >= 2:  # tocando há uns 3 s e ainda em janela: pede a tela cheia uma vez só
            try:
                _status(port, password, "fullscreen")
            except Exception:
                pass
            return


def play_disc(target):
    vlc = find_vlc()
    if not vlc:
        return {"ok": False, "error": "VLC não encontrado. Instale em videolan.org ou indique o caminho em Configurações."}
    if not target:
        return {"ok": False, "error": "O disco não está em nenhum drive agora."}
    mrl = target
    if os.path.isdir(target):
        if os.path.isdir(os.path.join(target, "BDMV")):
            mrl = "bluray:///" + target.replace("\\", "/")
        elif os.path.isdir(os.path.join(target, "VIDEO_TS")):
            mrl = "dvd:///" + target.replace("\\", "/")
    elif len(target) <= 3 and target[1:2] == ":":  # letra de drive no Windows
        mrl = "dvd:///" + target[:2] + "/"
        if os.path.isdir(os.path.join(target, "BDMV")):
            mrl = "bluray:///" + target[:2] + "/"
    port, password, http = _http_args()
    try:
        proc = subprocess.Popen(_base_args(vlc) + http + [mrl], **_nowin())
    except OSError as e:
        return {"ok": False, "error": str(e)}
    threading.Thread(target=_force_fullscreen, args=(proc, port, password, 40), daemon=True).start()
    return {"ok": True}


def play_file(path, start_at=0, on_progress=None):
    """Toca um arquivo; on_progress(position_s, duration_s) é chamado periodicamente e ao final."""
    vlc = find_vlc()
    if not vlc:
        return {"ok": False, "error": "VLC não encontrado. Instale em videolan.org ou indique o caminho em Configurações."}
    if not path or not os.path.exists(path):
        return {"ok": False, "error": "Arquivo não encontrado. Ele foi movido ou apagado?"}
    if os.path.isdir(path):
        return play_disc(path)
    port, password, http = _http_args()
    args = _base_args(vlc) + http
    if start_at and start_at > 5:
        args.append(f"--start-time={int(start_at)}")
    args.append(path)
    try:
        proc = subprocess.Popen(args, **_nowin())
    except OSError as e:
        return {"ok": False, "error": str(e)}
    with _lock:
        _state["proc"] = proc
    threading.Thread(target=_force_fullscreen, args=(proc, port, password), daemon=True).start()
    if on_progress:
        threading.Thread(target=_watch, args=(proc, port, password, on_progress), daemon=True).start()
    return {"ok": True, "resumed_at": int(start_at or 0)}


def _watch(proc, port, password, on_progress):
    last = (0.0, 0.0)
    tick = 0
    while proc.poll() is None:
        time.sleep(2)
        try:
            st = _status(port, password)
            pos, length = float(st.get("time") or 0), float(st.get("length") or 0)
            if length > 0 and pos > 0:
                last = (pos, length)
                tick += 1
                if tick % 5 == 0:  # grava a cada ~10 s
                    on_progress(pos, length)
        except Exception:
            continue
    if last[1]:
        # Se fechou a 1 min do fim, conta como terminado (créditos)
        pos, length = last
        if length - pos < 60:
            pos = length
        on_progress(pos, length)


def _nowin():
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform.startswith("win") else {}
