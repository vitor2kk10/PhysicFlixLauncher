"""fullscreen.py — Mantém a janela em tela cheia cobrindo o monitor inteiro (Windows).

A tela cheia do pywebview no Windows é uma janela sem borda maximizada. Em PCs ligados na TV ela pode
"escapar": a TV troca de resolução logo depois do login, a janela é criada antes de a tela estar pronta,
ou outra janela pede para restaurá-la. Enquanto a tela cheia estiver ligada, um vigia confere a cada 1,5 s
se a janela cobre o monitor dela e, se não cobrir, ajusta posição e tamanho sem mudar a ordem das janelas.
"""

import ctypes
import os
import threading
import time

GWL_STYLE = -16
WS_CAPTION, WS_THICKFRAME = 0x00C00000, 0x00040000
SWP_FLAGS = 0x0004 | 0x0010 | 0x0020 | 0x0200  # NOZORDER | NOACTIVATE | FRAMECHANGED | NOOWNERZORDER


def _hwnd(window):
    try:
        h = window.native.Handle
        return int(h.ToInt64()) if hasattr(h, "ToInt64") else int(h)
    except Exception:
        return None


class Guard:
    def __init__(self, window, is_full, interval=1.5):
        self.window, self.is_full, self.interval = window, is_full, interval
        self._api = None

    def _user32(self):
        if self._api:
            return self._api
        from ctypes import wintypes

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]
        u = ctypes.windll.user32
        vp = ctypes.c_void_p
        u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [vp, wintypes.DWORD], vp
        u.GetMonitorInfoW.argtypes, u.GetMonitorInfoW.restype = [vp, ctypes.POINTER(MONITORINFO)], wintypes.BOOL
        u.GetWindowRect.argtypes, u.GetWindowRect.restype = [vp, ctypes.POINTER(wintypes.RECT)], wintypes.BOOL
        u.IsIconic.argtypes = u.IsWindowVisible.argtypes = [vp]
        u.SetWindowPos.argtypes = [vp, vp, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        get = getattr(u, "GetWindowLongPtrW", u.GetWindowLongW)
        put = getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
        get.argtypes, get.restype = [vp, ctypes.c_int], ctypes.c_ssize_t
        put.argtypes, put.restype = [vp, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t
        self._api = (u, get, put, MONITORINFO, wintypes.RECT)
        return self._api

    def fix(self):
        if os.name != "nt" or not self.is_full():
            return False
        hwnd = _hwnd(self.window)
        if not hwnd:
            return False
        u, get, put, MONITORINFO, RECT = self._user32()
        if u.IsIconic(hwnd) or not u.IsWindowVisible(hwnd):  # minimizada de propósito (ex.: VLC na frente)
            return False
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        mon = u.MonitorFromWindow(hwnd, 2)
        if not mon or not u.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return False
        wr = RECT()
        u.GetWindowRect(hwnd, ctypes.byref(wr))
        m = mi.rcMonitor
        target = (m.left, m.top, m.right, m.bottom)
        style = get(hwnd, GWL_STYLE)
        framed = bool(style & (WS_CAPTION | WS_THICKFRAME))
        if (wr.left, wr.top, wr.right, wr.bottom) == target and not framed:
            return False
        if framed:
            put(hwnd, GWL_STYLE, style & ~(WS_CAPTION | WS_THICKFRAME))
        u.SetWindowPos(hwnd, None, m.left, m.top, m.right - m.left, m.bottom - m.top, SWP_FLAGS)
        return True

    def start(self):
        if os.name != "nt":
            return

        def loop():
            while True:
                try:
                    self.fix()
                except Exception:
                    pass
                time.sleep(self.interval)
        threading.Thread(target=loop, daemon=True, name="fullscreen-guard").start()
