"""dump/makemkv.py — Motor alternativo: MakeMKV (makemkvcon) instalado no PC.

Só chama o makemkvcon em modo robô (-r) e lê a saída, conforme a
documentação oficial (makemkv.com/developers/usage.txt). Adaptado do
ripper.py da versão 1 do projeto.
"""

import re

from .. import tools

ATTR_TYPE, ATTR_NAME, ATTR_CHAPTERS, ATTR_DURATION = 1, 2, 8, 9
ATTR_SIZE_TEXT, ATTR_SIZE_BYTES, ATTR_LANG, ATTR_TREE, ATTR_VOLUME = 10, 11, 3, 30, 32
ATTR_CODEC_SHORT = 6


def split_fields(text):
    fields, cur, q, i = [], [], False, 0
    esc = {"n": "\n", "r": "\r", "t": "\t"}
    while i < len(text):
        c = text[i]
        if q:
            if c == "\\" and i + 1 < len(text):
                cur.append(esc.get(text[i + 1], text[i + 1]))
                i += 2
                continue
            if c == '"':
                q = False
            else:
                cur.append(c)
        elif c == '"':
            q = True
        elif c == ",":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    fields.append("".join(cur))
    return fields


def parse_line(line):
    head, sep, rest = line.partition(":")
    return (head.strip(), split_fields(rest)) if sep else ("", [])


def _int(v, d=None):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return d


def parse_duration(text):
    parts = [_int(p) for p in str(text or "").strip().split(":")]
    if not parts or any(p is None for p in parts):
        return 0
    s = 0
    for p in parts:
        s = s * 60 + p
    return s


def _loose(t):
    return re.sub(r"[\W_]+", "", t or "").casefold()


def parse_drives(lines):
    out = []
    for line in lines:
        k, f = parse_line(line)
        if k != "DRV" or len(f) < 5:
            continue
        idx, name = _int(f[0]), f[4].strip()
        if idx is None or not name:
            continue
        title = f[5].strip() if len(f) > 5 else ""
        vol = f[6].strip() if len(f) > 6 else ""
        out.append({"index": idx, "name": name, "disc_title": title, "volume": vol, "has_disc": bool(title or vol)})
    return out


def pick_drive(drives, label=None, drive=None):
    present = [d for d in drives if d["has_disc"]]
    key = _loose(label)
    if key:
        exact = [d for d in present if key in (_loose(d["volume"]), _loose(d["disc_title"]))]
        if len(exact) == 1:
            return exact[0]
    letter = drive[:1].upper() if drive and len(drive) >= 2 and drive[1] == ":" else None
    if letter:
        pat = re.compile(r"(^|[^A-Za-z])" + letter + r":", re.I)
        hit = [d for d in present if pat.search(d["volume"]) or pat.search(d["name"])]
        if len(hit) == 1:
            return hit[0]
    return present[0] if len(present) == 1 else None


def parse_disc(lines):
    titles, streams = {}, {}
    for line in lines:
        k, f = parse_line(line)
        if k == "TINFO" and len(f) >= 4:
            tid, attr, val = _int(f[0]), _int(f[1]), f[3]
            if tid is None:
                continue
            t = titles.setdefault(tid, {"id": tid, "name": "", "duration_s": 0, "chapters": 0, "size_bytes": 0,
                                        "audio": [], "subs": []})
            if attr == ATTR_NAME:
                t["name"] = val
            elif attr == ATTR_CHAPTERS:
                t["chapters"] = _int(val, 0)
            elif attr == ATTR_DURATION:
                t["duration_s"] = parse_duration(val)
            elif attr == ATTR_SIZE_BYTES:
                t["size_bytes"] = _int(val, 0)
        elif k == "SINFO" and len(f) >= 5:
            tid, sid, attr, val = _int(f[0]), _int(f[1]), _int(f[2]), f[4]
            s = streams.setdefault((tid, sid), {})
            s[attr] = val
    for (tid, _sid), s in streams.items():
        t = titles.get(tid)
        if not t:
            continue
        kind = s.get(ATTR_TYPE, "")
        entry = {"lang": (s.get(ATTR_LANG) or "")[:3] or None, "format": s.get(ATTR_CODEC_SHORT, "")}
        if kind.lower().startswith("audio"):
            t["audio"].append(entry)
        elif kind.lower().startswith("subtitle"):
            t["subs"].append(entry)
    return [t for _, t in sorted(titles.items()) if t["duration_s"] > 0 or t["size_bytes"] > 0]


def last_messages(lines, limit=3):
    msgs = []
    for line in lines:
        k, f = parse_line(line)
        if k == "MSG" and len(f) >= 4 and f[3].strip() and not f[3].strip().endswith("started"):
            msgs.append(f[3].strip())
    return msgs[-limit:]


def exe():
    return tools.makemkvcon()
