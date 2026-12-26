"""Dibuja las texturas y los iconos propios de la app. Son originales: ninguno sale del juego. No forma parte de la app.

Uso: python3 -I scripts/build_look.py   (necesita numpy y Pillow, solo para esto)
Genera assets/look/*.png y assets/icons/*.svg.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
LOOK, ICONS = ROOT / "assets/look", ROOT / "assets/icons"
RNG = np.random.default_rng(7)


# Texturas

def noise(size, power, stretch=1.0):
    """Ruido que encaja consigo mismo al repetirse, entre -1 y 1."""
    fy, fx = np.meshgrid(np.fft.fftfreq(size), np.fft.fftfreq(size) * stretch, indexing="ij")
    radius = np.hypot(fx, fy)
    radius[0, 0] = 1
    spectrum = np.fft.fft2(RNG.standard_normal((size, size))) / radius ** power
    spectrum[0, 0] = 0
    field = np.real(np.fft.ifft2(spectrum))
    return field / np.abs(field).max()


def tile(name, color, amounts, size=384, relief=0.0):
    base = sum(noise(size, power, stretch) * amount for power, stretch, amount in amounts)
    if relief:  # luz desde arriba a la izquierda, para que parezca tallado
        bumps = noise(size, 1.5)
        base = base + relief * (bumps - np.roll(bumps, (1, 1), (0, 1))) / 0.05
    pixels = np.clip(np.array(color)[None, None] * (1 + base[..., None]), 0, 255).astype(np.uint8)
    Image.fromarray(pixels).save(LOOK / name, optimize=True)


def plate(name, size, border, rim, fill, glow=None, studs=False, inset=False):
    """Placa con marco metálico para usar como border-image: las esquinas no se deforman."""
    scale = 4
    big, edge = size * scale, border * scale
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    radius = 3 * scale
    draw.rounded_rectangle((0, 0, big - 1, big - 1), radius, fill=(6, 5, 4, 255))
    steps = max(4, edge // 2)
    for i in range(steps):  # bisel del metal: oscuro, claro y oscuro
        t = i / (steps - 1)
        light = 0.35 + 0.85 * np.sin(np.pi * t) ** 1.5
        box = scale + i, scale + i, big - 1 - scale - i, big - 1 - scale - i
        draw.rounded_rectangle(box, radius, outline=(*(min(255, int(c * light)) for c in rim), 255))
    inner = scale + steps
    draw.rounded_rectangle((inner, inner, big - 1 - inner, big - 1 - inner), radius // 2, fill=(5, 4, 3, 255))
    top, bottom = fill
    inner += scale
    height = big - 2 * inner
    shade = np.linspace(0, 1, height)[:, None, None]
    body = np.array(top)[None, None] * (1 - shade) + np.array(bottom)[None, None] * shade
    body = np.repeat(body, height, 1)
    body = body * (1 + 0.10 * np.resize(noise(256, 1.2), (height, height)))[..., None]
    image.paste(Image.fromarray(np.clip(body, 0, 255).astype(np.uint8)), (inner, inner))
    draw = ImageDraw.Draw(image)
    line = (0, 0, 0, 150) if inset else (*(min(255, c + 60) for c in top), 255)
    draw.line((inner, inner, big - inner, inner), fill=line, width=scale)
    if glow:
        halo = Image.new("RGBA", image.size, (0, 0, 0, 0))
        ImageDraw.Draw(halo).rounded_rectangle((inner, inner, big - inner, big - inner), radius, outline=(*glow, 200), width=3 * scale)
        image = Image.alpha_composite(image, halo.filter(ImageFilter.GaussianBlur(3 * scale)))
        draw = ImageDraw.Draw(image)
    if studs:
        middle = scale + steps // 2 + scale
        for x in (middle + 2 * scale, big - middle - 2 * scale):
            for y in (middle + 2 * scale, big - middle - 2 * scale):
                size_ = 4.5 * scale
                draw.polygon([(x, y - size_), (x + size_, y), (x, y + size_), (x - size_, y)], fill=(20, 14, 7, 255))
                size_ *= 0.72
                draw.polygon([(x, y - size_), (x + size_, y), (x, y + size_), (x - size_, y)], fill=(*rim, 255))
                draw.polygon([(x, y - size_), (x + size_, y), (x, y)], fill=(*(min(255, c + 70) for c in rim), 255))
    image.resize((size, size), Image.LANCZOS).save(LOOK / name, optimize=True)


def fill(name, border, grain):
    """Centro de un marco con el grano de un material: GTK solo pinta los bordes de un border-image y el centro va como fondo."""
    plain = Image.open(LOOK / f"{name}.png").convert("RGB")
    size = (320, 80) if grain == "metal" else (320, 320)
    edge = border + 5  # deja fuera el brillo del canto, que al estirarse sería una banda
    center = np.asarray(plain.crop((edge, edge, plain.width - edge, plain.height - edge)).resize(size, Image.BICUBIC), float)
    texture = np.asarray(Image.open(LOOK / f"{grain}.png").convert("L").crop((0, 0, *size)), float)
    amount = (texture - texture.mean()) / max(texture.std(), 1e-6)
    pixels = center * (1 + (0.13 if grain == "metal" else 0.10) * np.clip(amount, -2.5, 2.5))[..., None]
    Image.fromarray(np.clip(pixels, 0, 255).astype("uint8")).save(LOOK / f"{name}-fill.png", optimize=True)


def rule(name):
    """Separador: línea que se desvanece con un rombo en el centro."""
    scale, w, h = 4, 360, 13
    image = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0))
    draw, middle = ImageDraw.Draw(image), h * scale // 2
    for x in range(w * scale):
        fade = np.sin(np.pi * x / (w * scale)) ** 0.8
        draw.line((x, middle - 2, x, middle + 1), fill=(184, 142, 78, int(230 * fade)))
    for offset, size in ((0, 6), (-13, 3), (13, 3)):
        x, s = w * scale // 2 + offset * scale, size * scale
        draw.polygon([(x, middle - s), (x + s, middle), (x, middle + s), (x - s, middle)], fill=(16, 12, 7, 255))
        s = int(s * 0.7)
        draw.polygon([(x, middle - s), (x + s, middle), (x, middle + s), (x - s, middle)], fill=(207, 165, 96, 255))
    image.resize((w, h), Image.LANCZOS).save(LOOK / name, optimize=True)


def textures():
    tile("stone.png", (17, 15, 12), [(1.6, 1, 0.55), (0.5, 1, 0.28)], relief=0.10)
    tile("leather.png", (30, 23, 16), [(1.3, 1, 0.35), (0.3, 1, 0.30)], relief=0.22)
    tile("metal.png", (38, 31, 23), [(0.9, 0.06, 0.55), (0.4, 1, 0.15)])
    bronze, gold, iron = (138, 101, 55), (205, 160, 88), (92, 76, 54)
    plate("panel.png", 96, 9, bronze, ((25, 20, 15), (16, 13, 10)), studs=True)
    plate("card.png", 64, 4, iron, ((31, 25, 18), (21, 17, 13)))
    plate("button.png", 48, 5, bronze, ((58, 45, 30), (32, 25, 17)))
    plate("button-hover.png", 48, 5, gold, ((82, 62, 38), (46, 35, 22)), glow=(236, 178, 88))
    plate("button-active.png", 48, 5, bronze, ((26, 20, 13), (44, 34, 22)), inset=True)
    plate("button-main.png", 48, 5, gold, ((142, 92, 32), (84, 48, 14)))
    plate("button-main-hover.png", 48, 5, (240, 198, 120), ((186, 124, 46), (112, 66, 20)), glow=(255, 206, 116))
    plate("button-danger.png", 48, 5, (156, 74, 54), ((112, 36, 26), (62, 18, 14)))
    for name, border, grain in (("panel", 9, "stone"), ("card", 4, "stone"), ("button", 5, "metal"), ("button-hover", 5, "metal"), ("button-active", 5, "metal"),
                                ("button-main", 5, "metal"), ("button-main-hover", 5, "metal"), ("button-danger", 5, "metal")):
        fill(name, border, grain)
    plate("slot.png", 64, 4, iron, ((9, 8, 7), (19, 16, 13)), inset=True)
    plate("slot-hover.png", 64, 4, gold, ((22, 17, 11), (34, 26, 16)), glow=(226, 168, 80), inset=True)
    rule("rule.png")


# Iconos: formas propias en un lienzo de 64, con los mismos metales para que formen un conjunto.

DEFS = """<defs>
<linearGradient id="s" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f1f4f6"/><stop offset=".5" stop-color="#9aa5ae"/><stop offset="1" stop-color="#48515a"/></linearGradient>
<linearGradient id="d" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7f8a94"/><stop offset="1" stop-color="#2b3138"/></linearGradient>
<linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffe9ac"/><stop offset=".5" stop-color="#cc9843"/><stop offset="1" stop-color="#6b430f"/></linearGradient>
<linearGradient id="w" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#b98350"/><stop offset="1" stop-color="#4a2a13"/></linearGradient>
<linearGradient id="l" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#a5734a"/><stop offset="1" stop-color="#45291a"/></linearGradient>
<radialGradient id="r" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#ffb0a0"/><stop offset=".4" stop-color="#d8332a"/><stop offset="1" stop-color="#4d0808"/></radialGradient>
<radialGradient id="b" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#bfe2ff"/><stop offset=".4" stop-color="#2f7be0"/><stop offset="1" stop-color="#0a1c5c"/></radialGradient>
<radialGradient id="e" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#ddffc0"/><stop offset=".4" stop-color="#4bb03a"/><stop offset="1" stop-color="#0b3f12"/></radialGradient>
<radialGradient id="p" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#f4eaff"/><stop offset=".4" stop-color="#a79ab8"/><stop offset="1" stop-color="#3b3148"/></radialGradient>
</defs>"""
BLADE = '<path d="M50 6 58 6 58 14 27 45 19 37Z" fill="url(#s)"/><path d="M58 6 23 41" stroke="#5b656e" stroke-width="1.6"/>'
GRIP = '<path d="M14 35 29 50" stroke="url(#g)" stroke-width="5"/><path d="M20 44 10 54" stroke="url(#l)" stroke-width="6"/><circle cx="9" cy="55" r="4" fill="url(#g)"/>'
SHAFT = '<path d="M10 56 46 20" stroke="url(#w)" stroke-width="5"/>'


def flask(color, level):
    return (f'<path d="M25 8h14v5h-3v8c9 4 14 11 14 20 0 11-8 17-18 17S14 52 14 41c0-9 5-16 14-20v-8h-3Z" fill="#26313a" fill-opacity=".85" stroke="#93a4b0"/>'
            f'<path d="M17 {level}h30c1 13-6 21-15 21S16 {level + 13} 17 {level}Z" fill="url(#{color})" stroke="none"/><path d="M24 28c-4 3-6 8-6 13" stroke="#fff" stroke-opacity=".5" stroke-width="2"/>'
            '<rect x="24" y="5" width="16" height="6" rx="2" fill="url(#w)"/><path d="M26 18h12" stroke="url(#g)" stroke-width="4"/>')


def gem(color):
    return (f'<path d="M32 4 52 18 52 44 32 60 12 44 12 18Z" fill="url(#{color})" stroke="url(#g)" stroke-width="2.5"/>'
            '<path d="M32 4 23 23 32 60 41 23Z M12 18 23 23 41 23 52 18 M12 44 23 23 M52 44 41 23" fill="none" stroke="#fff" stroke-opacity=".38" stroke-width="1.4"/>'
            '<path d="M32 7 24 22 14 18Z" fill="#fff" fill-opacity=".34" stroke="none"/>')


def support(color):
    return (f'<circle cx="32" cy="32" r="25" fill="url(#d)"/><circle cx="32" cy="32" r="25" fill="none" stroke="url(#g)" stroke-width="3"/>'
            f'<path d="M32 13 47 25 42 46 22 46 17 25Z" fill="url(#{color})"/><path d="M32 13 32 46 M17 25 47 25" stroke="#fff" stroke-opacity=".35" stroke-width="1.4"/>')


SHAPES = {
    "sword": BLADE + GRIP,
    "greatsword": '<path d="M48 3 61 3 61 16 29 48 16 35Z" fill="url(#s)"/><path d="M61 3 22 42 M53 5 23 35" stroke="#5b656e" stroke-width="1.6"/><path d="M9 32 32 55" stroke="url(#g)" stroke-width="6"/><path d="M19 45 7 57" stroke="url(#l)" stroke-width="6"/><circle cx="7" cy="57" r="4.5" fill="url(#r)"/>',
    "dagger": '<path d="M46 12 53 11 52 18 30 41 23 34Z" fill="url(#s)"/><path d="M53 11 27 37" stroke="#5b656e" stroke-width="1.5"/><path d="M18 31 33 46" stroke="url(#g)" stroke-width="5"/><path d="M24 40 13 51" stroke="url(#l)" stroke-width="6"/>',
    "claw": '<path d="M14 40C10 24 14 12 22 4c-1 12 2 20 6 30Z M27 36C26 20 30 9 38 2c-2 12 0 21 3 32Z M41 37C42 23 47 13 55 8c-4 11-3 19-3 30Z" fill="url(#s)"/><path d="M12 40c12-7 30-7 42 0l-3 9c-10-6-26-6-36 0Z" fill="url(#g)"/><path d="M19 50c8-4 18-4 26 0l-3 8c-6-3-14-3-20 0Z" fill="url(#l)"/>',
    "axe": SHAFT + '<path d="M36 14C46 6 56 8 60 18c-3 9-9 15-18 18-1-6-2-9-5-12Z" fill="url(#s)"/><path d="M60 18C57 27 51 33 42 36" stroke="#fff" stroke-width="2"/><path d="M36 14 46 26" stroke="url(#g)" stroke-width="4"/>',
    "greataxe": SHAFT + '<path d="M33 12C40 2 54 0 62 10c-4 4-10 7-15 8Z M50 29c2 8 1 14-5 22 9-1 15-8 16-17Z" fill="url(#s)"/><path d="M35 17c-8 1-15 6-18 14 8 1 15-1 20-7Z M46 28c0 9-4 16-13 19-1-8 2-14 8-18Z" fill="url(#s)"/><circle cx="42" cy="23" r="6" fill="url(#g)"/>',
    "mace": SHAFT + '<path d="M38 8 56 26 50 34 30 14Z" fill="url(#d)"/><circle cx="46" cy="18" r="11" fill="url(#s)"/><path d="M46 3v6 M46 27v6 M31 18h6 M55 18h6 M36 8l4 4 M52 24l4 4 M56 8l-4 4" stroke="url(#g)" stroke-width="4"/>',
    "greatmace": SHAFT + '<path d="M30 8 42 2 62 22 56 34 44 38 26 20Z" fill="url(#s)"/><path d="M30 8 56 34 M42 2 44 14 62 22 M26 20 38 18 44 38" fill="none" stroke="#3f474f" stroke-width="1.8"/><path d="M27 27 37 37" stroke="url(#g)" stroke-width="5"/>',
    "spear": '<path d="M6 58 42 22" stroke="url(#w)" stroke-width="4.5"/><path d="M60 4 55 27 45 29 35 19 37 9Z" fill="url(#s)"/><path d="M60 4 40 24" stroke="#5b656e" stroke-width="1.6"/><path d="M34 21 43 30" stroke="url(#g)" stroke-width="5"/><path d="M36 28c-2 6-6 8-11 8 0-5 3-9 9-10Z" fill="url(#r)"/>',
    "flail": '<path d="M8 58 28 36" stroke="url(#w)" stroke-width="6"/><path d="M28 35C22 22 30 12 41 16" fill="none" stroke="url(#s)" stroke-width="3.5" stroke-dasharray="4 2.5"/><circle cx="46" cy="25" r="11" fill="url(#d)"/><path d="M46 8v6 M46 36v7 M29 25h6 M57 25h6 M34 13l5 5 M53 32l5 5 M58 13l-5 5 M34 37l5-5" stroke="url(#s)" stroke-width="3.5"/>',
    "staff": '<path d="M8 58 40 24" stroke="url(#w)" stroke-width="5"/><path d="M38 28C28 18 34 4 48 4c10 0 14 12 6 18" fill="none" stroke="url(#g)" stroke-width="5"/><circle cx="46" cy="16" r="8" fill="url(#b)"/>',
    "quarterstaff": '<path d="M9 55 55 9" stroke="url(#w)" stroke-width="6"/><path d="M5 59 19 45 M45 19 59 5" stroke="url(#s)" stroke-width="8"/><path d="M20 44 24 40 M40 24 44 20" stroke="url(#g)" stroke-width="8"/>',
    "wand": '<path d="M13 53 40 24" stroke="url(#w)" stroke-width="5"/><path d="M37 28 46 32 52 8 32 19Z" fill="url(#g)"/><circle cx="46" cy="17" r="6.5" fill="url(#b)"/><path d="M57 5l1 4 M61 13l-4 1 M51 3l0 3" stroke="#bfe2ff" stroke-width="2"/>',
    "sceptre": '<path d="M12 54 34 32" stroke="url(#g)" stroke-width="6"/><path d="M31 27 37 9 47 15 57 9 55 25 61 33 47 39 39 37Z" fill="url(#g)"/><circle cx="46" cy="24" r="7.5" fill="url(#r)"/><circle cx="11" cy="55" r="4" fill="url(#r)"/>',
    "bow": '<path d="M20 5C44 10 56 26 58 44c0 0-4 0-6-2C48 26 38 16 22 11Z" fill="url(#w)"/><path d="M20 7 56 43" stroke="#e8dfc8" stroke-width="1.5"/><path d="M10 54 50 14" stroke="url(#w)" stroke-width="2.5"/><path d="M56 8 53 19 45 11Z" fill="url(#s)"/><path d="M6 58 9 47 17 55Z" fill="url(#r)"/><path d="M42 20 46 25" stroke="url(#g)" stroke-width="7"/>',
    "crossbow": '<path d="M10 56 46 20" stroke="url(#w)" stroke-width="8"/><path d="M22 8C38 6 58 24 56 42" fill="none" stroke="url(#s)" stroke-width="6"/><path d="M22 9 29 35 55 42" fill="none" stroke="#e8dfc8" stroke-width="1.6"/><path d="M24 40 54 10" stroke="url(#s)" stroke-width="2.5"/><path d="M60 4 57 15 49 7Z" fill="url(#s)"/><path d="M20 42 28 52" stroke="url(#g)" stroke-width="4"/>',
    "talisman": '<path d="M32 4c5 6 5 10 0 16-5-6-5-10 0-16Z" fill="url(#e)"/><path d="M14 22c10-6 26-6 36 0 4 16-4 30-18 38C18 52 10 38 14 22Z" fill="url(#w)"/><path d="M20 27l9 5-7 3Z M44 27l-9 5 7 3Z" fill="url(#e)"/><path d="M26 45h12 M28 45l2 5 2-5 2 5 2-5" fill="none" stroke="#f2e6c9" stroke-width="2"/><path d="M12 22 5 10 M52 22 59 10" stroke="url(#g)" stroke-width="4"/>',
    "trap": '<path d="M8 36a24 18 0 0 1 48 0" fill="none" stroke="url(#s)" stroke-width="6"/><path d="M8 36l5 12 5-10 5 13 5-12 4 13 5-13 5 12 5-13 4 10 5-12" fill="url(#s)"/><ellipse cx="32" cy="39" rx="11" ry="4" fill="url(#g)"/>',
    "shield": '<path d="M32 4 55 12c1 22-6 38-23 48C15 50 8 34 9 12Z" fill="url(#d)" stroke="url(#g)" stroke-width="4"/><path d="M32 13v38 M17 26h30" stroke="url(#g)" stroke-width="4"/><circle cx="32" cy="26" r="7" fill="url(#g)"/>',
    "buckler": '<circle cx="32" cy="32" r="26" fill="url(#l)" stroke="url(#s)" stroke-width="5"/><circle cx="32" cy="32" r="15" fill="none" stroke="url(#g)" stroke-width="2.5"/><circle cx="32" cy="32" r="8" fill="url(#s)"/><g fill="url(#g)"><circle cx="32" cy="11" r="2.4"/><circle cx="32" cy="53" r="2.4"/><circle cx="11" cy="32" r="2.4"/><circle cx="53" cy="32" r="2.4"/></g>',
    "focus": '<path d="M14 46C8 26 20 8 32 4c12 4 24 22 18 42L32 60Z" fill="url(#g)"/><circle cx="32" cy="30" r="13" fill="url(#b)"/><path d="M26 24c2-3 5-4 8-4" stroke="#fff" stroke-width="2.5"/><path d="M18 48h28" stroke="#5a3a10" stroke-width="2"/>',
    "quiver": '<path d="M24 24 31 6 M32 22 40 4 M39 23 48 9" stroke="url(#w)" stroke-width="3"/><path d="M27 9 31 3 35 9 31 14Z M36 7 41 1 45 8 40 12Z M44 12 49 5 53 12 48 17Z" fill="url(#r)"/><path d="M19 20 46 24 38 60 14 56Z" fill="url(#l)"/><path d="M19 22 46 26 M15 50 39 54" stroke="url(#g)" stroke-width="5"/>',
    "helmet": '<path d="M12 34C12 14 22 5 32 5s20 9 20 29l-2 20-11 5V40l-7-6-7 6v19l-11-5Z" fill="url(#s)"/><path d="M32 5v30" stroke="url(#g)" stroke-width="5"/><path d="M14 31c6-3 10-3 15 2 M50 31c-6-3-10-3-15 2" fill="none" stroke="#1a1d20" stroke-width="4"/>',
    "body": '<path d="M20 6 27 12h10l7-6 14 9-5 14-6-2v30c-9 5-21 5-30 0V27l-6 2L6 15Z" fill="url(#s)"/><path d="M27 12c1 7 9 7 10 0" fill="none" stroke="#2b3138" stroke-width="2.5"/><path d="M32 18v37 M20 34c8 5 16 5 24 0 M20 45c8 5 16 5 24 0" fill="none" stroke="#48515a" stroke-width="2"/><path d="M7 16 18 24 M57 16 46 24" stroke="url(#g)" stroke-width="4"/><circle cx="32" cy="26" r="4" fill="url(#g)"/>',
    "gloves": '<path d="M14 58 16 34 9 24c-2-4 3-7 6-4l5 6V9c0-5 6-5 6 0V6c0-5 7-5 7 0v3c0-5 6-4 6 0v5c1-4 6-4 6 1v23l-4 20Z" fill="url(#l)"/><path d="M26 9v17 M33 9v17 M39 13v14" stroke="#2b1a10" stroke-width="1.8"/><path d="M15 43h28l-2 15H14Z" fill="url(#s)"/><path d="M15 44h28 M14 56h27" stroke="url(#g)" stroke-width="3.5"/>',
    "boots": '<path d="M20 5h21l-2 30 17 10c4 3 4 9 2 13H17Z" fill="url(#l)"/><path d="M17 58h42" stroke="#1d120b" stroke-width="4"/><path d="M20 7h21 M19 22h21" stroke="url(#g)" stroke-width="4"/><path d="M22 24h15l-1 13 9 6H19Z" fill="url(#s)"/>',
    "amulet": '<path d="M10 5C10 28 20 34 32 36 44 34 54 28 54 5" fill="none" stroke="url(#g)" stroke-width="3" stroke-dasharray="4 2"/><path d="M32 30 44 42 32 60 20 42Z" fill="url(#g)"/><path d="M32 36 39 43 32 53 25 43Z" fill="url(#r)"/>',
    "ring": '<ellipse cx="32" cy="40" rx="19" ry="18" fill="none" stroke="url(#g)" stroke-width="7"/><path d="M22 20 26 9h12l4 11-10 9Z" fill="url(#b)" stroke="url(#g)" stroke-width="2.5"/><path d="M26 9 32 28 38 9 M22 20h20" fill="none" stroke="#fff" stroke-opacity=".5" stroke-width="1.3"/>',
    "belt": '<path d="M3 24C20 32 44 32 61 24v16C44 48 20 48 3 40Z" fill="url(#l)"/><path d="M5 28c17 7 37 7 54 0 M5 37c17 7 37 7 54 0" fill="none" stroke="#2a180d" stroke-width="1.6" stroke-dasharray="3 2"/><rect x="21" y="21" width="22" height="26" rx="4" fill="url(#g)"/><rect x="27" y="28" width="10" height="12" rx="2" fill="url(#r)"/>',
    "life-flask": flask("r", 33), "mana-flask": flask("b", 33),
    "charm": '<path d="M32 4v12" stroke="url(#l)" stroke-width="4"/><path d="M32 14 48 26 44 50 32 60 20 50 16 26Z" fill="url(#g)"/><path d="M32 22 41 29 38 45 32 51 26 45 23 29Z" fill="url(#e)"/>',
    "jewel": '<path d="M20 8h24l14 16-26 34L6 24Z" fill="url(#e)" stroke="url(#g)" stroke-width="2.5"/><path d="M6 24h52 M20 8 24 24 32 58 40 24 44 8" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="1.5"/>',
    "gem-str": gem("r"), "gem-dex": gem("e"), "gem-int": gem("b"), "gem-any": gem("p"),
    "support-str": support("r"), "support-dex": support("e"), "support-int": support("b"), "support-any": support("p"),
    "orb": '<circle cx="32" cy="32" r="25" fill="url(#g)"/><path d="M32 7c-10 8-10 42 0 50 M32 7c10 8 10 42 0 50 M8 26c14 7 34 7 48 0 M8 39c14 7 34 7 48 0" fill="none" stroke="#5a3a10" stroke-width="2.2"/><circle cx="32" cy="32" r="8" fill="url(#r)" stroke="#5a3a10" stroke-width="2"/><path d="M16 19c4-5 8-7 12-8" stroke="#fff6d8" stroke-width="3"/>',
    "character": '<path d="M12 60C12 44 20 38 32 38s20 6 20 22Z" fill="url(#l)"/><path d="M17 27C17 12 24 5 32 5s15 7 15 22l-4 13-11 6-11-6Z" fill="url(#s)"/><path d="M32 5v25" stroke="url(#g)" stroke-width="4"/><path d="M20 26l9 3-1 4-8-2Z M44 26l-9 3 1 4 8-2Z" fill="#15181b"/>',
    "inspect": '<path d="M42 42 58 58" stroke="url(#w)" stroke-width="8"/><circle cx="27" cy="27" r="20" fill="url(#b)" fill-opacity=".55" stroke="url(#g)" stroke-width="5"/><path d="M27 15 36 27 27 39 18 27Z" fill="url(#g)"/>',
    "tome": '<path d="M10 8c0-3 2-4 5-4h37v48H16c-4 0-6 2-6 5Z" fill="url(#l)"/><path d="M12 56c0-3 2-4 5-4h35v7H16c-3 0-4-1-4-3Z" fill="#e8dcc0"/><path d="M15 4v48" stroke="url(#g)" stroke-width="3"/><path d="M34 14 43 28 34 42 25 28Z" fill="url(#g)"/><circle cx="34" cy="28" r="5" fill="url(#r)"/>',
    "keys": '<rect x="4" y="16" width="56" height="34" rx="5" fill="url(#d)" stroke="url(#g)" stroke-width="3"/><g fill="url(#s)"><rect x="11" y="23" width="8" height="7" rx="1.5"/><rect x="22" y="23" width="8" height="7" rx="1.5"/><rect x="33" y="23" width="8" height="7" rx="1.5"/><rect x="44" y="23" width="9" height="7" rx="1.5"/><rect x="17" y="36" width="30" height="7" rx="1.5"/></g>',
    "cog": '<g stroke="url(#g)" stroke-width="9"><path d="M32 4v56 M4 32h56 M12 12l40 40 M52 12 12 52"/></g><circle cx="32" cy="32" r="19" fill="url(#g)"/><circle cx="32" cy="32" r="9" fill="#191410" stroke="#5a3a10" stroke-width="2"/>',
    "tree": '<path d="M32 58V34 M32 44 14 26 M32 40 50 24 M32 34V10 M14 26V12 M50 24V12" stroke="url(#g)" stroke-width="3.5"/><g stroke="url(#g)" stroke-width="2.5"><circle cx="32" cy="55" r="5" fill="url(#b)"/><circle cx="14" cy="26" r="6" fill="url(#r)"/><circle cx="50" cy="24" r="6" fill="url(#e)"/><circle cx="32" cy="10" r="7" fill="url(#p)"/><circle cx="14" cy="10" r="4" fill="url(#d)"/><circle cx="50" cy="10" r="4" fill="url(#d)"/></g>',
}


def icons():
    for name, body in SHAPES.items():
        (ICONS / f"pc-{name}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">{DEFS}'
            f'<g stroke="#120d08" stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round">{body}</g></svg>\n', "utf-8")


if __name__ == "__main__":
    for folder in (LOOK, ICONS):
        folder.mkdir(exist_ok=True)
    textures()
    icons()
