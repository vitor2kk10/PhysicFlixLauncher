"""naming.py — Palpites a partir de rótulos de disco e nomes de arquivo.

São só sugestões para pré-preencher a identificação; o usuário confirma.
"""

import re
import string

_SEASON = [
    re.compile(r'(?P<season>\d{1,2})\s*[ªa]?\s*temp(?:orada)?', re.I),
    re.compile(r'temp(?:orada)?\s*0*(?P<season>\d{1,2})', re.I),
    re.compile(r'\bseason\s*0*(?P<season>\d{1,2})', re.I),
    re.compile(r'\bs0*(?P<season>\d{1,2})(?!\d)', re.I),
]
_DISC = [
    re.compile(r'disco\w*\s*0*(?P<disc>\d{1,2})?', re.I),
    re.compile(r'disc\w*\s*0*(?P<disc>\d{1,2})?', re.I),
    re.compile(r'\bd0*(?P<disc>\d{1,2})\b', re.I),
]
_SERIES_HINT = re.compile(r'temp|season|epis', re.I)


def _clean(text):
    text = re.sub(r'[_\-.]+', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip(' -')
    if text.isupper() or text.islower():
        text = string.capwords(text)
    return text


def guess_disc(label: str) -> dict:
    """Rótulo -> {is_series, name, season, disc}."""
    if not label:
        return {"is_series": False, "name": None, "season": None, "disc": None}
    rest = re.sub(r'\s+', ' ', re.sub(r'[_\-]+', ' ', label)).strip()
    season = disc = None
    for p in _SEASON:
        m = p.search(rest)
        if m:
            season = int(m.group("season"))
            rest = rest[:m.start()] + rest[m.end():]
            break
    for p in _DISC:
        m = p.search(rest)
        if m:
            disc = int(m.group("disc")) if m.group("disc") else 1
            rest = rest[:m.start()] + rest[m.end():]
            break
    name = _clean(rest) if rest.strip(' -_') else None
    return {"is_series": season is not None or bool(_SERIES_HINT.search(label)),
            "name": name or None, "season": season, "disc": disc}


_JUNK = re.compile(
    r'\b(1080p|720p|2160p|4k|uhd|480p|576p|bluray|blu ray|bdrip|brrip|dvdrip|webrip|web dl|web|hdtv|x264|x265|'
    r'h264|h265|hevc|avc|aac|ac3|dts|dd5 1|5 1|7 1|remux|proper|repack|extended|unrated|dublado|legendado|'
    r'dual audio|dual|nacional|pt br|ptbr|hdr|10bit|yify|rarbg)\b.*$', re.I)
_EP = [
    re.compile(r'\bs(?P<s>\d{1,2})\s*e(?P<e>\d{1,3})\b', re.I),
    re.compile(r'\b(?P<s>\d{1,2})x(?P<e>\d{2,3})\b', re.I),
    re.compile(r'\btemporada\s*(?P<s>\d{1,2}).*?\bep(?:is[oó]dio)?\s*(?P<e>\d{1,3})\b', re.I),
]
_YEAR = re.compile(r'[\(\[\s]((?:19|20)\d{2})[\)\]\s]?')


def parse_filename(filename: str) -> dict:
    """'Matrix.1999.1080p.mkv' -> {title:'Matrix', year:'1999', season:None, episode:None}."""
    base = re.sub(r'\.[A-Za-z0-9]{2,4}$', '', filename)
    text = re.sub(r'[._]+', ' ', base)
    text = re.sub(r'\[[^\]]*\]', ' ', text)
    season = episode = None
    for p in _EP:
        m = p.search(text)
        if m:
            season, episode = int(m.group("s")), int(m.group("e"))
            text = text[:m.start()]
            break
    year = None
    m = None
    for m in _YEAR.finditer(" " + text + " "):
        pass
    if m and m.start() > 2:
        year = m.group(1)
        text = (" " + text + " ")[:m.start()]
    text = _JUNK.sub('', text)
    text = re.sub(r'[\(\)\-]+', ' ', text)
    title = _clean(text) or _clean(base)
    return {"title": title, "year": year, "season": season, "episode": episode}
