"""updater.py — Atualizações automáticas pelos Releases do GitHub.

  1. O GitHub Actions publica um Release: estável (tag v2.2.0) ou de teste (tag v2.2.0-teste.42, marcado
     como pre-release).
  2. O PhysicFlix consulta a API pública do GitHub (sem login), pega o Release mais novo do canal (versões
     de teste só com a opção ligada) e compara com a própria versão (physicflix/_build_info.py, gerado no build).
  3. Baixa o PhysicFlix-Setup-*.exe, confere tamanho e SHA-256 publicados pelo GitHub e, quando o usuário
     manda (ou na próxima abertura, no modo automático), roda o instalador em modo silencioso. O parâmetro
     /update=1 faz o instalador reabrir o PhysicFlix no fim.

Só a versão instalada se atualiza sozinha. Rodando pelo código ou na versão portátil, ele só avisa.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from . import config

DEFAULT_REPO = "vitor2kk10/PhysicFlixLauncher"
API = "https://api.github.com/repos/{repo}/releases?per_page=20"
SETUP_RE = re.compile(r"^PhysicFlix-Setup-.*\.exe$", re.I)
TAG_RE = re.compile(r"^v?(\d+(?:\.\d+)*)(?:-teste\.(\d+))?$", re.I)
BUSY = ("checking", "downloading", "verifying", "installing")
CHECK_EVERY = 6 * 3600
UA = "PhysicFlix-updater"


def build_info():
    try:
        from . import _build_info as b  # gerado pelo GitHub Actions
        return {"version": b.VERSION, "build": int(b.BUILD), "channel": b.CHANNEL, "repo": b.REPO or DEFAULT_REPO}
    except Exception:
        return {"version": config.version(), "build": 0, "channel": "local", "repo": DEFAULT_REPO}


def parse_tag(tag):
    """'v2.2.0' -> ((2,2,0,0), 1, 0) ; 'v2.2.0-teste.42' -> ((2,2,0,0), 0, 42). A estável vem depois dos testes."""
    m = TAG_RE.match(str(tag or "").strip())
    if not m:
        return None
    ver = tuple(int(x) for x in m.group(1).split("."))
    return (ver + (0,) * (4 - len(ver)))[:4], (0 if m.group(2) else 1), int(m.group(2) or 0)


def current_key(info):
    ver = tuple(int(x) for x in re.findall(r"\d+", info["version"]))
    ver = (ver + (0,) * (4 - len(ver)))[:4]
    # build local (pelo código ou build.bat) conta como estável daquela versão
    return ver, (0 if info["channel"] == "teste" else 1), int(info.get("build") or 0)


def label(tag):
    k = parse_tag(tag)
    if not k:
        return str(tag or "")
    v = ".".join(str(x) for x in (k[0][:3] if k[0][3] == 0 else k[0]))
    return v if k[1] else f"{v} (teste {k[2]})"


class Updater:
    def __init__(self, data_dir=None, info=None, opener=None, popen=None, frozen=None, app_dir=None):
        self.dir = os.path.join(data_dir or config.DATA_DIR, "atualizacoes")
        self.info = info or build_info()
        self._open = opener or urllib.request.urlopen
        self._popen = popen or subprocess.Popen
        self.frozen = config.FROZEN if frozen is None else frozen
        self.app_dir = app_dir or config.APP_DIR
        self.quit = lambda: os._exit(0)  # trocado pelo app.py para fechar a janela direitinho
        self.relaunch_args = lambda: ""
        self._lock = threading.Lock()
        self._started = False
        self.st = {"state": "idle", "msg": "", "latest": None, "done": 0, "total": 0, "checked": 0}

    # ---------------------------------------------------------- opções --
    def repo(self):
        return str(config.get("update_repo") or self.info.get("repo") or DEFAULT_REPO)

    def auto(self):
        return bool(config.get("update_auto", True))

    def beta(self):
        return bool(config.get("update_beta", self.info.get("channel") == "teste"))

    def portable(self):
        return os.path.exists(os.path.join(self.app_dir, "portable.txt"))

    def can_install(self):
        return bool(self.frozen) and not self.portable() and sys.platform.startswith("win")

    def current_label(self):
        i = self.info
        return label(f"v{i['version']}" + (f"-teste.{i['build']}" if i["channel"] == "teste" else ""))

    def status(self):
        with self._lock:
            st = dict(self.st)
        ready = self.ready_file()
        st.update(current=self.current_label(), channel=self.info["channel"], build=self.info["build"],
                  repo=self.repo(), auto=self.auto(), beta=self.beta(), can_install=self.can_install(),
                  portable=self.portable(), busy=st["state"] in BUSY, ready=bool(ready),
                  ready_label=label(config.get("update_ready_tag", "")) if ready else "")
        return st

    def _set(self, **kw):
        with self._lock:
            self.st.update(kw)

    # --------------------------------------------------------- procurar --
    def _req(self, url, timeout=20):
        req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": UA})
        return self._open(req, timeout=timeout)

    def check(self):
        """-> Release mais novo do canal, se for mais novo que esta versão; None se já está atualizado."""
        with self._lock:
            if self.st["state"] in BUSY:
                return self.st.get("latest")
            self.st.update(state="checking", msg="Procurando atualizações…")
        try:
            with self._req(API.format(repo=self.repo())) as r:
                rels = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            msg = ("Repositório não encontrado ou privado: as atualizações precisam de Releases públicos."
                   if e.code == 404 else f"O GitHub recusou a consulta agora ({e.code}). Tente mais tarde.")
            self._set(state="error", msg=msg)
            return None
        except (OSError, ValueError):
            self._set(state="error", msg="Não consegui falar com o GitHub agora (sem internet?).")
            return None
        best, best_key = None, None
        for rel in rels if isinstance(rels, list) else []:
            if rel.get("draft") or (rel.get("prerelease") and not self.beta()):
                continue
            key = parse_tag(rel.get("tag_name"))
            asset = next((a for a in rel.get("assets") or [] if SETUP_RE.match(a.get("name", ""))), None)
            if key and asset and (best_key is None or key > best_key):
                best, best_key = (rel, asset), key
        latest = None
        if best and best_key > current_key(self.info):
            rel, asset = best
            latest = {"tag": rel["tag_name"], "label": label(rel["tag_name"]), "test": bool(rel.get("prerelease")),
                      "notes": (rel.get("body") or "")[:4000], "page": rel.get("html_url", ""),
                      "name": asset["name"], "url": asset["browser_download_url"],
                      "size": int(asset.get("size") or 0), "digest": (asset.get("digest") or "").lower()}
        self._set(state="available" if latest else "uptodate", latest=latest, checked=time.time(),
                  msg=f"Nova versão: {latest['label']}" if latest else "Você está na versão mais nova.")
        return latest

    # ----------------------------------------------------------- baixar --
    def ready_file(self):
        p = config.get("update_ready_file")
        if not p or not os.path.isfile(p):
            return None
        k = parse_tag(config.get("update_ready_tag"))
        return p if k and k > current_key(self.info) else None

    def download(self, latest=None):
        latest = latest or self.st.get("latest")
        if not latest:
            return False
        with self._lock:
            if self.st["state"] in ("downloading", "verifying", "installing"):
                return False
            self.st["state"] = "downloading"
        threading.Thread(target=self._download, args=(latest,), daemon=True, name="update-dl").start()
        return True

    def _download(self, latest):
        os.makedirs(self.dir, exist_ok=True)
        final = os.path.join(self.dir, os.path.basename(latest["name"]))
        part = final + ".part"
        try:
            if not latest["digest"].startswith("sha256:"):
                raise IOError("o GitHub não informou o SHA-256 do instalador; baixe pela página do Release")
            self._set(state="downloading", done=0, total=latest["size"], msg=f"Baixando o PhysicFlix {latest['label']}…")
            h = hashlib.sha256()
            with self._req(latest["url"], timeout=60) as r, open(part, "wb") as f:
                done = 0
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    self._set(done=done)
            if latest["size"] and os.path.getsize(part) != latest["size"]:
                raise IOError("download incompleto")
            self._set(state="verifying", msg="Conferindo o arquivo…")
            if h.hexdigest() != latest["digest"][7:]:
                raise IOError("o arquivo veio diferente do publicado (SHA-256)")
            os.replace(part, final)
            for old in os.listdir(self.dir):  # guarda só o instalador novo
                p = os.path.join(self.dir, old)
                if p != final and SETUP_RE.match(old):
                    try:
                        os.remove(p)
                    except OSError:
                        pass
            config.update(update_ready_file=final, update_ready_tag=latest["tag"])
            self._set(state="ready", msg=f"PhysicFlix {latest['label']} pronto para instalar.")
        except Exception as e:  # rede, disco cheio, hash…
            try:
                os.remove(part)
            except OSError:
                pass
            self._set(state="error", msg=f"Não consegui baixar a atualização ({e}).")

    # ---------------------------------------------------------- instalar --
    def install(self):
        exe = self.ready_file()
        if not exe:
            return False, "Nenhuma atualização baixada."
        if not self.can_install():
            return False, "Esta cópia (portátil ou rodando pelo código) não se atualiza sozinha. Baixe a versão nova na página do Release."
        all_users = "program files" in self.app_dir.lower()
        args = [exe, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/update=1",
                "/ALLUSERS" if all_users else "/CURRENTUSER", f"/DIR={self.app_dir}"]
        extra = self.relaunch_args()
        if extra:
            args.append(f"/relaunch={extra}")
        try:
            self._popen(args, close_fds=True, creationflags=0x00000008 | 0x00000200)  # DETACHED | NEW_GROUP
        except OSError as e:
            return False, f"Não consegui abrir o instalador: {e}"
        config.update(update_ready_file=None)
        self._set(state="installing", msg="Instalando a atualização. O PhysicFlix vai reabrir sozinho.")
        threading.Timer(1.2, self.quit).start()
        return True, ""

    # --------------------------------------------------------- automático --
    def start(self, wait=20):
        """Procura alguns segundos depois de abrir e a cada 6 h; no modo automático já baixa."""
        if self._started:
            return
        self._started = True

        def loop():
            time.sleep(wait)
            while True:
                if self.auto():
                    latest = self.check()
                    if latest and self.can_install():
                        if not (self.ready_file() and config.get("update_ready_tag") == latest["tag"]):
                            self.download(latest)
                time.sleep(CHECK_EVERY)
        threading.Thread(target=loop, daemon=True, name="update-check").start()


updater = Updater()
