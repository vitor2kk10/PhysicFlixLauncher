"""crashlog.py — Registro de erros e travamentos em data/logs/physicflix.log.

  - erros não tratados (em qualquer thread) vão para o log com o traceback;
  - falhas graves do processo (ex.: acesso inválido de memória numa biblioteca nativa) são gravadas pelo
    faulthandler antes de o programa fechar;
  - a interface manda um "sinal de vida" a cada 5 s; se ficar 45 s sem sinal com a janela aberta, o log
    recebe o estado de todas as threads, para descobrir onde o programa parou.
Na versão instalada (sem console), tudo que seria impresso também vai para o log.
"""

import faulthandler
import logging
import os
import sys
import threading
import time
import traceback

from . import config

log = logging.getLogger("physicflix")
_state = {"beat": 0.0, "file": None, "reported": False}
MAX_BYTES = 2 * 1024 * 1024


def log_dir():
    d = os.path.join(config.DATA_DIR, "logs")
    os.makedirs(d, exist_ok=True)
    return d


def path():
    return os.path.join(log_dir(), "physicflix.log")


def setup():
    p = path()
    try:
        if os.path.getsize(p) > MAX_BYTES:
            os.replace(p, p + ".1")
    except OSError:
        pass
    f = open(p, "a", encoding="utf-8", buffering=1)
    _state["file"] = f
    logging.basicConfig(stream=f, level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    faulthandler.enable(f, all_threads=True)
    if sys.stderr is None or getattr(sys, "frozen", False):
        sys.stderr = f
        if sys.stdout is None:
            sys.stdout = f

    def hook(et, ev, tb):
        log.error("erro não tratado:\n%s", "".join(traceback.format_exception(et, ev, tb)))
    sys.excepthook = hook
    threading.excepthook = lambda a: log.error("erro na thread %s:\n%s", a.thread.name if a.thread else "?",
                                               "".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)))
    log.info("PhysicFlix %s iniciando (Python %s, %s)", config.version(), sys.version.split()[0], sys.platform)


def alive(limit=20):
    """A interface mandou sinal de vida há pouco? (antes do primeiro sinal, conta como viva)."""
    b = _state["beat"]
    return not b or time.time() - b < limit


def beat():
    _state["beat"] = time.time()
    _state["reported"] = False


def start_watchdog(limit=45):
    """Avisa no log quando a interface para de mandar sinal de vida (travou ou o motor da página caiu)."""
    started = time.time()

    def loop():
        first = True
        while True:
            time.sleep(5)
            b = _state["beat"]
            if first and not b and time.time() - started > limit:
                first = False
                log.warning("a interface não deu sinal de vida em %d s desde que a janela abriu; threads:", limit)
                if _state["file"]:
                    faulthandler.dump_traceback(_state["file"], all_threads=True)
            if b:
                first = False
            if b and not _state["reported"] and time.time() - b > limit:
                _state["reported"] = True
                log.warning("a interface está sem responder há %d s; estado das threads:", int(time.time() - b))
                if _state["file"]:
                    faulthandler.dump_traceback(_state["file"], all_threads=True)
    threading.Thread(target=loop, daemon=True, name="watchdog").start()


def tail(n=200):
    try:
        with open(path(), encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:])
    except OSError:
        return ""
