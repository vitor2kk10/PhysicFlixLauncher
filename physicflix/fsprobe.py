"""fsprobe.py — Ver se arquivos existem sem travar quando um HD externo ou pasta de rede sumiu.

No Windows, perguntar por um arquivo numa pasta de rede desligada pode levar dezenas de segundos — e o
catálogo pergunta por todos os arquivos. Aqui a raiz (C:\\, \\\\servidor\\pasta) é testada uma vez, em
segundo plano e com tempo limite; se ela não responde, os arquivos dela contam como "não disponíveis".
"""

import os
import threading
import time

TIMEOUT = 1.5
TTL_OK, TTL_BAD = 30.0, 10.0
_cache = {}        # raiz -> (ok, quando)
_pending = {}      # raiz -> Event de um teste em andamento
_lock = threading.Lock()


def root_of(path):
    p = os.path.normpath(path or "")
    if p.startswith("\\\\"):
        parts = p.lstrip("\\").split("\\")
        return "\\\\" + "\\".join(parts[:2]) + "\\" if len(parts) >= 2 else p
    drive, _ = os.path.splitdrive(p)
    if drive:
        return drive + "\\"
    return os.sep  # Linux/mac: a raiz é sempre local


def reachable(root, timeout=TIMEOUT):
    now = time.time()
    with _lock:
        hit = _cache.get(root)
        if hit and now - hit[1] < (TTL_OK if hit[0] else TTL_BAD):
            return hit[0]
        ev = _pending.get(root)
        if ev is None:
            ev = _pending[root] = threading.Event()

            def probe():
                try:
                    ok = os.path.isdir(root)
                except OSError:
                    ok = False
                with _lock:
                    _cache[root] = (ok, time.time())
                    _pending.pop(root, None)
                ev.set()
            threading.Thread(target=probe, daemon=True, name="fsprobe").start()
    if ev.wait(timeout):
        return _cache.get(root, (False, 0))[0]
    with _lock:  # demorou demais: trata como fora do ar por um tempo (o teste continua sozinho)
        _cache.setdefault(root, (False, time.time()))
    return False


def exists_many(paths):
    """{caminho: existe?} testando cada raiz uma só vez."""
    roots = {}
    for p in paths:
        roots.setdefault(root_of(p), []).append(p)
    out = {}
    for root, items in roots.items():
        ok = root == os.sep or reachable(root)
        for p in items:
            out[p] = ok and os.path.exists(p)
    return out


def exists(path):
    return exists_many([path])[path]
