"""dump/bluray.py — Leitor de estrutura de Blu-ray (BDMV/PLAYLIST/*.mpls).

Lista as playlists (títulos), com duração, capítulos, clipes .m2ts e faixas
de áudio/legenda (tabela STN). Discos sem AACS são extraídos juntando os
clipes com o ffmpeg. Discos com AACS precisam do ffmpeg com libbluray +
libaacs e da base de chaves do próprio usuário, ou do MakeMKV.
"""

import os
import struct

TICKS = 45000.0

STREAM_CODING = {
    0x01: "MPEG-1", 0x02: "MPEG-2", 0x1B: "H.264", 0x20: "H.264 MVC", 0x24: "HEVC", 0xEA: "VC-1",
    0x03: "MP1", 0x04: "MP2", 0x80: "LPCM", 0x81: "AC3", 0x82: "DTS", 0x83: "TrueHD", 0x84: "E-AC3",
    0x85: "DTS-HD HR", 0x86: "DTS-HD MA", 0xA1: "E-AC3", 0xA2: "DTS-HD", 0x90: "PGS", 0x91: "IG", 0x92: "Texto",
}


class BdError(Exception):
    pass


def _u8(b, o): return b[o]
def _u16(b, o): return struct.unpack_from(">H", b, o)[0]
def _u32(b, o): return struct.unpack_from(">I", b, o)[0]


def _find(root, *names):
    cur = root
    for name in names:
        nxt = os.path.join(cur, name)
        if not os.path.exists(nxt):
            try:
                match = [n for n in os.listdir(cur) if n.upper() == name.upper()]
            except OSError:
                return None
            if not match:
                return None
            nxt = os.path.join(cur, match[0])
        cur = nxt
    return cur


def bdmv_dir(root):
    if os.path.basename(root.rstrip("\\/")).upper() == "BDMV":
        return root
    d = _find(root, "BDMV")
    if not d:
        raise BdError("Pasta BDMV não encontrada.")
    return d


def _stream_entry(b, o):
    """Lê stream_entry + stream_attributes. Devolve (info, próximo offset)."""
    elen = b[o]
    etype = b[o + 1]
    pid = None
    if etype == 1:
        pid = _u16(b, o + 2)
    elif etype in (2, 4):
        pid = _u16(b, o + 4)
    elif etype == 3:
        pid = _u16(b, o + 3)
    o += 1 + elen
    alen = b[o]
    coding = b[o + 1]
    lang = None
    if coding in (0x03, 0x04, 0x80, 0x81, 0x82, 0x83, 0x84, 0x85, 0x86, 0xA1, 0xA2):
        lang = b[o + 3:o + 6]
    elif coding in (0x90, 0x91):
        lang = b[o + 2:o + 5]
    elif coding == 0x92:
        lang = b[o + 3:o + 6]
    o += 1 + alen
    if lang is not None:
        try:
            lang = lang.decode("ascii").strip().lower() or None
        except UnicodeDecodeError:
            lang = None
    return {"pid": pid, "coding": coding, "format": STREAM_CODING.get(coding, hex(coding)), "lang": lang}, o


def _stn(b, o):
    length = _u16(b, o)
    end = o + 2 + length
    n_video, n_audio, n_pg, n_ig = b[o + 4], b[o + 5], b[o + 6], b[o + 7]
    n_sa, n_sv, n_pip = b[o + 8], b[o + 9], b[o + 10]
    p = o + 16
    out = {"video": [], "audio": [], "subs": []}
    try:
        for _ in range(n_video):
            s, p = _stream_entry(b, p)
            out["video"].append(s)
        for _ in range(n_audio):
            s, p = _stream_entry(b, p)
            out["audio"].append(s)
        for _ in range(n_pg + n_pip):
            s, p = _stream_entry(b, p)
            if s["coding"] in (0x90, 0x92):
                out["subs"].append(s)
    except (IndexError, struct.error):
        pass
    _ = (n_ig, n_sa, n_sv, end)
    return out


