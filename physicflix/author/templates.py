"""author/templates.py — Templates de menu (desenhados com Pillow).

Cada template desenha duas camadas em 16:9 (ou 4:3) com pixels quadrados:
  bg  fundo opaco (gradiente, imagem do usuário ou capa do TMDB)
  fg  textos, painéis e botões com transparência (vai por cima do fundo,
      ou por cima de um vídeo, no menu animado)
e devolve os retângulos dos botões. Os destaques (o que o controle remoto
acende) são desenhados à parte, em até 2 cores sólidas, como o DVD exige.

Layouts próprios do PhysicFlix; nenhum é cópia de outro programa.
"""

import math
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

TEMPLATES = {
    "aurora": {
        "name": "Aurora", "layout": "panel", "hl": "pill",
        "bg": [(16, 14, 34), (6, 7, 14)], "blobs": [(139, 108, 255), (51, 224, 196), (255, 107, 139)],
        "text": (240, 242, 250), "muted": (170, 176, 200), "accent": (139, 108, 255),
        "btn": (255, 255, 255, 26), "panel": (18, 20, 34, 150), "hl_color": (255, 255, 255), "sel_color": (51, 224, 196),
        "font": "sans", "tint": (7, 8, 12, 120),
    },
    "cinema": {
        "name": "Cinema", "layout": "bottom", "hl": "underline",
        "bg": [(30, 22, 16), (8, 6, 5)], "blobs": [],
        "text": (246, 238, 224), "muted": (200, 184, 160), "accent": (222, 170, 72),
        "btn": (0, 0, 0, 0), "panel": (0, 0, 0, 0), "hl_color": (232, 182, 80), "sel_color": (255, 236, 200),
        "font": "serif", "tint": (0, 0, 0, 110),
    },
    "classico": {
        "name": "Clássico", "layout": "center", "hl": "arrow",
        "bg": [(28, 48, 110), (5, 10, 36)], "blobs": [(60, 100, 220)],
        "text": (255, 255, 255), "muted": (190, 204, 240), "accent": (236, 196, 76),
        "btn": (255, 255, 255, 0), "panel": (0, 0, 0, 0), "hl_color": (255, 214, 0), "sel_color": (255, 120, 90),
        "font": "serif", "tint": (5, 10, 36, 130), "frame": True,
    },
    "minimal": {
        "name": "Minimal", "layout": "list", "hl": "bar",
        "bg": [(244, 241, 234), (226, 221, 210)], "blobs": [],
        "text": (26, 24, 22), "muted": (110, 104, 96), "accent": (214, 76, 52),
        "btn": (0, 0, 0, 0), "panel": (0, 0, 0, 0), "hl_color": (214, 76, 52), "sel_color": (26, 24, 22),
        "font": "sans", "tint": (244, 241, 234, 170),
    },
    "neon": {
        "name": "Neon", "layout": "grid", "hl": "box",
        "bg": [(10, 4, 20), (2, 2, 6)], "blobs": [(255, 46, 160), (0, 230, 255)],
        "text": (255, 255, 255), "muted": (190, 160, 230), "accent": (0, 230, 255),
        "btn": (255, 46, 160, 40), "panel": (0, 0, 0, 0), "hl_color": (0, 230, 255), "sel_color": (255, 46, 160),
        "font": "sans", "tint": (6, 2, 14, 140), "glow": True,
    },
    "poster": {
        "name": "Pôster", "layout": "poster", "hl": "pill",
        "bg": [(20, 20, 26), (6, 6, 9)], "blobs": [],
        "text": (245, 245, 248), "muted": (180, 182, 196), "accent": (255, 181, 71),
        "btn": (255, 255, 255, 22), "panel": (0, 0, 0, 0), "hl_color": (255, 181, 71), "sel_color": (255, 255, 255),
        "font": "sans", "tint": (6, 6, 9, 150),
    },
}

