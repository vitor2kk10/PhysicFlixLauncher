"""config.py — Caminhos do app e configurações do usuário (data/config.json)."""

import json
import os
import threading

import sys

# Três jeitos de rodar:
#   código-fonte (python app.py)  tudo na pasta do projeto
#   instalado (PhysicFlix.exe)    programa em Arquivos de Programas, dados em %LOCALAPPDATA%\PhysicFlix
#   portátil (exe + portable.txt) tudo ao lado do exe
FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    RES_DIR = getattr(sys, "_MEIPASS", APP_DIR)
    PORTABLE = os.path.exists(os.path.join(APP_DIR, "portable.txt"))
    HOME_DIR = APP_DIR if PORTABLE else os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local"), "PhysicFlix")
else:
    APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    RES_DIR = APP_DIR
    PORTABLE = True
    HOME_DIR = APP_DIR

DATA_DIR = os.environ.get("PHYSICFLIX_DATA") or os.path.join(HOME_DIR, "data")
WEB_DIR = os.path.join(RES_DIR, "web")
TOOLS_DIR = os.path.join(HOME_DIR, "tools")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
DB_PATH = os.path.join(DATA_DIR, "physicflix.db")


def _default_movies_dir():
    if PORTABLE:
        return os.path.join(HOME_DIR, "filmes")
    home = os.path.expanduser("~")
    for name in ("Videos", "Vídeos"):
        if os.path.isdir(os.path.join(home, name)):
            return os.path.join(home, name, "PhysicFlix", "Filmes")
    return os.path.join(home, "PhysicFlix", "Filmes")


DEFAULT_MOVIES_DIR = _default_movies_dir()


def version():
    try:
        with open(os.path.join(RES_DIR, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "dev"

_lock = threading.Lock()


def ensure_dirs():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(DEFAULT_MOVIES_DIR, exist_ok=True)


def load() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def get(key, default=None):
    return load().get(key, default)


def update(**values) -> dict:
    """Atualiza só as chaves informadas (None remove a chave)."""
    with _lock:
        ensure_dirs()
        data = load()
        for key, val in values.items():
            if val is None:
                data.pop(key, None)
            else:
                data[key] = val
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, CONFIG_PATH)
        return data


def default_dump_dir() -> str:
    """Pasta padrão das extrações: Vídeos/PhysicFlix do usuário."""
    home = os.path.expanduser("~")
    for name in ("Videos", "Vídeos"):
        if os.path.isdir(os.path.join(home, name)):
            return os.path.join(home, name, "PhysicFlix")
    return os.path.join(home, "PhysicFlix")


def legacy_candidates() -> list:
    """Onde procurar o acervo.db da versão antiga."""
    parent = os.path.dirname(APP_DIR)
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    out = [get("legacy_db")]
    for base in dict.fromkeys([parent, desktop]):
        out += [os.path.join(base, "PhysicFlix.old", "acervo.db"), os.path.join(base, "PhysicFlix", "acervo.db"),
                os.path.join(base, "ACERVO", "acervo.db"), os.path.join(base, "acervo.db")]
    out.append(os.path.join(APP_DIR, "acervo.db"))
    return [p for p in dict.fromkeys(out) if p]
