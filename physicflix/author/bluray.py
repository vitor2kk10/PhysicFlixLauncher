"""author/bluray.py — Monta um Blu-ray (BDMV) a partir de arquivos de vídeo, com tsMuxeR.

Sem menu interativo (BD-J/HDMV exigem ferramentas que não são abertas): o disco toca
direto, todos os vídeos em sequência, com capítulos no início de cada vídeo e nos
capítulos de cada um (ou a cada N minutos). O controle remoto pula entre eles.

Passos:
  1. ffprobe; se todos os vídeos já são H.264 compatível com Blu-ray e iguais entre si,
     o vídeo é copiado sem perda; senão é convertido (x264 com bluray-compat).
  2. Áudio AC-3 (copiado se já for AC-3, senão convertido a 640 kbps).
  3. tsMuxeR junta tudo em BDMV (pasta) e, se pedido, em ISO UDF 2.50.
"""

import os

from .. import tools
from .common import CAPACITY, AuthorError, chapter_times, lang2
from .dvd import safe_label, video_filter, volume_label, _tree_size

BD_FORMATS = {  # (largura, altura) -> fps aceitos (progressivo)
    (1920, 1080): (23.976, 24.0),
    (1280, 720): (23.976, 24.0, 50.0, 59.94),
}


def _fps_class(fps):
    for ref in (23.976, 24.0, 25.0, 29.97, 50.0, 59.94):
        if abs(fps - ref) < 0.02:
            return ref
    return 23.976 if fps < 24.5 else 25.0 if fps < 27 else 29.97 if fps < 40 else 50.0 if fps < 55 else 59.94


FPS_EXPR = {23.976: "24000/1001", 24.0: "24", 50.0: "50", 59.94: "60000/1001"}


def target_format(infos, prefer_1080=True):
    """Resolução/fps de saída comuns a todos os vídeos."""
    f = _fps_class(infos[0]["video"]["fps"] or 23.976)
    tall = max(i["video"].get("height") or 0 for i in infos)
    if f in (23.976, 24.0):
        size = (1920, 1080) if (tall > 720 and prefer_1080) else (1280, 720)
        return size, f
    # 25/29.97 progressivo não existe em 1080p no Blu-ray: vai para 720p com quadros dobrados
    return (1280, 720), (50.0 if f in (25.0, 50.0) else 59.94)


def compliant(info, size, fps):
    v = info["video"]
    return (v.get("codec") == "h264" and (v.get("width"), v.get("height")) == size
            and abs((v.get("fps") or 0) - fps) < 0.02 and (v.get("level") or 99) <= 41
            and (v.get("pix_fmt") or "yuv420p") == "yuv420p" and v.get("field_order") in (None, "progressive", "unknown"))


def budget(proj, infos):
    cap = CAPACITY.get(proj.get("disc_size") or "bd25", CAPACITY["bd25"])
    total = sum(i["duration"] for i in infos) or 1
    n_tracks = max(1, max(len(v.get("audio_sel") or [0]) for v in proj["videos"]))
    kbps = (cap * 8 / total / 1000 - n_tracks * 448) * 0.96
    return {"video_kbps": int(min(30000, kbps)), "fits": kbps >= 3000, "total_s": total,
            "quality": "alta" if kbps >= 15000 else "boa" if kbps >= 8000 else "média" if kbps >= 4500 else "baixa"}