_FONTS = {
    ("sans", "bold"): ["segoeuib.ttf", "seguisb.ttf", "Inter-Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
    ("sans", "regular"): ["segoeui.ttf", "Inter-Regular.ttf", "DejaVuSans.ttf", "arial.ttf"],
    ("serif", "bold"): ["georgiab.ttf", "timesbd.ttf", "DejaVuSerif-Bold.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf"],
    ("serif", "regular"): ["georgia.ttf", "times.ttf", "DejaVuSerif.ttf", "segoeui.ttf", "DejaVuSans.ttf"],
}
_font_cache = {}


def font(family, weight, size):
    key = (family, weight, size)
    if key in _font_cache:
        return _font_cache[key]
    for name in _FONTS[(family, weight)]:
        for cand in (name, os.path.join("/usr/share/fonts/truetype/dejavu", name)):
            try:
                f = ImageFont.truetype(cand, size)
                _font_cache[key] = f
                return f
            except OSError:
                continue
    try:
        f = ImageFont.load_default(size)  # Pillow 10.1+
    except TypeError:
        f = ImageFont.load_default()
    _font_cache[key] = f
    return f


def fit(draw, text, fnt, width):
    if draw.textlength(text, font=fnt) <= width:
        return text
    while text and draw.textlength(text + "…", font=fnt) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def wrap(draw, text, fnt, width, max_lines=3):
    words, lines, cur = (text or "").split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=fnt) <= width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(lines) == max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and " ".join(lines) != " ".join(words):
        lines[-1] = fit(draw, lines[-1] + "…", fnt, width)
    return lines


def _gradient(size, top, bottom):
    w, h = size
    g = Image.new("RGB", (1, 256))
    for y in range(256):
        f = y / 255
        g.putpixel((0, y), tuple(int(a + (b - a) * f) for a, b in zip(top, bottom)))
    return g.resize((w, h), Image.BILINEAR)


def _blobs(img, colors):
    if not colors:
        return img
    w, h = img.size
    layer = Image.new("RGB", (w, h), (0, 0, 0))
    d = ImageDraw.Draw(layer)
    spots = [(0.15, 0.2, 0.55), (0.85, 0.3, 0.5), (0.5, 0.95, 0.6)]
    for c, (x, y, r) in zip(colors, spots):
        R = int(r * h)
        d.ellipse([x * w - R, y * h - R, x * w + R, y * h + R], fill=c)
    layer = layer.filter(ImageFilter.GaussianBlur(h * 0.18))
    return Image.blend(img, Image.composite(layer, img, Image.new("L", (w, h), 140)), 0.55)


def background(t, size, image=None):
    """Fundo opaco: imagem escolhida (com o tom do template) ou gradiente."""
    w, h = size
    if image is not None:
        bg = ImageOps.fit(image.convert("RGB"), (w, h), Image.LANCZOS, centering=(0.5, 0.35))
        tint = Image.new("RGBA", (w, h), t["tint"])
        bg = Image.alpha_composite(bg.convert("RGBA"), tint).convert("RGB")
        return bg
    bg = _gradient((w, h), *t["bg"])
    return _blobs(bg, t.get("blobs"))


