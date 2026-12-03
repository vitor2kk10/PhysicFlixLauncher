"""network.py — Compartilhar pastas de filmes na rede de casa (Windows).

Ativar (um pedido de administrador do Windows para todas as pastas escolhidas):
  - cria um compartilhamento SMB por pasta: a pasta padrão vira \\\\PC\\PhysicFlix-Filmes e as outras
    \\\\PC\\PhysicFlix-<nome da pasta>. Acesso só para a conta do usuário deste PC (nunca "Todos"),
    em "só leitura" ou "leitura e escrita" (para mandar filmes de outro PC para cá);
  - cria a regra de firewall "PhysicFlix - filmes na rede": TCP 445, só em rede Privada e só para a rede
    local. Em rede Pública nada fica aberto;
  - opcionalmente muda a rede atual de Pública para Privada.
Desativar remove os compartilhamentos escolhidos (e a regra, quando não sobra nenhum).

No outro PC: Explorador de Arquivos -> \\\\NOME-DO-PC\\PhysicFlix-Filmes, entrando com o usuário e a senha da
conta deste PC (conta Microsoft: o e-mail e a senha dela). Para usar filmes de outro PC aqui, adicione o
caminho de rede (\\\\OUTRO-PC\\Pasta) nas pastas de filmes.
"""

import json
import os
import re
import socket
import unicodedata

from . import config, winutil

FW_RULE = "PhysicFlix-Filmes-SMB"
DEFAULT_SHARE = "PhysicFlix-Filmes"

ENABLE_PS1 = r"""
$r = @{ ok = $false; msg = ""; shares = @() }
try {
  $right = $(if ($P.Access -eq "full") { "Full" } else { "Read" })
  foreach ($s in $P.Shares) {
    $ex = Get-SmbShare -Name $s.Name -ErrorAction SilentlyContinue
    if ($ex -and ($ex.Path.TrimEnd('\') -ne $s.Path.TrimEnd('\'))) { throw ("NAME_TAKEN:" + $s.Name) }
    if (-not $ex) {
      if ($right -eq "Full") { New-SmbShare -Name $s.Name -Path $s.Path -FullAccess $P.User -Description "PhysicFlix" | Out-Null }
      else { New-SmbShare -Name $s.Name -Path $s.Path -ReadAccess $P.User -Description "PhysicFlix" | Out-Null }
    } else {
      Revoke-SmbShareAccess -Name $s.Name -AccountName $P.User -Force -ErrorAction SilentlyContinue | Out-Null
      Grant-SmbShareAccess -Name $s.Name -AccountName $P.User -AccessRight $right -Force | Out-Null
    }
    $r.shares += $s.Name
  }
  if ([int]$P.Private -eq 1) {
    Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' } |
      ForEach-Object { Set-NetConnectionProfile -InterfaceIndex $_.InterfaceIndex -NetworkCategory Private }
  }
  if (-not (Get-NetFirewallRule -Name $P.Rule -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -Name $P.Rule -DisplayName "PhysicFlix - filmes na rede (SMB)" -Direction Inbound -Protocol TCP `
      -LocalPort 445 -Profile Private -RemoteAddress LocalSubnet -Action Allow | Out-Null
  }
  $r.ok = $true
} catch { $r.msg = $_.Exception.Message }
$r | ConvertTo-Json -Compress | Set-Content -Path $Out -Encoding UTF8
"""

DISABLE_PS1 = r"""
$r = @{ ok = $false; msg = "" }
try {
  foreach ($n in $P.Names) { Remove-SmbShare -Name $n -Force -ErrorAction SilentlyContinue }
  if ([int]$P.DropRule -eq 1) { Remove-NetFirewallRule -Name $P.Rule -ErrorAction SilentlyContinue }
  $r.ok = $true
} catch { $r.msg = $_.Exception.Message }
$r | ConvertTo-Json -Compress | Set-Content -Path $Out -Encoding UTF8
"""


class NetError(Exception):
    pass


def supported():
    return winutil.IS_WIN


def computer():
    return os.environ.get("COMPUTERNAME") or socket.gethostname()


def user():
    dom, usr = os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME", "")
    return f"{dom}\\{usr}" if dom and usr else usr


def addresses():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith(("127.", "169.254.")):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


def _key(p):
    return os.path.normcase(os.path.normpath(p or "")).rstrip("\\/")


def is_network_path(p):
    return (p or "").startswith(("\\\\", "//"))


def candidates():
    """Pastas que podem ser compartilhadas: a padrão do PhysicFlix e as pastas extras deste PC."""
    out = [{"path": os.path.normpath(config.DEFAULT_MOVIES_DIR), "default": True}]
    for f in config.get("movie_folders") or []:
        if f and not is_network_path(f) and _key(f) not in {_key(o["path"]) for o in out}:
            out.append({"path": os.path.normpath(f), "default": False})
    return out


