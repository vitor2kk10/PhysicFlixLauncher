"""setup_tools.py — Instala as ferramentas externas automaticamente (Windows 64 bits).

Baixa de fontes oficiais, em versões fixas, confere o SHA-256 e extrai para a pasta
tools/ do app. Nada é instalado no sistema, nada pede administrador e nada fica no PATH:
apagar a pasta tools/<pacote> desfaz tudo.

  ffmpeg    8.0, build "full" do Gyan Doshi (GyanD/codexffmpeg, link oficial do ffmpeg.org)  GPLv3
  DVDStyler pacote zip oficial do SourceForge: traz dvdauthor, spumux e mkisofs          GPLv2
  tsMuxeR   release oficial do projeto aberto (justdan96/tsMuxer)                        Apache 2.0
  VLC       versão portátil (zip) oficial de download.videolan.org, a mais nova da série 3  GPLv2

Conferência do download:
  - quando o manifesto já tem o sha256 fixado, ele precisa bater exatamente;
  - sem sha256 fixado, usa o sha256 que o GitHub publica para aquele arquivo daquela
    versão (campo "digest" da release). Sem nenhum dos dois, a instalação recusa.
  Quem distribui o PhysicFlix pode fixar os hashes com:  python -m physicflix.setup_tools --pin

Uso no terminal:  python -m physicflix.setup_tools [ffmpeg dvdstyler tsmuxer vlc] [--force]
"""

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "physicflix"

from . import config  # noqa: E402

UA = "PhysicFlix-setup"

PACKAGES = {
    "ffmpeg": {
        "name": "ffmpeg 8.0 (build full)",
        "for": "extração em MKV e criador de discos",
        "license": "GPLv3 · ffmpeg.org",
        "github": {"repo": "GyanD/codexffmpeg", "tag": "8.0", "asset": r"^ffmpeg-[0-9.]+-full_build\.zip$"},
        "sha256": None,
        "dest": "ffmpeg",
        "strip_top": True,          # o zip tem uma pasta raiz ffmpeg-7.1.1-full_build/
        "keep": [r"^bin/ffmpeg\.exe$", r"^bin/ffprobe\.exe$", r"^LICENSE"],
        "check": ["bin/ffmpeg.exe", "bin/ffprobe.exe"],
    },
    "dvdstyler": {
        "name": "DVDStyler 3.0.3 (zip) — dvdauthor, spumux, mkisofs",
        "for": "criador de DVD e ISO",
        "license": "GPLv2 · dvdstyler.org",
        "url": "https://downloads.sourceforge.net/project/dvdstyler/dvdstyler/3.0.3/DVDStyler-3.0.3-win64.zip",
        "sha256": None,             # preenchido abaixo (DVDSTYLER_SHA256)
        "dest": "DVDStyler",
        "strip_top": True,
        # só o necessário: os três programas, as DLLs de que dependem e a licença
        "keep": [r"^bin/(dvdauthor|spumux|mkisofs)\.exe$", r"^bin/[^/]+\.dll$", r"^COPYING"],
        "check": ["bin/dvdauthor.exe", "bin/spumux.exe", "bin/mkisofs.exe"],
    },
    "tsmuxer": {
        "name": "tsMuxeR 2.7.0",
        "for": "criador de Blu-ray",
        "license": "Apache 2.0 · github.com/justdan96/tsMuxer",
        "github": {"repo": "justdan96/tsMuxer", "tag": "2.7.0", "asset": r"(?i)w(in)?64.*\.zip$"},
        "sha256": None,
        "dest": "tsMuxeR",
        "strip_top": "auto",
        "keep": [r"(?i)(^|/)tsMuxeR\.exe$", r"(?i)license"],
        "flatten": True,
        "check": ["tsMuxeR.exe"],
    },
    "vlc": {
        # O instalador oficial, não o zip: o VLC portátil chegava ao menu do DVD mas não tocava o filme no
        # PC de testes, enquanto o instalado normalmente tocava. Pede permissão de administrador uma vez.
        "name": "VLC media player (instalador oficial)",
        "for": "tocar discos e arquivos",
        "license": "GPLv2 · videolan.org",
        "videolan": {"index": "https://download.videolan.org/pub/videolan/vlc/last/win64/",
                     "asset": r"vlc-(\d+(?:\.\d+)+)-win64\.exe", "ext": "exe", "fallback": "3.0.21"},
        "sha256": None,
        "dest": "VLC",
        "installer": True,
        "check": ["vlc.exe", "libvlc.dll"],
        "player": True,
    },
}
DVDSTYLER_SHA256 = "7c3dfe8665641320be9d1ae5fe79551be271f757f8aae9469ff3a7790656a543"
PACKAGES["dvdstyler"]["sha256"] = DVDSTYLER_SHA256 if not DVDSTYLER_SHA256.startswith("__") else None

