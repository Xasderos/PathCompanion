"""Dibuja las texturas propias de la app (los iconos, build_icons.py). Son originales: ninguno sale del juego. No forma parte de la app.

Uso: python3 -I scripts/build_look.py   (necesita numpy y Pillow, solo para esto)
Genera assets/look/*.png.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
LOOK = ROOT / "assets/look"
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


if __name__ == "__main__":
    LOOK.mkdir(exist_ok=True)
    textures()
