"""dump/dvd.py — Leitor de estrutura de DVD-Video (IFO), em Python puro.

Lê VIDEO_TS.IFO e VTS_xx_0.IFO (especificação DVD-Video) para listar
títulos, capítulos, duração, faixas de áudio e legendas, e os setores de
cada célula. Com isso o PhysicFlix extrai o título direto dos VOBs quando
o disco não tem proteção (CSS). Discos protegidos são lidos pelo ffmpeg
(dvdvideo) com a libdvdcss instalada pelo usuário, ou pelo MakeMKV.
"""

import os
import struct

SECTOR = 2048

AUDIO_CODING = {0: "AC3", 2: "MPEG-1", 3: "MPEG-2", 4: "LPCM", 6: "DTS"}
AUDIO_ID_BASE = {0: 0x80, 6: 0x88, 4: 0xA0, 2: 0x1C0, 3: 0x1C0}  # id do ffmpeg por formato


class DvdError(Exception):
    pass


def _u8(b, o): return b[o]
def _u16(b, o): return struct.unpack_from(">H", b, o)[0]
def _u32(b, o): return struct.unpack_from(">I", b, o)[0]


def _bcd(x):
    return (x >> 4) * 10 + (x & 0x0F)


def bcd_time(b, o) -> float:
    """Tempo BCD do DVD (hh mm ss ff + taxa de quadros nos 2 bits altos de ff)."""
    h, m, s, f = b[o], b[o + 1], b[o + 2], b[o + 3]
    fps = {1: 25.0, 3: 29.97}.get(f >> 6, 25.0)
    return _bcd(h) * 3600 + _bcd(m) * 60 + _bcd(s) + _bcd(f & 0x3F) / fps


def _lang(b, o):
    code = b[o:o + 2]
    if code in (b"\x00\x00", b"\xff\xff") or not all(32 < c < 127 for c in code):
        return None
    return code.decode("ascii").lower()


def _find(root, name):
    """Procura arquivo ignorando maiúsculas (discos montados no Linux)."""
    path = os.path.join(root, name)
    if os.path.exists(path):
        return path
    try:
        for n in os.listdir(root):
            if n.upper() == name.upper():
                return os.path.join(root, n)
    except OSError:
        pass
    return None


def video_ts_dir(root):
    if os.path.basename(root.rstrip("\\/")).upper() == "VIDEO_TS":
        return root
    d = _find(root, "VIDEO_TS")
    if not d or not os.path.isdir(d):
        raise DvdError("Pasta VIDEO_TS não encontrada.")
    return d


def _read_ifo(vdir, name):
    path = _find(vdir, name) or _find(vdir, name.replace(".IFO", ".BUP"))
    if not path:
        raise DvdError(f"{name} não encontrado.")
    with open(path, "rb") as f:
        return f.read()


def _audio_attrs(vts):
    n = min(_u16(vts, 0x202), 8)
    out = []
    for i in range(n):
        o = 0x204 + i * 8
        coding = vts[o] >> 5
        out.append({"coding": coding, "format": AUDIO_CODING.get(coding, "?"),
                    "lang": _lang(vts, o + 2) if (vts[o] >> 2) & 3 == 1 else None,
                    "channels": (vts[o + 1] & 7) + 1})
    return out


def _sub_attrs(vts):
    n = min(_u16(vts, 0x254), 32)
    return [{"lang": _lang(vts, 0x256 + i * 6 + 2) if vts[0x256 + i * 6] & 3 == 1 else None} for i in range(n)]


def _pgc(vts, base):
    nprog, ncell = vts[base + 2], vts[base + 3]
    duration = bcd_time(vts, base + 4)
    audio_ctl = []
    for i in range(8):
        w = _u16(vts, base + 0x0C + i * 2)
        audio_ctl.append((w >> 8) & 7 if w & 0x8000 else None)
    sub_ctl = []
    for i in range(32):
        o = base + 0x1C + i * 4
        sub_ctl.append({"43": vts[o] & 0x1F, "wide": vts[o + 1] & 0x1F} if vts[o] & 0x80 else None)
    palette = [vts[base + 0xA4 + i * 4 + 1: base + 0xA4 + i * 4 + 4] for i in range(16)]
    off_prog, off_cell = _u16(vts, base + 0xE6), _u16(vts, base + 0xE8)
    programs = [vts[base + off_prog + i] for i in range(nprog)] if off_prog else []
    cells = []
    if off_cell:
        for i in range(ncell):
            o = base + off_cell + i * 24
            cells.append({
                "block_mode": vts[o] >> 6, "block_type": (vts[o] >> 4) & 3,
                "duration": bcd_time(vts, o + 4),
                "first": _u32(vts, o + 8), "last": _u32(vts, o + 0x14),
            })
    return {"duration": duration, "audio": audio_ctl, "subs": sub_ctl, "programs": programs,
            "cells": cells, "palette": palette}


def ycrcb_to_rgb(t):
    y, cr, cb = t[0], t[1], t[2]
    r = y + 1.402 * (cr - 128)
    g = y - 0.344136 * (cb - 128) - 0.714136 * (cr - 128)
    b = y + 1.772 * (cb - 128)
    return "%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in (r, g, b))


