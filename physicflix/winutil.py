"""winutil.py — Coisas do Windows: pedir administrador (UAC), rodar PowerShell e abrir links.

O pedido de administrador usa ShellExecuteExW("runas") preso à janela que está na frente, para o
aviso do UAC não ficar escondido atrás do PhysicFlix em tela cheia. O script PowerShell recebe os
parâmetros em $P (lidos de um params.json) e grava o resultado em $Out (JSON).
"""

import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import webbrowser

IS_WIN = sys.platform.startswith("win")
NOWIN = 0x08000000  # CREATE_NO_WINDOW
ERROR_CANCELLED = 1223


def powershell():
    root = os.environ.get("SystemRoot", r"C:\Windows")
    exe = os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return exe if os.path.isfile(exe) else "powershell"


def ps(command, timeout=20):
    """Roda um comando PowerShell sem janela, sem administrador. -> (código, stdout, stderr)."""
    if not IS_WIN:
        return 1, "", "só no Windows"
    try:
        r = subprocess.run([powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                           capture_output=True, text=True, timeout=timeout, creationflags=NOWIN,
                           encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)


def run_as_admin(file, params="", timeout=300, cwd=None):
    """-> (status, código de saída). status: ok | cancelled | timeout | error:<mensagem>."""
    if not IS_WIN:
        return "error:só funciona no Windows", None
    from ctypes import wintypes

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    shell32, kernel32, user32 = ctypes.windll.shell32, ctypes.windll.kernel32, ctypes.windll.user32
    sei = SEI()
    sei.cbSize = ctypes.sizeof(SEI)
    sei.fMask = 0x40 | 0x100  # NOCLOSEPROCESS | NOASYNC
    sei.hwnd = user32.GetForegroundWindow()
    sei.lpVerb, sei.lpFile, sei.lpParameters = "runas", str(file), params
    sei.lpDirectory = str(cwd) if cwd else None
    sei.nShow = 0
    if not shell32.ShellExecuteExW(ctypes.byref(sei)):
        err = kernel32.GetLastError()
        if err == ERROR_CANCELLED:
            return "cancelled", None
        return f"error:{ctypes.FormatError(err).strip()} ({err})", None
    if not sei.hProcess:
        return "ok", 0
    try:
        if kernel32.WaitForSingleObject(sei.hProcess, int(timeout * 1000)) != 0:
            return "timeout", None
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
        return "ok", code.value
    finally:
        kernel32.CloseHandle(sei.hProcess)


def run_ps_as_admin(script, params, timeout=180):
    """-> (dict do resultado | None, mensagem de erro)."""
    tmp = tempfile.mkdtemp(prefix="physicflix-admin-")
    try:
        with open(os.path.join(tmp, "params.json"), "w", encoding="utf-8") as f:
            json.dump(params, f)
        head = ('$P = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot "params.json") | ConvertFrom-Json\n'
                '$Out = Join-Path $PSScriptRoot "resultado.json"\n')
        with open(os.path.join(tmp, "acao.ps1"), "w", encoding="utf-8-sig") as f:
            f.write(head + script)
        cmd = os.environ.get("ComSpec", r"C:\Windows\System32\cmd.exe")
        inner = (f'"{powershell()}" -NoProfile -ExecutionPolicy Bypass -File "{os.path.join(tmp, "acao.ps1")}" '
                 f'> "{os.path.join(tmp, "saida.log")}" 2>&1')
        status, code = run_as_admin(cmd, f'/c "{inner}"', timeout=timeout, cwd=tmp)
        if status == "cancelled":
            return None, "Cancelado no pedido de administrador do Windows."
        if status == "timeout":
            return None, "O Windows demorou demais para responder."
        if status.startswith("error:"):
            return None, "Não consegui pedir permissão de administrador: " + status[6:]
        try:
            with open(os.path.join(tmp, "resultado.json"), encoding="utf-8-sig") as f:
                return json.load(f), ""
        except (OSError, ValueError):
            try:
                with open(os.path.join(tmp, "saida.log"), encoding="utf-8", errors="replace") as f:
                    out = f.read()[-2000:]
            except OSError:
                out = ""
            last = next((ln.strip() for ln in reversed(out.splitlines()) if ln.strip()), "")
            return None, "O Windows não concluiu a operação." + (f" Detalhe: {last}" if last else "")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def open_url(url):
    """Abre um link http(s) no navegador padrão."""
    if not isinstance(url, str) or not url.startswith(("https://", "http://")):
        return False
    try:
        if IS_WIN:
            os.startfile(url)  # type: ignore[attr-defined]
        else:
            webbrowser.open(url)
        return True
    except OSError:
        return False


def open_folder(path):
    if not path or not os.path.isdir(path):
        return False
    try:
        if IS_WIN:
            os.startfile(path)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except OSError:
        return False
