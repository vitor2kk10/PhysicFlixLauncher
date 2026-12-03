"""author/dvd.py — Monta um DVD-Vídeo com menus a partir de arquivos de vídeo.

Fluxo (só ferramentas abertas):
  1. ffprobe lê cada vídeo; a taxa de bits sai da capacidade do disco (DVD-5/DVD-9).
  2. ffmpeg converte para MPEG-2 (NTSC ou PAL, 4:3 ou 16:9) com áudio AC-3,
     mantendo as faixas escolhidas e, se pedido, gravando uma legenda na imagem.
  3. Os menus são desenhados pelos templates (Pillow), viram vídeo MPEG-2 e
     recebem os botões com spumux (destaques em cor sólida).
  4. dvdauthor monta a pasta VIDEO_TS; mkisofs/genisoimage/xorriso geram a ISO.

Navegação gravada no disco:
  menu principal  Reproduzir tudo (g0=1) | um botão por vídeo | Cenas
  menus de cenas  6 miniaturas por página, Anterior / Próxima / Voltar
  fim de cada vídeo: se g0==1 segue para o próximo; senão volta ao menu.
"""

import os
import shutil
import subprocess
from xml.sax.saxutils import quoteattr

from PIL import Image

from .. import tools
from . import templates
from .common import CAPACITY, AuthorError, chapter_times, grab_frame, lang2, probe, ts

PER_PAGE = 6
MAX_MAIN_VIDEOS = 5
MENU_STILL_SECONDS = 2
AUDIO_KBPS = lambda ch: 384 if ch > 2 else 192


def std_params(standard):
    if standard == "pal":
        return {"H": 576, "fps": "25", "target": "pal-dvd", "fmt": "PAL", "rate": 25.0}
    return {"H": 480, "fps": "30000/1001", "target": "ntsc-dvd", "fmt": "NTSC", "rate": 29.97}