def _share_name(path, default, taken):
    if default:
        base = DEFAULT_SHARE
    else:
        leaf = os.path.basename(os.path.normpath(path)) or os.path.splitdrive(path)[0].rstrip(":") or "Pasta"
        leaf = unicodedata.normalize("NFKD", leaf).encode("ascii", "ignore").decode()
        leaf = re.sub(r"[^A-Za-z0-9._-]+", "-", leaf).strip("-.") or "Pasta"
        base = f"PhysicFlix-{leaf}"[:60]
    name, n = base, 2
    while name.casefold() in taken:
        name = f"{base}-{n}"
        n += 1
    return name


def system_shares():
    """{nome: caminho} dos compartilhamentos do Windows (Get-SmbShare não precisa de administrador)."""
    code, out, _ = winutil.ps("Get-SmbShare | Where-Object { -not $_.Special } | Select-Object Name,Path | ConvertTo-Json -Compress")
    if code != 0:
        return None
    if not out:
        return {}
    try:
        data = json.loads(out)
    except ValueError:
        return None
    data = data if isinstance(data, list) else [data]
    return {d.get("Name", ""): d.get("Path", "") for d in data if d.get("Name")}


def public_network():
    code, out, _ = winutil.ps("(Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' } | Measure-Object).Count")
    return code == 0 and out.strip().isdigit() and int(out.strip()) > 0


def status():
    pc = computer()
    base = {"supported": supported(), "computer": pc, "user": user(), "ips": addresses(),
            "access": config.get("net_access", "full")}
    if not supported():
        return {**base, "folders": [], "public": False, "known": False}
    sys_shares = system_shares()
    saved = config.get("net_shares") or {}
    folders = []
    for c in candidates():
        name = None
        if sys_shares is not None:
            name = next((n for n, p in sys_shares.items() if _key(p) == _key(c["path"])), None)
        else:  # não deu para consultar o Windows: confia no que o PhysicFlix guardou
            name = saved.get(_key(c["path"]))
        folders.append({**c, "exists": os.path.isdir(c["path"]), "shared": bool(name), "name": name,
                        "unc": f"\\\\{pc}\\{name}" if name else ""})
    return {**base, "folders": folders, "public": public_network(), "known": sys_shares is not None}


def enable(paths, access="full", make_private=False):
    if not supported():
        raise NetError("Compartilhar na rede só funciona no Windows.")
    cand = {_key(c["path"]): c for c in candidates()}
    chosen = [cand[_key(p)] for p in paths or [] if _key(p) in cand]
    if not chosen:
        raise NetError("Escolha ao menos uma pasta de filmes deste PC.")
    for c in chosen:
        if c["default"]:
            os.makedirs(c["path"], exist_ok=True)
        if not os.path.isdir(c["path"]):
            raise NetError(f"Pasta não encontrada: {c['path']}")
    sys_shares = system_shares() or {}
    taken = {n.casefold() for n in sys_shares}
    shares = []
    for c in chosen:
        existing = next((n for n, p in sys_shares.items() if _key(p) == _key(c["path"])), None)
        name = existing or _share_name(c["path"], c["default"], taken)
        taken.add(name.casefold())
        shares.append({"Name": name, "Path": c["path"]})
    access = "full" if access == "full" else "read"
    res, err = winutil.run_ps_as_admin(ENABLE_PS1, {"Shares": shares, "User": user(), "Access": access,
                                                     "Private": 1 if make_private else 0, "Rule": FW_RULE})
    if res is None:
        raise NetError(err)
    if not res.get("ok"):
        msg = res.get("msg") or "Não consegui criar o compartilhamento."
        if msg.startswith("NAME_TAKEN:"):
            msg = f"Já existe outro compartilhamento chamado “{msg[11:]}” neste PC."
        raise NetError(msg)
    saved = dict(config.get("net_shares") or {})
    for s in shares:
        saved[_key(s["Path"])] = s["Name"]
    config.update(net_shares=saved, net_access=access)
    pc = computer()
    return [f"\\\\{pc}\\{s['Name']}" for s in shares]


def disable(paths=None):
    if not supported():
        raise NetError("Só funciona no Windows.")
    st = status()
    shared = [f for f in st["folders"] if f["shared"]]
    keys = {_key(p) for p in paths} if paths else None
    drop = [f for f in shared if keys is None or _key(f["path"]) in keys]
    if not drop:
        return []
    remaining = len(shared) - len(drop)
    res, err = winutil.run_ps_as_admin(DISABLE_PS1, {"Names": [f["name"] for f in drop], "Rule": FW_RULE,
                                                      "DropRule": 0 if remaining else 1})
    if res is None:
        raise NetError(err)
    if not res.get("ok"):
        raise NetError(res.get("msg") or "Não consegui remover o compartilhamento.")
    saved = dict(config.get("net_shares") or {})
    for f in drop:
        saved.pop(_key(f["path"]), None)
    config.update(net_shares=saved)
    return [f["name"] for f in drop]