def parse_mpls(data: bytes) -> dict:
    if data[:4] != b"MPLS":
        raise BdError("Playlist inválida.")
    pl = _u32(data, 8)
    marks_at = _u32(data, 12)
    n_items = _u16(data, pl + 6)
    p = pl + 10
    items = []
    streams = None
    for _ in range(n_items):
        length = _u16(data, p)
        q = p + 2
        clip = data[q:q + 5].decode("ascii", "replace")
        flags = _u16(data, q + 9)
        multi_angle = (flags >> 4) & 1
        t_in, t_out = _u32(data, q + 12), _u32(data, q + 16)
        r = q + 32
        if multi_angle:
            n_ang = data[r]
            r += 2 + (n_ang - 1) * 10
        if streams is None:
            try:
                streams = _stn(data, r)
            except (IndexError, struct.error):
                streams = {"video": [], "audio": [], "subs": []}
        items.append({"clip": clip, "in": t_in, "out": t_out})
        p += 2 + length
    # capítulos
    marks = []
    n_marks = _u16(data, marks_at + 4)
    offsets, acc = [], 0.0
    for it in items:
        offsets.append(acc)
        acc += (it["out"] - it["in"]) / TICKS
    for i in range(n_marks):
        o = marks_at + 6 + i * 14
        mtype, item, ts = data[o + 1], _u16(data, o + 2), _u32(data, o + 4)
        if mtype == 1 and item < len(items):
            marks.append(round(offsets[item] + (ts - items[item]["in"]) / TICKS, 3))
    return {"items": items, "duration": acc, "chapters": sorted(set(m for m in marks if m >= 0)),
            "streams": streams or {"video": [], "audio": [], "subs": []}}


def read_disc(root, min_seconds=60) -> dict:
    bdmv = bdmv_dir(root)
    pldir = _find(bdmv, "PLAYLIST")
    stream_dir = _find(bdmv, "STREAM")
    if not pldir:
        raise BdError("Pasta PLAYLIST não encontrada.")
    titles, seen = [], {}
    for name in sorted(os.listdir(pldir)):
        if not name.lower().endswith(".mpls"):
            continue
        try:
            with open(os.path.join(pldir, name), "rb") as f:
                pl = parse_mpls(f.read())
        except (OSError, BdError, IndexError, struct.error):
            continue
        if pl["duration"] < min_seconds:
            continue
        clips = [it["clip"] for it in pl["items"]]
        key = tuple(clips)
        size = 0
        paths = []
        for c in clips:
            path = _find(stream_dir, c + ".m2ts") if stream_dir else None
            if path is None and stream_dir:
                path = _find(stream_dir, c + ".M2TS")
            paths.append(path)
            if path:
                try:
                    size += os.path.getsize(path)
                except OSError:
                    pass
        if key in seen:  # mesma sequência de clipes: playlist duplicada
            continue
        seen[key] = name
        titles.append({
            "id": int(os.path.splitext(name)[0]) if name[:5].isdigit() else len(titles),
            "playlist": name, "duration_s": round(pl["duration"]), "chapters": max(1, len(pl["chapters"])),
            "chapter_times": pl["chapters"], "clips": clips, "clip_paths": paths, "items": pl["items"],
            "size_bytes": size,
            "audio": [{"format": s["format"], "lang": s["lang"], "pid": s["pid"]} for s in pl["streams"]["audio"]],
            "subs": [{"format": s["format"], "lang": s["lang"], "pid": s["pid"]} for s in pl["streams"]["subs"]],
            "video": [{"format": s["format"], "pid": s["pid"]} for s in pl["streams"]["video"]],
        })
    titles.sort(key=lambda t: -t["duration_s"])
    return {"titles": titles, "aacs": bool(_find(root, "AACS")) if os.path.basename(root.rstrip("\\/")).upper() != "BDMV" else False}


def clip_is_encrypted(path) -> bool:
    """Unidade alinhada de 6144 bytes: copy_permission_indicator nos 2 bits altos."""
    try:
        with open(path, "rb") as f:
            head = f.read(192 * 4)
    except OSError:
        return False
    if len(head) < 192:
        return False
    if head[0] & 0xC0:
        return True
    return any(head[i * 192 + 4] != 0x47 for i in range(len(head) // 192))