def build(job, proj, infos, workdir, outdir):
    ff = tools.ffmpeg()
    tsm = tools.find("tsMuxeR") or tools.find("tsmuxer")
    if not tsm:
        raise AuthorError("tsMuxeR não encontrado. Baixe o tsMuxeR (projeto aberto) e coloque na pasta tools.")
    bud = budget(proj, infos)
    if not bud["fits"]:
        raise AuthorError("Os vídeos não cabem neste disco com qualidade aceitável. Escolha BD-50 ou tire algum vídeo.")
    size, fps = target_format(infos, (proj.get("bd_resolution") or "1080") == "1080")
    burn_any = any(isinstance(v.get("burn_sub"), int) for v in proj["videos"])
    copy_video = (not burn_any) and all(compliant(i, size, fps) for i in infos)
    how = "copiado sem perda" if copy_video else "convertido ({} kbps)".format(bud["video_kbps"])
    job.log(f"Saída {size[0]}x{size[1]} @ {fps} fps · vídeo {how}.")

    weights = [(f"enc{i}", max(1.0, info["duration"]) * (0.15 if copy_video else 1.0)) for i, info in enumerate(infos)]
    tot = sum(w for _, w in weights)
    weights += [("mux", tot * 0.1), ("iso", tot * 0.08 if proj.get("make_iso") else 0)]
    job.plan(weights)

    n_tracks = max(1, max(len(v.get("audio_sel") or [0]) for v in proj["videos"]))
    # cada faixa de áudio precisa ter o mesmo formato em todos os vídeos para o tsMuxeR juntar
    slot_ch = [2] * n_tracks
    for v, info in zip(proj["videos"], infos):
        sel = [a for a in (v.get("audio_sel") or [0]) if a < len(info["audio"])]
        for k_ in range(n_tracks):
            if sel:
                a = sel[min(k_, len(sel) - 1)]
                slot_ch[k_] = max(slot_ch[k_], min(6, info["audio"][a]["channels"]))
    slot_ch = [6 if c > 2 else 2 for c in slot_ch]
    parts, chapters, langs, offset = [], [], None, 0.0
    W, H = size
    for i, (v, info) in enumerate(zip(proj["videos"], infos)):
        name = v.get("name") or os.path.splitext(os.path.basename(v["path"]))[0]
        job.stage(f"enc{i}", f"Preparando vídeo {i + 1} de {len(infos)}: {name}")
        out = os.path.join(workdir, f"p{i + 1:02d}.mkv")
        sel = [a for a in (v.get("audio_sel") or [0]) if a < len(info["audio"])]
        cmd = [ff, "-y", "-hide_banner", "-nostats", "-progress", "pipe:1", "-i", v["path"]]
        if not sel:
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        if copy_video:
            cmd += ["-map", "0:v:0", "-c:v", "copy"]
        else:
            burn = v.get("burn_sub")
            burn = burn if isinstance(burn, int) and 0 <= burn < len(info["subtitle"]) else None
            fc = video_filter(info, v, (W, H), H, burn).replace(f"scale=720:{H}", f"scale={W}:{H}")
            cmd += ["-filter_complex", fc + f";[v]fps={FPS_EXPR[fps]},format=yuv420p[vo]", "-map", "[vo]",
                    "-c:v", "libx264", "-preset", proj.get("x264_preset") or "medium", "-profile:v", "high", "-level", "4.1",
                    "-b:v", f"{bud['video_kbps']}k", "-maxrate", "38000k", "-bufsize", "30000k",
                    "-x264-params", "bluray-compat=1:keyint=24:min-keyint=1:slices=4:b-pyramid=strict:nal-hrd=vbr:aud=1"
                                    ":colorprim=bt709:transfer=bt709:colormatrix=bt709",
                    "-g", str(int(round(fps)))]
        cur_langs = []
        if sel:
            while len(sel) < n_tracks:
                sel.append(sel[-1])
            for k_, a in enumerate(sel):
                cmd += ["-map", f"0:a:{a}"]
                a_info = info["audio"][a]
                cmd += [f"-c:a:{k_}", "ac3", f"-b:a:{k_}", "640k" if slot_ch[k_] > 2 else "256k",
                        f"-ac:a:{k_}", str(slot_ch[k_]), f"-ar:a:{k_}", "48000"]
                cur_langs.append(lang2(a_info["lang"]))
        else:
            for k_ in range(n_tracks):
                cmd += ["-map", "1:a:0", f"-c:a:{k_}", "ac3", f"-b:a:{k_}", "256k", f"-ac:a:{k_}", str(slot_ch[k_])]
                cur_langs.append("")
            cmd += ["-shortest"]
        cmd += ["-sn", "-dn", "-map_chapters", "-1", "-t", f"{info['duration']:.3f}", out]
        job.run(cmd, f"enc{i}", info["duration"])
        job.complete(f"enc{i}")
        langs = langs or cur_langs
        parts.append(out)
        for t in chapter_times(info, v.get("chapters") or "source", v.get("interval") or 5):
            chapters.append(offset + t)
        offset += info["duration"]

    job.stage("mux", "Montando o Blu-ray (tsMuxeR)")
    dest = os.path.join(outdir, safe_label(proj))
    if os.path.exists(dest):
        raise AuthorError(f"A pasta de saída já existe: {dest}")
    meta = os.path.join(workdir, "bd.meta")
    with open(meta, "w", encoding="utf-8") as f:
        f.write(meta_text(parts, chapters, langs, n_tracks, volume_label(proj)))
    job.run([tsm, meta, dest], "mux")
    job.complete("mux")
    outputs = [{"kind": "bd-folder", "path": dest, "size": _tree_size(dest)}]
    if proj.get("make_iso"):
        job.stage("iso", "Gerando imagem ISO (UDF 2.50)")
        iso = os.path.join(outdir, safe_label(proj) + ".iso")
        job.run([tsm, meta, iso], "iso")
        outputs.append({"kind": "iso", "path": iso, "size": os.path.getsize(iso)})
        job.complete("iso")
    return outputs


def _hms(sec):
    h, rem = divmod(max(0.0, sec), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def meta_text(parts, chapters, langs, n_tracks, label):
    joined = "+".join(f'"{p}"' for p in parts)
    chs = ";".join(_hms(c) for c in sorted(set(round(c, 3) for c in chapters))[:999])
    from ..dump.ripper import lang3
    lines = [f"MUXOPT --no-pcr-on-video-pid --new-audio-pes --blu-ray --vbr --custom-chapters={chs} "
             "--vbv-len=500",
             f"V_MPEG4/ISO/AVC, {joined}, track=1, insertSEI, contSPS"]
    for k in range(n_tracks):
        lg = lang3(langs[k]) if k < len(langs) and langs[k] else ""
        lines.append(f"A_AC3, {joined}, track={k + 2}" + (f", lang={lg}" if lg else ""))
    return "\n".join(lines) + "\n"
