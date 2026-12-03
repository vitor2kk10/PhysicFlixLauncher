"""scanner.py — Detecta drives ópticos, discos inseridos e o tipo de mídia.

Windows, Linux e macOS, só com a biblioteca padrão. Além do rótulo, lê o
número de série do volume (Windows) para diferenciar discos com o mesmo
rótulo genérico (ex.: "DVD_VIDEO"), e reconhece DVD (VIDEO_TS) e
Blu-ray (BDMV).
"""

import os
import platform
import re
import string
import subprocess
from dataclasses import dataclass, asdict
from typing import List, Optional


@dataclass
class Disc:
    drive: str
    disc_present: bool
    label: Optional[str] = None
    serial: Optional[str] = None
    disc_type: Optional[str] = None   # 'dvd' | 'bluray' | 'data' | None
    mount_point: Optional[str] = None
    guessed_title: Optional[str] = None


def title_from_label(label: str) -> str:
    """BACK_TO_THE_FUTURE -> 'Back To The Future'."""
    if not label:
        return ""
    cleaned = re.sub(r"[_.]+", " ", label).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if cleaned.isupper() or cleaned.islower():
        cleaned = string.capwords(cleaned)
    return cleaned


def detect_type(root) -> str:
    if not root:
        return None
    try:
        names = {n.upper() for n in os.listdir(root)}
    except OSError:
        return None
    if "BDMV" in names:
        return "bluray"
    if "VIDEO_TS" in names:
        return "dvd"
    return "data"


def _fill(info: Disc, label, root):
    info.label = (label or "").strip() or None
    info.mount_point = root
    info.disc_type = detect_type(root)
    info.guessed_title = title_from_label(info.label) if info.label else None


def _scan_windows() -> List[Disc]:
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.windll.kernel32
    k32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    k32.GetDriveTypeW.restype = wintypes.UINT
    k32.GetVolumeInformationW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.DWORD]
    k32.GetVolumeInformationW.restype = wintypes.BOOL
    k32.SetErrorMode(1)  # sem popup "insira um disco"
    out = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if k32.GetDriveTypeW(root) != 5:  # DRIVE_CDROM
            continue
        vol, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
        serial = wintypes.DWORD(0)
        ok = k32.GetVolumeInformationW(root, vol, 261, ctypes.byref(serial), None, None, fs, 261)
        info = Disc(drive=root, disc_present=bool(ok))
        if ok:
            _fill(info, vol.value, root)
            info.serial = f"{serial.value:08X}" if serial.value else None
        out.append(info)
    return out


def _linux_devices():
    devs = []
    try:
        with open("/proc/sys/dev/cdrom/info", errors="ignore") as f:
            for line in f:
                if line.startswith("drive name:"):
                    devs = [f"/dev/{n}" for n in line.split(":", 1)[1].split()]
    except OSError:
        pass
    for cand in ("/dev/sr0", "/dev/sr1", "/dev/cdrom"):
        if os.path.exists(cand) and os.path.realpath(cand) not in map(os.path.realpath, devs):
            devs.append(cand)
    return devs


def _linux_present(dev):
    import fcntl
    try:
        fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        return fcntl.ioctl(fd, 0x5326, 0x7FFFFFFF) == 4  # CDROM_DRIVE_STATUS == CDS_DISC_OK
    except OSError:
        return False
    finally:
        os.close(fd)


def _linux_label(dev):
    try:
        out = subprocess.run(["lsblk", "-no", "LABEL", dev], capture_output=True, text=True, timeout=5).stdout
        if out.strip():
            return out.strip().splitlines()[0]
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        with open(dev, "rb") as f:
            f.seek(16 * 2048 + 40)
            return f.read(32).decode("ascii", "ignore").strip() or None
    except OSError:
        return None


def _linux_mount(dev):
    real = os.path.realpath(dev)
    try:
        with open("/proc/mounts", errors="ignore") as f:
            for line in f:
                p = line.split()
                if len(p) >= 2 and os.path.realpath(p[0]) == real:
                    return p[1].replace("\\040", " ")
    except OSError:
        pass
    return None


def _scan_linux() -> List[Disc]:
    out = []
    for dev in _linux_devices():
        info = Disc(drive=dev, disc_present=_linux_present(dev))
        if info.disc_present:
            _fill(info, _linux_label(dev), _linux_mount(dev))
        out.append(info)
    return out


def _scan_macos() -> List[Disc]:
    try:
        st = subprocess.run(["drutil", "status"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    if "Type" not in st and "Vendor" not in st:
        return []
    info = Disc(drive="drutil0", disc_present="Name:" in st)
    if info.disc_present:
        m = re.search(r"Name:\s*(.+)", st)
        name = m.group(1).strip() if m else None
        root = os.path.join("/Volumes", name) if name and os.path.isdir(os.path.join("/Volumes", name)) else None
        _fill(info, name, root)
    return [info]


def scan() -> List[dict]:
    system = platform.system()
    fn = {"Windows": _scan_windows, "Linux": _scan_linux, "Darwin": _scan_macos}.get(system)
    if not fn:
        raise RuntimeError(f"Sistema não suportado: {system}")
    return [asdict(d) for d in fn()]


if __name__ == "__main__":
    import json
    print(json.dumps(scan(), indent=2, ensure_ascii=False))