# ----------------------------------------------------------------------
# plano dos menus (usado na prévia e na gravação)
# ----------------------------------------------------------------------
def plan_menus(proj, videos):
    """videos: [{name, chapters:[s], thumbs:[PIL|None] (opcional), cover:PIL|None}].
    Devolve páginas [{spec, cmds:[...], key}] na ordem dos menus do DVD (1 = principal)."""
    menu = proj.get("menu") or {}
    scenes = bool(menu.get("scenes", True))
    n = len(videos)
    pages = [{"key": "main", "spec": None, "cmds": []}]

    # páginas da lista de vídeos (quando são muitos para o menu principal)
    list_pages = []
    if n > MAX_MAIN_VIDEOS:
        for p0 in range(0, n, PER_PAGE):
            list_pages.append({"key": f"list{p0 // PER_PAGE}", "items": list(range(p0, min(n, p0 + PER_PAGE)))})
    # páginas de cenas: cada vídeo em sequência
    scene_pages = []
    if scenes:
        for vi, v in enumerate(videos):
            ch = v["chapters"]
            pages_v = max(1, -(-len(ch) // PER_PAGE))
            for pi in range(pages_v):
                scene_pages.append({"key": f"sc{vi}_{pi}", "video": vi, "page": pi, "pages": pages_v,
                                    "items": list(range(pi * PER_PAGE, min(len(ch), (pi + 1) * PER_PAGE)))})
    first_list = 2
    first_scene = first_list + len(list_pages)

    # menu principal
    main_labels, main_cmds = [], []
    if n == 1:
        main_labels.append(menu.get("play_label") or "Assistir")
        main_cmds.append("g0=0; jump title 1;")
    else:
        main_labels.append("Reproduzir tudo")
        main_cmds.append("g0=1; jump title 1;")
        if list_pages:
            main_labels.append("Vídeos")
            main_cmds.append(f"jump menu {first_list};")
        else:
            for i, v in enumerate(videos):
                main_labels.append(v["name"])
                main_cmds.append(f"g0=0; jump title {i + 1};")
    if scene_pages:
        main_labels.append("Cenas")
        main_cmds.append(f"jump menu {first_scene};")
    pages[0]["spec"] = {"kind": "main", "title": proj.get("title") or proj.get("name") or "Meu disco",
                        "subtitle": proj.get("subtitle") or "", "buttons": main_labels}
    pages[0]["cmds"] = main_cmds

    def nav_for(idx_in_group, count, first_menu):
        labels, cmds = [], []
        if idx_in_group > 0:
            labels.append("Anterior")
            cmds.append(f"jump menu {first_menu + idx_in_group - 1};")
        if idx_in_group < count - 1:
            labels.append("Próxima")
            cmds.append(f"jump menu {first_menu + idx_in_group + 1};")
        labels.append("Voltar")
        cmds.append("jump menu 1;")
        return labels, cmds

    for li, lp in enumerate(list_pages):
        labels = [videos[i]["name"] for i in lp["items"]]
        cmds = [f"g0=0; jump title {i + 1};" for i in lp["items"]]
        nl, nc = nav_for(li, len(list_pages), first_list)
        pages.append({"key": lp["key"], "cmds": cmds + nc, "spec": {
            "kind": "scenes", "heading": "Vídeos", "title": proj.get("title") or "", "buttons": labels,
            "thumbs": [videos[i].get("cover") for i in lp["items"]], "nav": nl,
            "page": f"{li + 1}/{len(list_pages)}" if len(list_pages) > 1 else ""}})

    for si, sp in enumerate(scene_pages):
        v = videos[sp["video"]]
        labels = [f"Cena {c + 1} · {fmt_clock(v['chapters'][c])}" for c in sp["items"]]
        cmds = [f"g0=0; jump title {sp['video'] + 1} chapter {c + 1};" for c in sp["items"]]
        nl, nc = nav_for(si, len(scene_pages), first_scene)
        thumbs = v.get("thumbs") or []
        pages.append({"key": sp["key"], "cmds": cmds + nc, "spec": {
            "kind": "scenes", "heading": "Cenas" if n == 1 else v["name"], "title": proj.get("title") or "",
            "buttons": labels, "thumbs": [thumbs[c] if c < len(thumbs) else None for c in sp["items"]], "nav": nl,
            "page": f"{sp['page'] + 1}/{sp['pages']}" if sp["pages"] > 1 else ""}})
    return pages


def fmt_clock(sec):
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ----------------------------------------------------------------------
# cálculo de taxa de bits
# ----------------------------------------------------------------------
def budget(proj, infos):
    """Taxa de vídeo (kbps) que faz tudo caber no disco escolhido."""
    cap = CAPACITY.get(proj.get("disc_size") or "dvd5", CAPACITY["dvd5"])
    total = sum(i["duration"] for i in infos) or 1
    n_tracks = max(1, max(len(v.get("audio_sel") or [0]) for v in proj["videos"]))
    audio_bits = 0
    for v, info in zip(proj["videos"], infos):
        chans = [info["audio"][a]["channels"] for a in (v.get("audio_sel") or []) if a < len(info["audio"])] or [2]
        while len(chans) < n_tracks:
            chans.append(chans[-1])
        audio_bits += info["duration"] * sum(AUDIO_KBPS(c) for c in chans) * 1000
    menus_bits = 40 * 8 * 1024 * 1024
    kbps = (cap * 8 - audio_bits - menus_bits) / total / 1000 * 0.96
    audio_kbps_max = max(sum(AUDIO_KBPS(c["channels"]) for c in i["audio"][:n_tracks]) if i["audio"] else 192 for i in infos)
    ceiling = min(8000, 9600 - audio_kbps_max)
    return {"video_kbps": int(min(ceiling, kbps)), "fits": kbps >= 1200, "total_s": total,
            "quality": "alta" if kbps >= 6000 else "boa" if kbps >= 4000 else "média" if kbps >= 2500 else "baixa"}


# ----------------------------------------------------------------------
# filtros
# ----------------------------------------------------------------------
def _esc_filter_path(p):
    p = p.replace("\\", "/")
    return p.replace(":", "\\:").replace("'", "\\'")


def video_filter(info, v, logical, out_h, burn=None):
    """Cadeia filter_complex: legenda (opcional) -> pixels quadrados -> caixa no quadro -> 720xH."""
    LW, LH = logical
    vi = info["video"]
    parts = []
    src = "[0:v:0]"
    if burn is not None:
        sub = info["subtitle"][burn]
        if sub.get("image"):
            parts.append(f"[0:v:0][0:s:{sub['n']}]overlay=(W-w)/2:(H-h)[sb]")
            src = "[sb]"
        else:
            parts.append(f"[0:v:0]subtitles=filename='{_esc_filter_path(info['path'])}':si={sub['n']}[sb]")
            src = "[sb]"
    chain = []
    if vi.get("field_order") in ("tt", "bb", "tb", "bt"):
        chain.append("yadif")
    # tamanho na proporção de exibição, dentro do quadro lógico (pixels quadrados)
    a = vi.get("aspect") or 16 / 9
    if a >= LW / LH:
        w, h = LW, min(LH, int(LW / a) // 2 * 2)
    else:
        w, h = min(LW, int(LH * a) // 2 * 2), LH
    chain.append(f"scale={w}:{h}")
    chain.append("setsar=1")
    chain.append(f"pad={LW}:{LH}:(ow-iw)/2:(oh-ih)/2:black")
    chain.append(f"scale=720:{out_h}")
    chain.append("setsar=1")
    parts.append(src + ",".join(chain) + "[v]")
    return ";".join(parts)


# ----------------------------------------------------------------------
# gravação
# ----------------------------------------------------------------------
def build(job, proj, infos, workdir, outdir):
    ff = tools.ffmpeg()
    dvdauthor = tools.find("dvdauthor")
    spumux = tools.find("spumux")
    if not dvdauthor or not spumux:
        raise AuthorError("dvdauthor/spumux não encontrados. Coloque-os na pasta tools (veja tools/LEIA-ME.txt).")
    sp = std_params(proj.get("standard"))
    aspect = proj.get("aspect") or "16:9"
    LW, LH = templates.logical_size(aspect, proj.get("standard"))
    H = sp["H"]
    env = dict(os.environ, VIDEO_FORMAT=sp["fmt"])
    menu_on = (proj.get("menu") or {}).get("enabled", True)
    motion = menu_on and (proj.get("menu") or {}).get("motion")
    bud = budget(proj, infos)
    if not bud["fits"]:
        raise AuthorError("Os vídeos não cabem neste disco nem com qualidade mínima. Escolha DVD-9 ou tire algum vídeo.")
    job.log(f"Taxa de vídeo: {bud['video_kbps']} kbps (qualidade {bud['quality']}).")

    weights = [(f"enc{i}", max(1.0, info["duration"])) for i, info in enumerate(infos)]
    tot = sum(w for _, w in weights)
    weights += [("thumbs", tot * 0.02), ("menus", tot * (0.08 if motion else 0.02)), ("author", tot * 0.03),
                ("iso", tot * 0.03 if proj.get("make_iso") else 0)]
    job.plan(weights)

    n_tracks = max(1, max(len(v.get("audio_sel") or [0]) for v in proj["videos"]))
    title_meta = []
    for i, (v, info) in enumerate(zip(proj["videos"], infos)):
        name = v.get("name") or os.path.splitext(os.path.basename(v["path"]))[0]
        job.stage(f"enc{i}", f"Convertendo vídeo {i + 1} de {len(infos)}: {name}")
        out = os.path.join(workdir, f"t{i + 1:02d}.mpg")
        sel = [a for a in (v.get("audio_sel") or [0]) if a < len(info["audio"])]
        langs = []
        cmd = [ff, "-y", "-hide_banner", "-nostats", "-progress", "pipe:1", "-i", v["path"]]
        if not sel:
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        burn = v.get("burn_sub")
        burn = burn if isinstance(burn, int) and 0 <= burn < len(info["subtitle"]) else None
        cmd += ["-filter_complex", video_filter(info, v, (LW, LH), H, burn), "-map", "[v]"]
        amaps = []
        if sel:
            while len(sel) < n_tracks:
                sel.append(sel[-1])
            for a in sel:
                amaps += ["-map", f"0:a:{a}"]
                langs.append(lang2(info["audio"][a]["lang"]))
        else:
            for _ in range(n_tracks):
                amaps += ["-map", "1:a:0"]
                langs.append("")
            cmd += ["-shortest"]
        cmd += amaps
        cmd += ["-target", sp["target"], "-aspect", aspect, "-r", sp["fps"],
                "-b:v", f"{bud['video_kbps']}k", "-maxrate", "9000k", "-bufsize", "1835k",
                "-c:a", "ac3", "-ar", "48000"]
        for k_, a in enumerate(sel or [None] * n_tracks):
            ch = info["audio"][a]["channels"] if a is not None else 2
            cmd += [f"-ac:a:{k_}", str(min(6, ch)), f"-b:a:{k_}", f"{AUDIO_KBPS(ch)}k"]
        cmd += ["-sn", "-dn", "-t", f"{info['duration']:.3f}", out]
        job.run(cmd, f"enc{i}", info["duration"])
        job.complete(f"enc{i}")
        title_meta.append({"file": out, "name": name, "langs": langs,
                           "chapters": chapter_times(info, v.get("chapters") or "source", v.get("interval") or 5)})

    # miniaturas (para cenas / lista de vídeos)
    job.stage("thumbs", "Gerando miniaturas das cenas")
    vids = []
    scenes_on = menu_on and (proj.get("menu") or {}).get("scenes", True)
    for i, (tm, info) in enumerate(zip(title_meta, infos)):
        thumbs = []
        if scenes_on:
            chs = tm["chapters"]
            for c, t in enumerate(chs):
                nxt = chs[c + 1] if c + 1 < len(chs) else info["duration"]
                p = grab_frame(proj["videos"][i]["path"], t + min(8.0, (nxt - t) / 3), os.path.join(workdir, f"th{i}_{c}.jpg"))
                thumbs.append(_open(p))
                job.advance("thumbs", (i + c / max(1, len(chs))) / len(title_meta))
        cover = None
        if len(title_meta) > MAX_MAIN_VIDEOS:
            cover = _open(grab_frame(proj["videos"][i]["path"], info["duration"] * 0.12, os.path.join(workdir, f"cv{i}.jpg")))
        vids.append({"name": tm["name"], "chapters": tm["chapters"], "thumbs": thumbs, "cover": cover})
    job.complete("thumbs")

    # menus
    menu_files = []
    pages = []
    if menu_on:
        pages = plan_menus(proj, vids)
        bg_img = _open(proj.get("background"))
        poster = _open(proj.get("poster"))
        for pi, page in enumerate(pages):
            job.stage("menus", f"Desenhando menu {pi + 1} de {len(pages)}")
            spec = dict(page["spec"], image=bg_img, poster=poster)
            mf = make_menu(job, proj, spec, page["cmds"], (LW, LH), sp, workdir, f"m{pi + 1:02d}",
                           motion_src=(proj["videos"][0]["path"], infos[0]["duration"]) if motion else None)
            menu_files.append(mf)
            job.advance("menus", (pi + 1) / len(pages))
    job.complete("menus")

    # dvdauthor
    job.stage("author", "Montando a estrutura do DVD (dvdauthor)")
    dest = os.path.join(outdir, safe_label(proj))
    if os.path.exists(dest):
        raise AuthorError(f"A pasta de saída já existe: {dest}")
    xml = dvdauthor_xml(dest, aspect, sp, title_meta, pages, menu_files, motion)
    xml_path = os.path.join(workdir, "dvd.xml")
    with open(xml_path, "w", encoding="utf-8") as f:
        f.write(xml)
    job.run([dvdauthor, "-x", xml_path], "author", env=env, cwd=workdir)
    job.complete("author")
    outputs = [{"kind": "dvd-folder", "path": dest, "size": _tree_size(dest)}]
    if proj.get("make_iso"):
        job.stage("iso", "Gerando imagem ISO")
        iso = os.path.join(outdir, safe_label(proj) + ".iso")
        make_iso(job, dest, iso, volume_label(proj))
        outputs.append({"kind": "iso", "path": iso, "size": os.path.getsize(iso)})
        job.complete("iso")
    return outputs


def _open(path):
    if not path or not os.path.exists(str(path)):
        return None
    try:
        im = Image.open(path)
        im.load()
        return im
    except OSError:
        return None


def _tree_size(root):
    total = 0
    for dp, _, fs in os.walk(root):
        for f in fs:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total


def safe_label(proj):
    import re
    name = proj.get("name") or proj.get("title") or "PhysicFlix DVD"
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .") or "PhysicFlix DVD"


def volume_label(proj):
    import re
    import unicodedata
    s = unicodedata.normalize("NFKD", proj.get("name") or proj.get("title") or "PHYSICFLIX")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).upper()
    return (re.sub(r"[^A-Z0-9]+", "_", s).strip("_") or "PHYSICFLIX")[:32]


def _even(v, up=False):
    v = int(round(v))
    return v + (v % 2) if up else v - (v % 2)


def make_menu(job, proj, spec, cmds, logical, sp, workdir, stem, motion_src=None):
    """Desenha a página, gera o vídeo do menu e aplica os botões com spumux. Devolve {file, buttons}."""
    ff = tools.ffmpeg()
    LW, LH = logical
    H = sp["H"]
    key = proj.get("template") or "aurora"
    r = templates.render(key, spec, logical)
    t = r["t"]
    k = LH / 720
    sx = 720 / LW
    # botões em coordenadas do DVD (720xH)
    rects = []
    for x0, y0, x1, y1 in r["rects"][:len(cmds)]:
        X0, X1 = max(0, int(x0 * sx)), min(719, int(x1 * sx))
        Y0, Y1 = _even(max(0, y0)), _even(min(H - 2, y1), up=False)
        rects.append((X0 - X0 % 2, Y0, X1 - X1 % 2, Y1))
    hl = templates.highlight_layer(t["hl"], r["rects"][:len(cmds)], logical, t["hl_color"], k).resize((720, H), Image.NEAREST)
    sel = templates.highlight_layer(t["hl"], r["rects"][:len(cmds)], logical, t["sel_color"], k).resize((720, H), Image.NEAREST)
    hl_p, sel_p, empty_p = (os.path.join(workdir, f"{stem}_{s}.png") for s in ("hl", "sel", "img"))
    _solid(hl).save(hl_p)
    _solid(sel).save(sel_p)
    Image.new("RGBA", (720, H), (0, 0, 0, 0)).save(empty_p)
    raw = os.path.join(workdir, f"{stem}_raw.mpg")
    aspect = proj.get("aspect") or "16:9"
    music = (proj.get("menu") or {}).get("music")
    music = music if music and os.path.exists(music) else None
    if motion_src:
        secs = max(8, min(60, int((proj.get("menu") or {}).get("motion_seconds") or 20)))
        src, dur = motion_src
        start = max(0.0, min(dur * 0.1, dur - secs - 1))
        fg_p = os.path.join(workdir, f"{stem}_fg.png")
        tint = Image.new("RGBA", logical, t["tint"][:3] + (max(150, t["tint"][3]),))
        tint.alpha_composite(r["fg"])
        tint.save(fg_p)
        cmd = [ff, "-y", "-hide_banner", "-nostats", "-ss", f"{start:.2f}", "-t", str(secs), "-i", src, "-loop", "1", "-i", fg_p]
        cmd += (["-stream_loop", "-1", "-i", music] if music else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
        fc = (f"[0:v:0]scale={LW}:{LH}:force_original_aspect_ratio=increase,crop={LW}:{LH},setsar=1,gblur=sigma=2[b];"
              f"[b][1:v]overlay=0:0:shortest=1,scale=720:{H},setsar=1[v]")
        cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "2:a:0", "-t", str(secs)]
    else:
        still = templates.compose(r["bg"], r["fg"]).resize((720, H), Image.LANCZOS)
        st_p = os.path.join(workdir, f"{stem}_still.png")
        still.save(st_p)
        secs = MENU_STILL_SECONDS
        if music:
            secs = max(8, min(60, int((proj.get("menu") or {}).get("motion_seconds") or 20)))
        cmd = [ff, "-y", "-hide_banner", "-nostats", "-loop", "1", "-framerate", sp["fps"], "-i", st_p]
        cmd += (["-i", music] if music else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
        cmd += ["-map", "0:v", "-map", "1:a:0", "-t", str(secs)]
    cmd += ["-target", sp["target"], "-aspect", aspect, "-r", sp["fps"], "-b:v", "7000k",
            "-c:a", "ac3", "-b:a", "192k", "-ar", "48000", "-ac", "2", raw]
    job.run(cmd)
    # spumux
    nb = neighbors_named(rects)
    btn_xml = "\n".join(
        f'      <button name="b{i + 1}" x0="{a}" y0="{b}" x1="{c}" y1="{d}"'
        + "".join(f' {dirn}="b{j + 1}"' for dirn, j in nb[i].items()) + "/>"
        for i, (a, b, c, d) in enumerate(rects))
    sx_xml = os.path.join(workdir, f"{stem}_spu.xml")
    with open(sx_xml, "w", encoding="utf-8") as f:
        f.write(f"""<subpictures format="{sp['fmt']}">
  <stream>
    <spu start="00:00:00.00" force="yes" image={quoteattr(empty_p)} highlight={quoteattr(hl_p)} select={quoteattr(sel_p)}>
{btn_xml}
    </spu>
  </stream>
</subpictures>
""")
    out = os.path.join(workdir, f"{stem}.mpg")
    spumux = tools.find("spumux")
    env = dict(os.environ, VIDEO_FORMAT=sp["fmt"])
    job.check()
    with open(raw, "rb") as fin, open(out, "wb") as fout:
        p = subprocess.run([spumux, "-s", "0", sx_xml], stdin=fin, stdout=fout, stderr=subprocess.PIPE, env=env, **tools.NOWIN)
    if p.returncode != 0:
        raise AuthorError("spumux falhou: " + p.stderr.decode("utf-8", "replace")[-400:])
    return {"file": out, "buttons": len(rects)}


def _solid(img):
    """Força exatamente uma cor opaca + transparente (spumux aceita até 4 cores)."""
    a = img.getchannel("A").point(lambda v: 255 if v > 127 else 0)
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    bbox = a.getbbox()
    if bbox:
        rgb = img.convert("RGB").getpixel((0, 0))
        # pega a cor a partir de um pixel opaco
        px = img.load()
        for y in range(bbox[1], bbox[3]):
            row = [px[x, y] for x in range(bbox[0], bbox[2]) if px[x, y][3] > 127]
            if row:
                rgb = row[0][:3]
                break
        out.paste(Image.new("RGBA", img.size, rgb + (255,)), (0, 0), a)
    return out


def neighbors_named(rects):
    return templates.neighbors(rects)


def dvdauthor_xml(dest, aspect, sp, titles, pages, menu_files, motion):
    fmt = sp["fmt"].lower()
    ws = ' widescreen="nopanscan"' if aspect == "16:9" else ""
    video = f'<video format="{fmt}" aspect="{aspect}"{ws}/>'
    has_menu = bool(menu_files)
    L = [f"<dvdauthor dest={quoteattr(dest)} jumppad=\"yes\">"]
    if has_menu:
        L.append("  <vmgm><fpc>g0=0; jump titleset 1 menu;</fpc></vmgm>")
    else:
        L.append("  <vmgm><fpc>g0=1; jump title 1;</fpc></vmgm>")
    L.append("  <titleset>")
    if has_menu:
        L.append("    <menus>")
        L.append(f"      {video}")
        for i, (page, mf) in enumerate(zip(pages, menu_files)):
            entry = ' entry="root"' if i == 0 else ""
            L.append(f"      <pgc{entry}>")
            for b, cmd in enumerate(page["cmds"][:mf["buttons"]]):
                L.append(f'        <button name="b{b + 1}">{{ {cmd} }}</button>')
            if motion:
                L.append(f"        <vob file={quoteattr(mf['file'])}/>")
                L.append("        <post>jump cell 1;</post>")
            else:
                L.append(f"        <vob file={quoteattr(mf['file'])} pause=\"inf\"/>")
            L.append("      </pgc>")
        L.append("    </menus>")
    L.append("    <titles>")
    L.append(f"      {video}")
    for lang in titles[0]["langs"]:
        L.append(f'      <audio format="ac3"{f" lang={quoteattr(lang)}" if lang else ""}/>')
    for i, t in enumerate(titles):
        chs = ",".join(ts(c) for c in t["chapters"]) or "0"
        last = i == len(titles) - 1
        if has_menu:
            post = "g0=0; call menu;" if last else f"if (g0 == 1) jump title {i + 2}; call menu;"
        else:
            post = "exit;" if last else f"jump title {i + 2};"
        L.append("      <pgc>")
        L.append(f"        <vob file={quoteattr(t['file'])} chapters=\"{chs}\"/>")
        L.append(f"        <post>{post}</post>")
        L.append("      </pgc>")
    L.append("    </titles>")
    L.append("  </titleset>")
    L.append("</dvdauthor>")
    return "\n".join(L) + "\n"


def iso_tool():
    for name in ("mkisofs", "genisoimage", "xorriso"):
        p = tools.find(name)
        if p:
            return name, p
    return None, None


def make_iso(job, folder, iso, label):
    name, exe = iso_tool()
    if not exe:
        raise AuthorError("Para gerar ISO, instale mkisofs, genisoimage ou xorriso (pasta tools). A pasta VIDEO_TS já está pronta.")
    if name == "xorriso":
        cmd = [exe, "-as", "mkisofs", "-dvd-video", "-V", label, "-o", iso, folder]
    else:
        cmd = [exe, "-dvd-video", "-udf", "-V", label, "-o", iso, folder]
    job.run(cmd, "iso")