def read_disc(root) -> dict:
    """Estrutura completa: {'titles': [...], 'aspect', 'standard'}."""
    vdir = video_ts_dir(root)
    vmg = _read_ifo(vdir, "VIDEO_TS.IFO")
    if vmg[:12] != b"DVDVIDEO-VMG":
        raise DvdError("VIDEO_TS.IFO inválido.")
    tt = _u32(vmg, 0xC4) * SECTOR
    ntitles = _u16(vmg, tt)
    vts_cache = {}
    titles = []
    for t in range(ntitles):
        e = tt + 8 + t * 12
        angles, nchap, vtsn, ttn = vmg[e + 1], _u16(vmg, e + 2), vmg[e + 6], vmg[e + 7]
        if vtsn not in vts_cache:
            try:
                vts_cache[vtsn] = _read_ifo(vdir, f"VTS_{vtsn:02d}_0.IFO")
            except DvdError:
                vts_cache[vtsn] = None
        vts = vts_cache[vtsn]
        if not vts or vts[:12] != b"DVDVIDEO-VTS":
            continue
        ptt = _u32(vts, 0xC8) * SECTOR
        pgci = _u32(vts, 0xCC) * SECTOR
        nptt_titles = _u16(vts, ptt)
        if ttn < 1 or ttn > nptt_titles:
            continue
        ptt_off = _u32(vts, ptt + 8 + (ttn - 1) * 4)
        pgcn, _pgn = _u16(vts, ptt + ptt_off), _u16(vts, ptt + ptt_off + 2)
        npgc = _u16(vts, pgci)
        if pgcn < 1 or pgcn > npgc:
            continue
        pgc = _pgc(vts, pgci + _u32(vts, pgci + 8 + (pgcn - 1) * 8 + 4))

        # células do ângulo 1 e tempos de início de cada capítulo
        cells, t0, cell_start = [], 0.0, {}
        for i, c in enumerate(pgc["cells"], 1):
            in_angle = c["block_type"] == 1 and c["block_mode"] in (2, 3)  # demais ângulos
            cell_start[i] = t0
            if in_angle:
                continue
            cells.append({"first": c["first"], "last": c["last"]})
            t0 += c["duration"]
        chapters = sorted({round(cell_start.get(p, 0.0), 3) for p in pgc["programs"]})

        aattrs, sattrs = _audio_attrs(vts), _sub_attrs(vts)
        audio = []
        for i, phys in enumerate(pgc["audio"]):
            if phys is None or i >= len(aattrs):
                continue
            a = aattrs[i]
            audio.append({**a, "stream_id": AUDIO_ID_BASE.get(a["coding"], 0x80) + phys})
        subs = []
        wide = (vts[0x200] >> 2) & 3 == 3
        for i, ctl in enumerate(pgc["subs"]):
            if ctl is None or i >= len(sattrs):
                continue
            subs.append({"lang": sattrs[i]["lang"], "stream_id": 0x20 + (ctl["wide"] if wide else ctl["43"])})
        size = sum((c["last"] - c["first"] + 1) * SECTOR for c in cells)
        titles.append({
            "id": t + 1, "vts": vtsn, "ttn": ttn, "duration_s": round(pgc["duration"]),
            "chapters": max(1, nchap), "chapter_times": chapters, "angles": angles,
            "size_bytes": size, "audio": audio, "subs": subs, "cells": cells,
            "palette": [ycrcb_to_rgb(p) for p in pgc["palette"]],
        })
    std = "PAL" if titles and vts_cache.get(titles[0]["vts"]) and (vts_cache[titles[0]["vts"]][0x200] >> 4) & 3 == 1 else "NTSC"
    return {"titles": titles, "standard": std}


class VobReader:
    """Lê setores do conjunto de VOBs de um VTS como se fosse um arquivo só."""

    def __init__(self, root, vtsn):
        vdir = video_ts_dir(root)
        self.parts = []
        for i in range(1, 10):
            p = _find(vdir, f"VTS_{vtsn:02d}_{i}.VOB")
            if not p:
                break
            self.parts.append((p, os.path.getsize(p) // SECTOR))
        if not self.parts:
            raise DvdError(f"VOBs do título (VTS {vtsn}) não encontrados.")
        self._open = None

    def read(self, sector, count):
        out = bytearray()
        while count > 0:
            base = 0
            for path, n in self.parts:
                if sector < base + n:
                    break
                base += n
            else:
                break
            local = sector - base
            take = min(count, n - local)
            if not self._open or self._open[0] != path:
                if self._open:
                    self._open[1].close()
                self._open = (path, open(path, "rb"))
            f = self._open[1]
            f.seek(local * SECTOR)
            data = f.read(take * SECTOR)
            out += data
            if len(data) < take * SECTOR:
                break
            sector += take
            count -= take
        return bytes(out)

    def close(self):
        if self._open:
            self._open[1].close()
            self._open = None


def is_scrambled(sector: bytes) -> bool:
    """Setor com CSS: bits de scrambling do PES (byte 0x14) ligados."""
    return len(sector) > 0x14 and sector[:4] == b"\x00\x00\x01\xba" and (sector[0x14] & 0x30) != 0


def title_is_scrambled(root, title) -> bool:
    r = VobReader(root, title["vts"])
    try:
        for c in title["cells"][:3]:
            for s in range(c["first"], min(c["last"] + 1, c["first"] + 64)):
                if is_scrambled(r.read(s, 1)):
                    return True
        return False
    finally:
        r.close()
