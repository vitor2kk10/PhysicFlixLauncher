#!/usr/bin/env python3
"""PhysicFlix 2 — acervo de mídias físicas.

    pip install -r requirements.txt
    python app.py              abre a janela do app
    python app.py --browser    abre no navegador (sem pywebview)
"""

import os
import sys
import time
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from physicflix import api as api_mod, config, db, server, setup_tools  # noqa: E402


class NativeBridge:
    """Só o que precisa da janela nativa: seletores de pasta/arquivo e tela cheia."""

    def __init__(self):
        self.window = None

    def choose_folder(self, start=""):
        import webview
        kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
        picked = self.window.create_file_dialog(kind, directory=start or "")
        return picked[0] if picked else None

    def choose_file(self, kind="video"):
        import webview
        types = {"video": ("Vídeos (*.mkv;*.mp4;*.avi;*.mov;*.m4v;*.ts;*.m2ts;*.mpg;*.iso)",),
                 "image": ("Imagens (*.jpg;*.jpeg;*.png;*.webp)",),
                 "audio": ("Áudio (*.mp3;*.flac;*.wav;*.m4a;*.ogg;*.ac3)",),
                 "exe": ("Programas (*.exe)", "Todos (*.*)"),
                 "db": ("Banco do acervo (*.db)",)}.get(kind, ("Todos (*.*)",))
        dialog = getattr(getattr(webview, "FileDialog", None), "OPEN", None) or webview.OPEN_DIALOG
        picked = self.window.create_file_dialog(dialog, file_types=types)
        return picked[0] if picked else None

    def choose_files(self, kind="video"):
        import webview
        types = {"video": ("Vídeos (*.mkv;*.mp4;*.avi;*.mov;*.m4v;*.ts;*.m2ts;*.mpg;*.mpeg;*.vob;*.webm;*.wmv)", "Todos (*.*)")}.get(kind, ("Todos (*.*)",))
        dialog = getattr(getattr(webview, "FileDialog", None), "OPEN", None) or webview.OPEN_DIALOG
        picked = self.window.create_file_dialog(dialog, allow_multiple=True, file_types=types)
        return list(picked) if picked else []

    def toggle_fullscreen(self):
        self.window.toggle_fullscreen()
        return True


def _tools_requested_by_installer():
    """O instalador marca HKCU\\Software\\PhysicFlix\\InstallTools=1; baixamos uma vez e apagamos o pedido."""
    if not sys.platform.startswith("win"):
        return
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\PhysicFlix", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            val, _ = winreg.QueryValueEx(k, "InstallTools")
            winreg.DeleteValue(k, "InstallTools")
    except OSError:
        return
    if val:
        missing = [k for k in setup_tools.PACKAGES if not setup_tools.installed(k)]
        if missing:
            try:
                setup_tools.start(missing)
            except setup_tools.SetupError:
                pass


def main():
    config.ensure_dirs()
    db.init()
    api = api_mod.Api()
    api.startup()
    _, url = server.make_server(api)
    big = "--bigpicture" in sys.argv
    if big:
        url += "&bp=1"
    _tools_requested_by_installer()

    if "--browser" in sys.argv:
        print("PhysicFlix rodando em", url, flush=True)
        webbrowser.open(url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return
        return

    try:
        import webview
    except ImportError:
        print("pywebview não instalado (pip install pywebview). Abrindo no navegador…")
        webbrowser.open(url)
        while True:
            time.sleep(3600)

    bridge = NativeBridge()
    bridge.window = webview.create_window("PhysicFlix", url, js_api=bridge, width=1440, height=900,
                                          min_size=(1024, 640), background_color="#07080c", fullscreen=big)
    webview.start()


if __name__ == "__main__":
    main()