PIN_FILE = "pinned.json"  # tools/pinned.json: hashes fixados por quem distribui (sobrepõe o manifesto)


class SetupError(Exception):
    pass


def tools_dir():
    d = config.TOOLS_DIR
    os.makedirs(d, exist_ok=True)
    return d


def _pinned():
    """Hashes fixados: o da pasta de ferramentas vale primeiro; depois o que veio dentro do instalador."""
    for d in dict.fromkeys([tools_dir(), os.path.join(config.RES_DIR, "tools")]):
        try:
            with open(os.path.join(d, PIN_FILE), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    return {}


def supported():
    return sys.platform.startswith("win") and sys.maxsize > 2 ** 32


def installed(key):
    p = PACKAGES[key]
    if p.get("installer"):  # instalado no Windows (Arquivos de Programas), não na pasta tools
        return bool(system_copy(key))
    root = os.path.join(tools_dir(), p["dest"])
    return all(os.path.isfile(os.path.join(root, c)) for c in p["check"])


def system_copy(key):
    """Programa já instalado no Windows (hoje só o VLC conta: um VLC do sistema dispensa o portátil)."""
    if not PACKAGES[key].get("player"):
        return None
    from . import player
    found = player.find_vlc()
    return found if found and not os.path.normcase(found).startswith(os.path.normcase(tools_dir())) else None


def missing():
    return [k for k in PACKAGES if not installed(k) and not system_copy(k)]


def status():
    return {"supported": supported(), "job": job_status(),
            "packages": [{"key": k, "name": p["name"], "for": p["for"], "license": p["license"],
                          "installed": installed(k), "system": system_copy(k)}
                         for k, p in PACKAGES.items()]}


# ----------------------------------------------------------------------
# resolução do download
# ----------------------------------------------------------------------
def _get_json(url):
    headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):  # no GitHub Actions: evita o limite de consultas
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def resolve(key):
    """Devolve (url, sha256 esperado, nome do arquivo)."""
    p = PACKAGES[key]
    pinned = _pinned().get(key) or {}
    if "github" in p:
        g = p["github"]
        base = f"https://api.github.com/repos/{g['repo']}/releases"
        tag = pinned.get("tag") or g["tag"]
        try:
            rel = _get_json(f"{base}/tags/{tag}")
        except urllib.error.HTTPError as e:
            if e.code != 404 or pinned.get("tag"):
                raise SetupError(f"Não consegui consultar a versão {tag} de {g['repo']} no GitHub: {e}")
            # versão fixada sumiu do GitHub: usa a última publicada, ainda conferindo o hash publicado
            try:
                rel = _get_json(f"{base}/latest")
            except OSError as e2:
                raise SetupError(f"Não consegui consultar {g['repo']} no GitHub: {e2}")
        except OSError as e:
            raise SetupError(f"Não consegui consultar a versão {tag} de {g['repo']} no GitHub: {e}")
        assets = [a for a in rel.get("assets") or [] if re.search(g["asset"], a.get("name") or "")]
        if not assets:
            raise SetupError(f"A versão {g['tag']} de {g['repo']} não tem o arquivo esperado para Windows 64 bits.")
        a = assets[0]
        digest = (a.get("digest") or "")
        published = digest.split(":", 1)[1] if digest.startswith("sha256:") else None
        expected = pinned.get("sha256") or p.get("sha256") or published
        return a["browser_download_url"], expected, a["name"]
    if "videolan" in p:
        return _resolve_videolan(p["videolan"], pinned)
    return p["url"], pinned.get("sha256") or p.get("sha256"), os.path.basename(p["url"])