def render(key, spec, size=(1280, 720)):
    """spec: kind main|scenes, title, subtitle, buttons [str], thumbs [PIL|None], page, image, poster.
    Devolve {bg, fg, rects, t}. Retângulos em pixels do tamanho pedido."""
    t = TEMPLATES.get(key) or TEMPLATES["aurora"]
    W, H = size
    k = H / 720
    bg = background(t, (W, H), spec.get("image"))
    fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    fam = t["font"]
    title = spec.get("title") or "Meu disco"
    labels = spec.get("buttons") or []
    scenes = spec.get("kind") == "scenes"
    rects = []

    def text(xy, s, size_, weight="bold", fill=None, anchor="la", width=None):
        f = font(fam, weight, int(size_ * k))
        if width:
            s = fit(d, s, f, width)
        d.text(xy, s, font=f, fill=fill or t["text"], anchor=anchor)
        return f

    if t.get("frame"):
        m = int(26 * k)
        d.rounded_rectangle([m, m, W - m, H - m], radius=int(18 * k), outline=t["accent"] + (200,), width=max(2, int(3 * k)))

    if scenes:
        # grade de cenas 3x2 com miniaturas
        text((int(70 * k), int(56 * k)), spec.get("heading") or "Cenas", 44, fill=t["text"])
        text((int(72 * k), int(112 * k)), title, 22, "regular", fill=t["muted"], width=W * 0.6)
        thumbs = spec.get("thumbs") or []
        n = len(labels)
        cols = 3
        tw = min(int(300 * k), (W - int(140 * k) - 2 * int(34 * k)) // cols)
        th = int(tw * 9 / 16)
        gx = (W - cols * tw - (cols - 1) * int(34 * k)) // 2
        for i in range(n):
            r, c = divmod(i, cols)
            x = gx + c * (tw + int(34 * k))
            y = int(150 * k) + r * (th + int(62 * k))
            img = thumbs[i] if i < len(thumbs) else None
            if img is not None:
                fg.paste(ImageOps.fit(img.convert("RGB"), (tw, th), Image.LANCZOS), (x, y))
            else:
                d.rounded_rectangle([x, y, x + tw, y + th], radius=int(10 * k), fill=t["btn"][:3] + (90,))
            d.rectangle([x, y + th, x + tw, y + th + int(34 * k)], fill=(0, 0, 0, 150))
            text((x + int(12 * k), y + th + int(17 * k)), labels[i], 19, "bold", anchor="lm", width=tw - int(24 * k))
            rects.append((x - int(6 * k), y - int(6 * k), x + tw + int(6 * k), y + th + int(40 * k)))
        # navegação
        nav = spec.get("nav") or []
        nx = W - int(70 * k)
        for lab in reversed(nav):
            f = font(fam, "bold", int(22 * k))
            wlab = int(d.textlength(lab, font=f)) + int(44 * k)
            y0 = H - int(92 * k)
            d.rounded_rectangle([nx - wlab, y0, nx, y0 + int(48 * k)], radius=int(24 * k), fill=t["btn"] if t["btn"][3] else (255, 255, 255, 24))
            d.text((nx - wlab / 2, y0 + int(24 * k)), lab, font=f, fill=t["text"], anchor="mm")
            rects.append((nx - wlab - int(4 * k), y0 - int(4 * k), nx + int(4 * k), y0 + int(52 * k)))
            nx -= wlab + int(18 * k)
        if spec.get("page"):
            text((int(72 * k), H - int(68 * k)), spec["page"], 18, "regular", fill=t["muted"], anchor="lm")
        return {"bg": bg, "fg": fg, "rects": rects, "t": t}

    lay = t["layout"]
    sub = spec.get("subtitle") or ""
    if lay == "panel":
        px0, py0, px1, py1 = int(60 * k), int(70 * k), int(640 * k), H - int(70 * k)
        d.rounded_rectangle([px0, py0, px1, py1], radius=int(34 * k), fill=t["panel"], outline=(255, 255, 255, 40), width=max(1, int(2 * k)))
        f = font(fam, "bold", int(54 * k))
        lines = wrap(d, title, f, px1 - px0 - int(80 * k), 3 if len(labels) <= 4 else 2)
        y = py0 + int(56 * k)
        d.rectangle([px0 + int(40 * k), y, px0 + int(76 * k), y + int(5 * k)], fill=t["accent"])
        y += int(24 * k)
        for ln in lines:
            d.text((px0 + int(40 * k), y), ln, font=f, fill=t["text"])
            y += int(62 * k)
        if sub:
            for ln in wrap(d, sub, font(fam, "regular", int(20 * k)), px1 - px0 - int(80 * k), 3):
                d.text((px0 + int(40 * k), y + int(6 * k)), ln, font=font(fam, "regular", int(20 * k)), fill=t["muted"])
                y += int(28 * k)
        by = max(y + int(30 * k), py1 - int(40 * k) - len(labels) * int(62 * k))
        for lab in labels:
            x0, x1 = px0 + int(36 * k), px1 - int(36 * k)
            d.rounded_rectangle([x0, by, x1, by + int(50 * k)], radius=int(25 * k), fill=t["btn"])
            d.polygon([(x0 + int(24 * k), by + int(16 * k)), (x0 + int(24 * k), by + int(34 * k)), (x0 + int(40 * k), by + int(25 * k))], fill=t["accent"])
            text((x0 + int(56 * k), by + int(25 * k)), lab, 22, "bold", anchor="lm", width=x1 - x0 - int(80 * k))
            rects.append((x0 - int(4 * k), by - int(4 * k), x1 + int(4 * k), by + int(54 * k)))
            by += int(62 * k)
    elif lay == "bottom":
        d.rectangle([0, int(H * 0.52), W, H], fill=(0, 0, 0, 0))
        grad = Image.new("L", (1, 256))
        for i in range(256):
            grad.putpixel((0, i), int(220 * (i / 255) ** 1.6))
        shade = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        shade.putalpha(grad.resize((W, H)))
        fg.alpha_composite(shade)
        d = ImageDraw.Draw(fg)
        f = font(fam, "bold", int(68 * k))
        lines = wrap(d, title, f, W * 0.8, 2)
        y = H - int(220 * k) - (len(lines) - 1) * int(74 * k)
        for ln in lines:
            d.text((int(80 * k), y), ln, font=f, fill=t["text"])
            y += int(74 * k)
        d.line([(int(82 * k), y + int(10 * k)), (int(260 * k), y + int(10 * k))], fill=t["accent"], width=max(2, int(3 * k)))
        bx = int(80 * k)
        by = H - int(100 * k)
        for lab in labels:
            f = font(fam, "bold", int(24 * k))
            wl = int(d.textlength(lab.upper(), font=f))
            d.text((bx, by), lab.upper(), font=f, fill=t["text"])
            rects.append((bx - int(10 * k), by - int(12 * k), bx + wl + int(10 * k), by + int(44 * k)))
            bx += wl + int(56 * k)
    elif lay == "center":
        f = font(fam, "bold", int(60 * k))
        lines = wrap(d, title, f, W * 0.8, 2)
        y = int(120 * k)
        for ln in lines:
            d.text((W / 2, y), ln, font=f, fill=t["text"], anchor="ma")
            y += int(70 * k)
        d.line([(W / 2 - int(80 * k), y + int(8 * k)), (W / 2 + int(80 * k), y + int(8 * k))], fill=t["accent"], width=max(2, int(3 * k)))
        n = len(labels)
        by = max(y + int(50 * k), int(H * 0.5) - n * int(28 * k))
        for lab in labels:
            f = font(fam, "bold", int(28 * k))
            wl = int(d.textlength(lab, font=f))
            d.text((W / 2, by), lab, font=f, fill=t["text"], anchor="ma")
            rects.append((int(W / 2 - wl / 2 - 56 * k), by - int(8 * k), int(W / 2 + wl / 2 + 20 * k), by + int(44 * k)))
            by += int(60 * k)
    elif lay == "list":
        f = font(fam, "bold", int(64 * k))
        lines = wrap(d, title, f, W * 0.55, 3)
        y = int(110 * k)
        for ln in lines:
            d.text((int(90 * k), y), ln, font=f, fill=t["text"])
            y += int(72 * k)
        if sub:
            for ln in wrap(d, sub, font(fam, "regular", int(20 * k)), W * 0.4, 4):
                d.text((int(92 * k), y + int(12 * k)), ln, font=font(fam, "regular", int(20 * k)), fill=t["muted"])
                y += int(28 * k)
        by = int(H * 0.30)
        bx = int(W * 0.66)
        for i, lab in enumerate(labels):
            f = font(fam, "bold", int(26 * k))
            d.text((bx, by), f"{i + 1:02d}", font=font(fam, "regular", int(18 * k)), fill=t["accent"], anchor="lm")
            d.text((bx + int(44 * k), by), fit(d, lab, f, W - bx - int(120 * k)), font=f, fill=t["text"], anchor="lm")
            rects.append((bx - int(18 * k), by - int(26 * k), W - int(70 * k), by + int(26 * k)))
            by += int(62 * k)
    elif lay == "grid":
        f = font(fam, "bold", int(58 * k))
        if t.get("glow"):
            glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(glow).text((W / 2, int(90 * k)), fit(d, title, f, W * 0.85), font=f, fill=t["blobs"][0] + (255,), anchor="ma")
            fg.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10 * k)))
            d = ImageDraw.Draw(fg)
        d.text((W / 2, int(90 * k)), fit(d, title, f, W * 0.85), font=f, fill=t["text"], anchor="ma")
        n = len(labels)
        cols = 2 if n > 3 else 1
        bw, bh = int(440 * k), int(64 * k)
        gx = (W - cols * bw - (cols - 1) * int(40 * k)) // 2
        for i, lab in enumerate(labels):
            r, c = divmod(i, cols)
            x = gx + c * (bw + int(40 * k))
            y = int(230 * k) + r * (bh + int(24 * k))
            d.rounded_rectangle([x, y, x + bw, y + bh], radius=int(14 * k), fill=t["btn"], outline=t["accent"] + (120,), width=max(1, int(2 * k)))
            text((x + bw / 2, y + bh / 2), lab, 24, "bold", anchor="mm", width=bw - int(40 * k))
            rects.append((x - int(6 * k), y - int(6 * k), x + bw + int(6 * k), y + bh + int(6 * k)))
    else:  # poster
        poster = spec.get("poster")
        pw, ph = int(330 * k), int(495 * k)
        px, py = int(90 * k), (H - ph) // 2
        if poster is not None:
            p = ImageOps.fit(poster.convert("RGB"), (pw, ph), Image.LANCZOS)
            mask = Image.new("L", (pw, ph), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, pw, ph], radius=int(18 * k), fill=255)
            shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(shadow).rounded_rectangle([px + 10 * k, py + 20 * k, px + pw + 10 * k, py + ph + 20 * k], radius=int(18 * k), fill=(0, 0, 0, 180))
            fg.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18 * k)))
            fg.paste(p, (px, py), mask)
            d = ImageDraw.Draw(fg)
        else:
            d.rounded_rectangle([px, py, px + pw, py + ph], radius=int(18 * k), fill=(255, 255, 255, 20))
        tx = px + pw + int(70 * k)
        f = font(fam, "bold", int(56 * k))
        y = py + int(10 * k)
        for ln in wrap(d, title, f, W - tx - int(80 * k), 2):
            d.text((tx, y), ln, font=f, fill=t["text"])
            y += int(64 * k)
        if sub:
            for ln in wrap(d, sub, font(fam, "regular", int(20 * k)), W - tx - int(90 * k), 4):
                d.text((tx, y + int(10 * k)), ln, font=font(fam, "regular", int(20 * k)), fill=t["muted"])
                y += int(29 * k)
        by = max(y + int(40 * k), py + ph - len(labels) * int(62 * k))
        for lab in labels:
            x0, x1 = tx, min(W - int(90 * k), tx + int(420 * k))
            d.rounded_rectangle([x0, by, x1, by + int(50 * k)], radius=int(25 * k), fill=t["btn"])
            d.polygon([(x0 + int(22 * k), by + int(16 * k)), (x0 + int(22 * k), by + int(34 * k)), (x0 + int(38 * k), by + int(25 * k))], fill=t["accent"])
            text((x0 + int(54 * k), by + int(25 * k)), lab, 22, "bold", anchor="lm", width=x1 - x0 - int(80 * k))
            rects.append((x0 - int(4 * k), by - int(4 * k), x1 + int(4 * k), by + int(54 * k)))
            by += int(62 * k)
    return {"bg": bg, "fg": fg, "rects": rects, "t": t}


