"""fullscreen.py — Mantém a janela em tela cheia cobrindo o monitor inteiro (Windows).

A tela cheia do pywebview no Windows é uma janela sem borda maximizada. Em PCs ligados na TV ela pode
"escapar" (a TV troca de resolução depois do login, por exemplo). Enquanto a tela cheia estiver ligada, um
vigia confere a cada 2 s se a janela cobre o monitor dela e, se não cobrir, ajusta posição e tamanho.

Cuidados para não travar a interface:
  - o identificador da janela (HWND) é achado pela API do Windows (EnumWindows), sem tocar nos objetos .NET
    da janela fora da thread dela;
  - o ajuste é assíncrono (SWP_ASYNCWINDOWPOS): o vigia nunca fica esperando a janela responder.
"""

import ctypes
import os
import threading
import time

SWP_FLAGS = 0x0004 | 0x0010 | 0x0200 | 0x4000  # NOZORDER | NOACTIVATE | NOOWNERZORDER | ASYNCWINDOWPOS
_u32 = None


def _user32():
    """Cópia própria da user32 (tipos declarados aqui não mexem na ctypes.windll usada pelo pywebview)."""
    global _u32
    if _u32 is None:
        from ctypes import wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], ctypes.c_void_p
        u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
        u.IsWindow.argtypes = u.IsIconic.argtypes = u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, wintypes.UINT]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        _u32 = u
    return _u32


def find_hwnd(title):
    """Janela visível deste processo com esse título."""
    from ctypes import wintypes
    u = _user32()
    pid = os.getpid()
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        owner = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, buf, 256)
            if buf.value == title:
                found.append(hwnd)
                return False
        return True
    u.EnumWindows(proto(cb), 0)
    return found[0] if found else None


class Guard:
    def __init__(self, title, is_full, interval=2.0, alive=None):
        self.title, self.is_full, self.interval = title, is_full, interval
        self.alive = alive or (lambda: True)  # interface travada: não fica brigando com o Windows
        self.hwnd = None

    def fix(self):
        from ctypes import wintypes

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]
        if not self.is_full() or not self.alive():
            return False
        u = _user32()
        if not self.hwnd or not u.IsWindow(self.hwnd):
            self.hwnd = find_hwnd(self.title)
            if not self.hwnd:
                return False
        h = wintypes.HWND(self.hwnd)
        if u.IsIconic(h) or not u.IsWindowVisible(h):  # minimizada de propósito
            return False
        mon = u.MonitorFromWindow(h, 2)
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not mon or not u.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return False
        wr = wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(wr))
        m = mi.rcMonitor
        if (wr.left, wr.top, wr.right, wr.bottom) == (m.left, m.top, m.right, m.bottom):
            return False
        u.SetWindowPos(h, None, m.left, m.top, m.right - m.left, m.bottom - m.top, SWP_FLAGS)
        return True

    def start(self):
        if os.name != "nt":
            return

        def loop():
            while True:
                time.sleep(self.interval)
                try:
                    self.fix()
                except Exception:
                    pass
        threading.Thread(target=loop, daemon=True, name="fullscreen-guard").start()