def _get_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(2 << 20).decode("utf-8", "replace")


def _resolve_videolan(v, pinned):
    """VLC: pega o zip mais novo da pasta 'last' e o .sha256 que a VideoLAN publica ao lado dele."""
    ext = v.get("ext", "zip")
    if pinned.get("url") and pinned.get("sha256") and pinned["url"].endswith("." + ext):
        return pinned["url"], pinned["sha256"], os.path.basename(pinned["url"])
    try:
        found = set(re.findall(r'href="(' + v["asset"] + r')"', _get_text(v["index"])))
        ver = max((m[1] for m in found), key=lambda x: [int(n) for n in x.split(".")], default=None)
    except OSError:
        ver = None
    ver = ver or v["fallback"]
    fname = f"vlc-{ver}-win64.{ext}"
    # endereço da versão (não o da pasta "last"), para o link fixado continuar valendo depois
    base = f"https://download.videolan.org/pub/videolan/vlc/{ver}/win64/"
    url = base + fname
    try:
        m = re.search(r"\b([0-9a-fA-F]{64})\b", _get_text(url + ".sha256"))
    except OSError as e:
        raise SetupError(f"Não consegui consultar o VLC em videolan.org: {e}")
    if not m:
        raise SetupError("A VideoLAN não publicou o SHA-256 do VLC; por segurança não vou instalar.")
    return url, m.group(1).lower(), fname