def highlight_layer(style, rects, size, color, k=1.0):
    """Camada de destaque em cor sólida (sem antisserrilhado), como o spumux pede."""
    W, H = size
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = tuple(color) + (255,)
    wid = max(2, int(3 * k)) & ~1 or 2
    for x0, y0, x1, y1 in rects:
        if style == "underline":
            d.rectangle([x0 + 4, y1 - wid * 2, x1 - 4, y1 - wid], fill=c)
        elif style == "bar":
            d.rectangle([x0, y0 + 4, x0 + wid * 2, y1 - 4], fill=c)
        elif style == "arrow":
            cy = (y0 + y1) // 2
            s = max(6, int((y1 - y0) * 0.22))
            d.polygon([(x0 + 8, cy - s), (x0 + 8, cy + s), (x0 + 8 + int(s * 1.5), cy)], fill=c)
        elif style == "box":
            for i in range(wid):
                d.rectangle([x0 + i, y0 + i, x1 - i, y1 - i], outline=c)
        else:  # pill
            r = max(4, min((y1 - y0) // 2, int(30 * k)))
            for i in range(wid):
                d.rounded_rectangle([x0 + i, y0 + i, x1 - i, y1 - i], radius=max(2, r - i), outline=c)
    # garante só 2 cores (transparente + cor)
    px = img.load()
    for y in range(H):
        for x in range(W):
            if px[x, y][3] and px[x, y][3] < 255:
                px[x, y] = c if px[x, y][3] > 127 else (0, 0, 0, 0)
    return img


def compose(bg, fg):
    out = bg.convert("RGBA")
    out.alpha_composite(fg)
    return out.convert("RGB")


def logical_size(aspect, standard):
    H = 576 if standard == "pal" else 480
    return (round(H * 16 / 9 / 2) * 2, H) if aspect == "16:9" else (round(H * 4 / 3 / 2) * 2, H)


def neighbors(rects):
    """Vizinhos para o controle remoto (cima/baixo/esquerda/direita) por geometria."""
    out = []
    cs = [((a + c) / 2, (b + d) / 2) for a, b, c, d in rects]
    for i, (x, y) in enumerate(cs):
        best = {}
        for j, (x2, y2) in enumerate(cs):
            if i == j:
                continue
            dx, dy = x2 - x, y2 - y
            for name, ok, main, cross in (("up", dy < -4, -dy, abs(dx)), ("down", dy > 4, dy, abs(dx)),
                                          ("left", dx < -4, -dx, abs(dy)), ("right", dx > 4, dx, abs(dy))):
                if ok:
                    score = main + cross * 2.5
                    if name not in best or score < best[name][0]:
                        best[name] = (score, j)
        out.append({k: v[1] for k, v in best.items()})
    return out