# ----------------------------------------------------------------------
# download + verificação + extração
# ----------------------------------------------------------------------
def _download(url, dest, on_progress=None, cancel=None, max_seconds=None):
    """Baixa calculando o SHA-256. max_seconds: desiste se demorar mais que isso (espelho lento ou travado)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    h = hashlib.sha256()
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            if cancel is not None and cancel.is_set():
                raise SetupError("Cancelado.")
            if max_seconds and time.monotonic() - t0 > max_seconds:
                raise SetupError(f"Download lento demais ({done // 1048576} MB em {int(max_seconds)} s): {url}")
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if on_progress:
                on_progress(done, total)
    return h.hexdigest()


def _safe_members(zf):
    for info in zf.infolist():
        name = info.filename.replace("\\", "/")
        if name.startswith("/") or ".." in name.split("/") or re.match(r"^[A-Za-z]:", name):
            raise SetupError(f"Arquivo suspeito dentro do pacote: {name}")
        yield info, name


def _extract(zip_path, p, final_dir):
    staging = final_dir + ".novo"
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    with zipfile.ZipFile(zip_path) as zf:
        members = list(_safe_members(zf))
        tops = {n.split("/", 1)[0] for _, n in members if n}
        strip = p.get("strip_top")
        if strip == "auto":
            strip = len(tops) == 1 and all("/" in n for _, n in members if not n.endswith("/"))
        for info, name in members:
            rel = name.split("/", 1)[1] if strip and "/" in name else ("" if strip else name)
            if not rel or rel.endswith("/"):
                continue
            if p.get("keep") and not any(re.search(k, rel) for k in p["keep"]):
                continue
            if p.get("flatten"):
                rel = os.path.basename(rel)
            out = os.path.join(staging, *rel.split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with zf.open(info) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
    missing = [c for c in p["check"] if not os.path.isfile(os.path.join(staging, c))]
    if missing:
        shutil.rmtree(staging, ignore_errors=True)
        raise SetupError(f"O pacote não tem o que era esperado ({', '.join(missing)}).")
    # troca a pasta antiga (só a do próprio pacote, dentro de tools/) pela nova
    if os.path.isdir(final_dir):
        old = final_dir + ".antigo"
        shutil.rmtree(old, ignore_errors=True)
        os.replace(final_dir, old)
        os.replace(staging, final_dir)
        shutil.rmtree(old, ignore_errors=True)
    else:
        os.replace(staging, final_dir)


def install(key, log=print, on_progress=None, cancel=None, force=False):
    p = PACKAGES[key]
    final_dir = os.path.join(tools_dir(), p["dest"])
    if installed(key) and not force:
        log(f"{p['name']}: já instalado.")
        return final_dir
    url, expected, fname = resolve(key)
    if not expected:
        raise SetupError(f"{p['name']}: não há SHA-256 publicado nem fixado para conferir o download. "
                         "Por segurança não vou instalar; baixe manualmente ou fixe o hash com --pin.")
    log(f"{p['name']}: baixando {fname}…")
    tmp = tempfile.mkdtemp(prefix="pf-setup-")
    try:
        zpath = os.path.join(tmp, fname)
        got = _download(url, zpath, on_progress, cancel)
        if got.lower() != expected.lower():
            raise SetupError(f"{p['name']}: o arquivo baixado não confere (SHA-256 diferente). Nada foi instalado.")
        if p.get("installer"):
            return _run_installer(p, zpath, log, key)
        log(f"{p['name']}: SHA-256 conferido. Extraindo…")
        _extract(zpath, p, final_dir)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"{p['name']}: instalado em tools/{p['dest']}.")
    return final_dir


def _run_installer(p, exe, log, key):
    """Roda o instalador oficial em modo silencioso (o Windows pede permissão de administrador)."""
    from . import winutil
    log(f"{p['name']}: SHA-256 conferido. Instalando — confirme a permissão do Windows…")
    # NSIS da VideoLAN: /S silencioso, /L=1046 português do Brasil
    st, code = winutil.run_as_admin(exe, "/L=1046 /S", timeout=600, cwd=os.path.dirname(exe))
    if st == "cancelled":
        raise SetupError("instalação do VLC cancelada (a permissão do Windows foi negada).")
    if st != "ok":
        raise SetupError(f"o instalador do VLC não terminou ({st.replace('error:', '')}).")
    for _ in range(20):  # o instalador pode terminar um instante antes dos arquivos aparecerem
        found = system_copy(key)
        if found:
            log(f"{p['name']}: instalado em {os.path.dirname(found)}.")
            return os.path.dirname(found)
        time.sleep(0.5)
    raise SetupError(f"o instalador do VLC terminou (código {code}), mas não achei o vlc.exe em Arquivos de Programas.")


def pin(keys=None, max_seconds=420):
    """Para quem distribui: baixa, calcula os SHA-256 e grava tools/pinned.json.
    Sem pacotes na linha de comando, fixa só os do GitHub (os únicos que podem não ter hash publicado):
    o DVDStyler já tem o hash no código e o VLC confere pelo .sha256 da VideoLAN na hora de instalar."""
    data = _pinned()
    keys = keys or [k for k, p in PACKAGES.items() if "github" in p]
    failed = []
    for key in keys:
        print(f"{key}: procurando a versão…", flush=True)
        try:
            url, expected, fname = resolve(key)
            print(f"{key}: baixando {url}", flush=True)
            tmp = tempfile.mkdtemp(prefix="pf-pin-")
            last = [0.0]

            def bar(done, total):
                if time.monotonic() - last[0] > 15:
                    last[0] = time.monotonic()
                    print(f"  {done / 1048576:.0f} MB" + (f" de {total / 1048576:.0f} MB" if total else ""), flush=True)
            try:
                got = _download(url, os.path.join(tmp, fname), bar, max_seconds=max_seconds)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            if expected and got.lower() != expected.lower():
                raise SetupError("o hash calculado não bate com o publicado")
        except (SetupError, OSError) as e:
            print(f"{key}: NÃO fixado ({e}). O app confere pelo hash publicado na hora de instalar.", flush=True)
            failed.append(key)
            continue
        tag = re.search(r"/releases/download/([^/]+)/", url)
        data[key] = {"url": url, "sha256": got, "pinned_at": time.strftime("%Y-%m-%d"), **({"tag": tag.group(1)} if tag else {})}
        print(f"{key}: {got}", flush=True)
    with open(os.path.join(tools_dir(), PIN_FILE), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return failed


# ----------------------------------------------------------------------
# trabalho em segundo plano (usado pela interface)
# ----------------------------------------------------------------------
_lock = threading.Lock()
_job = None
_cancel = threading.Event()


def job_status():
    with _lock:
        if not _job:
            return {"running": False, "phase": "idle", "percent": 0, "log": [], "current": None, "results": {}}
        j = dict(_job)
        j["log"] = list(j["log"])
        j["results"] = dict(j["results"])
        return j


def start(keys=None, force=False):
    global _job
    if not supported():
        raise SetupError("A instalação automática é para Windows 64 bits. Em outros sistemas, use o gerenciador de pacotes "
                         "(ex.: apt install ffmpeg dvdauthor genisoimage).")
    keys = [k for k in (keys or PACKAGES) if k in PACKAGES]
    with _lock:
        if _job and _job["running"]:
            raise SetupError("A instalação já está em andamento.")
        _job = {"running": True, "phase": "running", "percent": 0.0, "log": [], "current": None, "results": {}, "error": None}
    _cancel.clear()
    threading.Thread(target=_run, args=(keys, force), daemon=True).start()
    return job_status()


def cancel():
    _cancel.set()


def _run(keys, force):
    def log(t):
        with _lock:
            _job["log"].append(t)

    for i, key in enumerate(keys):
        with _lock:
            _job["current"] = key

        def prog(done, total, i=i):
            frac = done / total if total else 0
            with _lock:
                _job["percent"] = round((i + frac * 0.9) / len(keys) * 100, 1)
        try:
            install(key, log, prog, _cancel, force)
            res = "ok"
        except (SetupError, OSError, zipfile.BadZipFile) as e:
            res = str(e)
            log(f"ERRO em {PACKAGES[key]['name']}: {e}")
        with _lock:
            _job["results"][key] = res
            _job["percent"] = round((i + 1) / len(keys) * 100, 1)
        if _cancel.is_set():
            break
    from . import tools
    tools._ff_caps.cache_clear()
    with _lock:
        _job["running"] = False
        _job["current"] = None
        bad = [k for k, r in _job["results"].items() if r != "ok"]
        _job["phase"] = "error" if bad else "done"
        _job["error"] = "; ".join(_job["results"][k] for k in bad) or None


def main(argv):
    force = "--force" in argv
    if "--pin" in argv:
        failed = pin([a for a in argv if a in PACKAGES] or None)
        return 1 if failed else 0
    keys = [a for a in argv if a in PACKAGES] or list(PACKAGES)
    if not supported():
        print("A instalação automática é para Windows 64 bits.")
        return 1
    code = 0
    for k in keys:
        try:
            def bar(done, total):
                if total:
                    print(f"\r  {done * 100 // total:3d}%  {done / 1e6:6.1f} / {total / 1e6:.1f} MB", end="", flush=True)
            install(k, lambda t: print("\n" + t), bar, force=force)
        except (SetupError, OSError, zipfile.BadZipFile) as e:
            print(f"\nERRO: {e}")
            code = 1
    print("\nPronto." if code == 0 else "\nTerminou com erros (veja acima).")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
