"""Dibuja los iconos propios de la app con relieve, luz y materiales. Son originales: ninguno sale del juego. No forma parte de la app.

Uso: python3 -I scripts/build_icons.py [nombre…]   (necesita numpy, Pillow y rsvg-convert, solo para esto)
Genera assets/icons/*.png. Con nombres, solo esos.

Cada icono es una lista de piezas, de atrás adelante. De la silueta de cada una se calcula el relieve por la distancia al borde (una hoja queda
con su arista, una piedra con sus facetas) y con él la luz, según el material.
"""
import io
import subprocess
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

ICONS = Path(__file__).resolve().parents[1] / "assets/icons"
UNIT = 6  # píxeles por unidad al dibujar; el lienzo mide 64 unidades
SIZE = 64 * UNIT
OUTPUT, SMALL = 128, 96


# Formas: trozos de SVG con el origen en el centro del lienzo

def P(d):
    return f'<path d="{d}"/>'


def S(d, width, cap="round"):
    return f'<path d="{d}" fill="none" stroke="#fff" stroke-width="{width}" stroke-linecap="{cap}" stroke-linejoin="round"/>'


def C(x, y, r, ry=None):
    return f'<ellipse cx="{x}" cy="{y}" rx="{r}" ry="{ry or r}"/>'


def R(x, y, w, h, r=0):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"/>'


def M(*shapes):
    """La forma y su reflejo."""
    half = "".join(shapes)
    return f'{half}<g transform="scale(-1 1)">{half}</g>'


def T(transform, *shapes):
    return f'<g transform="{transform}">{"".join(shapes)}</g>'


@dataclass
class Part:
    material: str
    shape: str
    bevel: float = 2.5   # hasta dónde llega el relieve desde el borde
    cut: str = ""        # surcos
    rise: str = ""       # adornos en relieve
    depth: float = 1.0
    flat: bool = False   # bisel recto en vez de redondeado


@dataclass
class Metal:
    color: tuple
    grain: float
    shine: float


METALS = {
    "steel": Metal((178, 188, 198), 0.05, 1.0), "iron": Metal((104, 109, 116), 0.13, 0.55), "dark": Metal((62, 62, 68), 0.16, 0.5),
    "gold": Metal((222, 164, 70), 0.06, 1.0), "bronze": Metal((156, 104, 56), 0.12, 0.7), "silver": Metal((208, 210, 214), 0.05, 1.0),
}
CLOTHS = {
    "wood": ((126, 80, 44), 0.24), "darkwood": ((78, 50, 32), 0.26), "leather": ((124, 76, 44), 0.17), "darkleather": ((74, 49, 34), 0.2),
    "cloth": ((88, 78, 128), 0.09), "crimson": ((138, 34, 30), 0.12), "green": ((66, 84, 48), 0.14), "bone": ((214, 200, 166), 0.1),
    "paper": ((222, 206, 170), 0.07), "string": ((222, 212, 186), 0.04), "black": ((18, 15, 13), 0.1), "feather": ((112, 128, 82), 0.2),
}
STONES = {
    "ruby": (232, 32, 30), "emerald": (44, 186, 62), "sapphire": (40, 112, 240), "topaz": (250, 178, 30), "amethyst": (158, 66, 226), "diamond": (206, 220, 236),
    "jade": (64, 168, 124), "amber": (232, 116, 24), "pearl": (236, 224, 214), "lapis": (30, 62, 176), "onyx": (62, 52, 84), "clear": (176, 156, 206),
}


# Cálculo

def raster(shapes, view):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="-32 -32 64 64"><g fill="#fff" transform="{view}">{shapes}</g></svg>'
    png = subprocess.run(["rsvg-convert"], input=svg.encode(), capture_output=True, check=True).stdout
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"), float)[..., 3] / 255


def blur(field, units):
    """Desenfoque gaussiano, con el borde del lienzo a cero."""
    radius = max(1, int(units * UNIT * 3))
    kernel = np.exp(-0.5 * (np.arange(-radius, radius + 1) / (units * UNIT)) ** 2)
    kernel /= kernel.sum()
    size = SIZE + 2 * radius
    size = 2 ** int(np.ceil(np.log2(size)))
    line = np.fft.rfft(kernel, size)
    for axis in (0, 1):
        shape = (-1, 1) if axis == 0 else (1, -1)
        field = np.fft.irfft(np.fft.rfft(field, size, axis) * line.reshape(shape), size, axis)
        field = np.take(field, range(radius, radius + SIZE), axis)
    return field


def distance(mask, limit):
    """Distancia al borde en unidades, hasta «limit»."""
    inside, reach = mask > 0.5, int(limit * UNIT) + 2
    across = np.where(inside, float(reach), 0.0)
    for step in range(1, reach):
        for side in (1, -1):
            moved = np.zeros_like(inside)
            source = inside[:, step:] if side == 1 else inside[:, :-step]
            if side == 1:
                moved[:, :-step] = source
            else:
                moved[:, step:] = source
            across = np.where(inside & ~moved, np.minimum(across, step), across)
    best = across ** 2
    for step in range(1, reach):
        for side in (1, -1):
            moved = np.zeros_like(across)
            if side == 1:
                moved[:-step] = across[step:]
            else:
                moved[step:] = across[:-step]
            best = np.minimum(best, moved ** 2 + step ** 2)
    return np.sqrt(best) / UNIT


def noise(rng, power, stretch=1.0, turn=0.0):
    fy, fx = np.meshgrid(np.fft.fftfreq(SIZE), np.fft.fftfreq(SIZE), indexing="ij")
    along, across = fx * np.cos(turn) + fy * np.sin(turn), fy * np.cos(turn) - fx * np.sin(turn)
    radius = np.hypot(along * stretch, across)
    radius[0, 0] = 1
    spectrum = np.fft.fft2(rng.standard_normal((SIZE, SIZE))) / radius ** power
    spectrum[0, 0] = 0
    field = np.real(np.fft.ifft2(spectrum))
    return np.clip(field / (2.5 * field.std()), -1, 1)


LIGHT = np.array((-0.50, -0.62, 0.60))
LIGHT /= np.linalg.norm(LIGHT)
HALF = LIGHT + np.array((0, 0, 1))
HALF /= np.linalg.norm(HALF)


def normals(height, strength):
    dy, dx = np.gradient(height * UNIT)
    field = np.stack((-dx * strength, -dy * strength, np.ones_like(dx)), -1)
    return field / np.linalg.norm(field, axis=-1, keepdims=True)


def relief(part, mask, view):
    away = distance(mask, part.bevel)
    t = np.clip(away / part.bevel, 0, 1)
    height = t * part.bevel if part.flat else np.sqrt(1 - (1 - t) ** 2) * part.bevel
    height = blur(height, 0.12 if part.flat else 0.25)
    if part.rise:
        shape = raster(part.rise, view)
        height += np.sqrt(1 - (1 - np.clip(distance(shape, 0.9) / 0.9, 0, 1)) ** 2) * 0.9
    if part.cut:
        height -= blur(raster(part.cut, view), 0.18) * 0.9
    return height * part.depth


def metal(part, height, rng, turn):
    kind = METALS[part.material]
    scratches = noise(rng, 0.6, 0.12, turn)
    blotches = noise(rng, 1.4)
    n = normals(height + 0.05 * kind.grain * 10 * noise(rng, 1.1), 1.15)
    # Lo que refleja: cielo claro arriba a la izquierda, horizonte oscuro y un rebote cálido abajo.
    up = -(n[..., 0] * 0.62 + n[..., 1] * 0.78) * n[..., 2] * 2
    sky = np.clip(up * 1.25 + 0.42, 0, 1) ** 1.4
    ground = np.clip(-up - 0.45, 0, 1) * 0.55
    diffuse = np.clip(n @ LIGHT, 0, 1)
    shine = np.clip(n @ HALF, 0, 1) ** 38
    tone = 0.12 + 0.42 * diffuse + 0.75 * sky * (0.5 + 0.5 * kind.shine)
    tone *= 1 + kind.grain * (1.5 * scratches + 1.3 * blotches)
    color = np.array(kind.color, float)
    tinted = color[None, None] * tone[..., None]
    tinted += ground[..., None] * np.array((120, 78, 40)) * kind.shine
    worn = np.clip(height - blur(height, 0.9), 0, 1) * (0.6 + 0.8 * np.clip(blotches, -0.4, 1))  # cantos gastados
    return tinted + (shine * 150 * kind.shine + worn * 70)[..., None] * (0.55 + 0.45 * color / color.max())


def cloth(part, height, rng, turn):
    color, amount = CLOTHS[part.material]
    if "wood" in part.material:
        grain = noise(rng, 1.0, 0.05, turn)
        bumps = grain * 0.22
    elif part.material in ("cloth", "crimson", "green", "string"):
        grain = 0.6 * noise(rng, 1.7) + 0.4 * noise(rng, 0.3)
        bumps = 0.35 * noise(rng, 2.2)
    elif part.material == "feather":
        grain, bumps = noise(rng, 0.7, 0.1, turn), 0
    else:
        grain = 0.65 * noise(rng, 1.5) + 0.35 * noise(rng, 0.5)
        bumps = 0.14 * noise(rng, 0.9)
    n = normals(height + bumps, 0.95)
    diffuse = np.clip(n @ LIGHT, 0, 1)
    shine = np.clip(n @ HALF, 0, 1) ** (14 if "leather" in part.material or "wood" in part.material else 5)
    tone = (0.20 + 1.05 * diffuse) * (1 + 1.4 * amount * grain)
    return np.array(color, float)[None, None] * tone[..., None] + shine[..., None] * np.array((62, 54, 44)) * (0.7 if "leather" in part.material or "wood" in part.material else 0.25)


def stone(part, mask, height):
    """Piedra tallada: la luz entra por arriba y sale por el lado contrario, y cada faceta devuelve un tono."""
    color = np.array(STONES[part.material], float)
    n = normals(height, 1.0)
    ys, xs = np.nonzero(mask > 0.5)
    middle_x, middle_y = xs.mean(), ys.mean()
    y, x = np.mgrid[0:SIZE, 0:SIZE]
    reach = max(np.ptp(xs), np.ptp(ys)) / 2
    dx, dy = (x - middle_x) / reach, (y - middle_y) / reach
    angle, away = np.arctan2(dy, dx), np.hypot(dx, dy)
    slope = np.clip(1 - n[..., 2], 0, 1)
    table = np.clip(1 - slope * 9, 0, 1)
    inner = 0.5 + 0.5 * np.sign(np.sin(angle * 5 + 0.7)) * np.sign(np.sin(away * 9 + 0.4))  # facetas del fondo, vistas a través de la mesa
    through = np.clip(0.42 + 0.62 * (dx * 0.62 + dy * 0.78), 0, 1.2)
    diffuse = np.clip(n @ LIGHT, 0, 1)
    tone = 0.16 + 0.62 * through + 0.62 * np.clip(diffuse - 0.55, 0, 1) * (1 - table) * 2 + table * 0.17 * (inner - 0.4)
    glow = np.clip(through - 0.55, 0, 1) * 1.1
    result = color[None, None] * tone[..., None] + glow[..., None] * (0.55 * color + 60)
    shine = np.clip(n @ HALF, 0, 1) ** 60 * (1 - table) + 0.75 * table * np.clip(1 - np.abs((dx + dy) * 1.25 + 0.55) * 3.2, 0, 1)
    return result + shine[..., None] * np.array((190, 190, 200))


def pearl(part, height):
    color = np.array(STONES[part.material], float)
    n = normals(height, 0.8)
    diffuse, shine = np.clip(n @ LIGHT, 0, 1), np.clip(n @ HALF, 0, 1) ** 40
    rim = np.clip(-(n[..., 0] + n[..., 1]), -1, 0) * -0.25
    return color[None, None] * (0.22 + 0.78 * diffuse + rim)[..., None] + shine[..., None] * 170


def draw(name, view, parts):
    seed = np.random.default_rng(zlib.crc32(name.encode()))
    turn = np.pi / 4 if "rotate(45" in view else np.pi / 2
    canvas, alpha = np.zeros((SIZE, SIZE, 3)), np.zeros((SIZE, SIZE))
    for part in parts:
        rng = np.random.default_rng(seed.integers(1 << 30))
        if part.material in ("shine", "ink", "glow"):  # pintura: brillo, sombra o luz de color
            paint = blur(raster(part.shape, view), 0.1 * part.bevel) * part.depth
            if part.material == "glow":
                paint = paint[..., None] * np.array((255, 236, 190)) * 0.8
                canvas = canvas + paint * alpha[..., None]
            else:
                target = 255.0 if part.material == "shine" else 6.0
                paint = (paint * alpha)[..., None]
                canvas = canvas * (1 - paint) + target * paint
            continue
        mask = raster(part.shape, view)
        height = relief(part, mask, view)
        if part.material in METALS:
            color = metal(part, height, rng, turn)
        elif part.material in CLOTHS:
            color = cloth(part, height, rng, turn)
        elif part.material == "pearl":
            color = pearl(part, height)
        else:
            color = stone(part, mask, height)
        hollow = np.clip(blur(height, 0.7) - height, 0, 1) * (mask > 0.5)  # la suciedad se queda en los huecos
        color = np.clip(color, 0, 255) * np.clip(1 - 1.5 * hollow, 0.2, 1)[..., None]
        edge = np.clip(distance(mask, 0.7) / 0.7, 0, 1)
        color *= (0.32 + 0.68 * edge)[..., None]
        shadow = np.roll(blur(mask, 0.9), (int(1.0 * UNIT), int(0.7 * UNIT)), (0, 1))  # sombra sobre lo que hay detrás
        canvas *= (1 - 0.72 * np.clip(shadow, 0, 1))[..., None]
        canvas = canvas * (1 - mask[..., None]) + color * mask[..., None]
        alpha = np.maximum(alpha, mask)
    fall = np.linspace(1.10, 0.82, SIZE)[:, None, None]  # más luz arriba
    canvas = np.clip(canvas * fall, 0, 255)
    canvas = 255 * (canvas / 255) ** 0.92
    ring = np.clip(blur(alpha, 0.45) * 2.4, 0, 1)  # contorno oscuro, para que destaque sobre cualquier fondo
    total = np.maximum(alpha, ring * 0.85)
    pixels = np.dstack((canvas * alpha[..., None] / np.maximum(total, 1e-6)[..., None], total * 255))
    image = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8), "RGBA")
    size = SMALL if name.count("-") > 1 else OUTPUT
    # Reducir con el color multiplicado por la opacidad evita bordes sucios.
    return image.convert("RGBa").resize((size, size), Image.LANCZOS).convert("RGBA")


# Dibujos

TILT = "rotate(45)"  # las armas se dibujan de pie, con la punta arriba, y se inclinan
HEAVY = "translate(-4 4) rotate(45) scale(0.86)"  # las de cabeza ancha, que si no se saldrían
A = Part


def wraps(top, bottom, width, step=2.6):
    return "".join(S(f"M{-width} {y + 1.2}L{width} {y - 1.2}", 0.8) for y in np.arange(top + 1.5, bottom, step))


def shaft(top, bottom, width=2.0, material="wood"):
    return A(material, R(-width, top, 2 * width, bottom - top, width / 2), width)


def band(y, width, height=2.4, material="gold"):
    return A(material, R(-width, y, 2 * width, height, 0.8), 1.2)


def flask(color):
    glass = "M-5 -21H5V-13C14 -10 19 -3 19 7C19 19 11 26 0 26S-19 19 -19 7C-19 -3 -14 -10 -5 -13Z"
    return "", [A("dark", P(glass), 3), A(color, P("M-16 3C-8 0 7 6 16 2C18 14 11 23.5 0 23.500S-18 14 -16 3Z"), 7),
                A("shine", P("M-16 3C-8 0 7 6 16 2C10 8 -8 6 -16 3Z"), 2, depth=0.35),
                A("shine", S("M-14.5 0C-13 -5 -9 -8 -6 -9", 2), 4, depth=0.6), A("shine", S("M15 10C14 16 10 20 6 21.5", 1.2), 4, depth=0.35),
                A("wood", R(-4.5, -28, 9, 9, 1.5), 2), A("gold", R(-7, -21, 14, 4, 1.6), 1.8), A("gold", S("M-7 -11.500C-3 -9.5 3 -9.5 7 -11.5", 2.2), 1.1),
                A("gold", C(0, -8, 2.6), 1.3)]


SIGILS = {
    "fire": P("M1 -11C3 -5 9 -2 8 5C7 11 -7 11 -8 4C-8 0 -5 -1 -5 -5C-2 -4 -1 -2 -1 0C2 -3 2 -7 1 -11Z"),
    "cold": "".join(T(f"rotate({a})", S("M0 0V-10M0 -6L-3 -9M0 -6L3 -9", 1.7)) for a in range(0, 360, 60)),
    "lightning": P("M3 -12L-7 1.500H-1L-4 12L7 -3H1Z"),
    "chaos": S("M0 -1C3 -4 7 -1 5 3C3 8 -5 8 -7 2C-9 -5 -2 -11 5 -9", 2.6) + C(0, 0.5, 1.7),
    "minion": '<path fill-rule="evenodd" d="M0 -10C7 -10 9 -5 8.5 0C8 3 5 4 4.5 5V9H-4.500V5C-5 4 -8 3 -8.5 0C-9 -5 -7 -10 0 -10Z'
              'M-3.5 -2.500A2.2 2.2 0 1 0 -3.4 -2.500ZM3.6 -2.500A2.2 2.2 0 1 0 3.7 -2.500Z"/>',
    "projectile": S("M-8 8L5 -5", 2.2) + P("M10 -10L7 1L-1 -7Z") + S("M-9 4L-5 5L-4 9", 1.8),
    "melee": S("M-8 -9L6 6M8 -9L-6 6", 2.6) + S("M2 8L8 3M-2 8L-8 3", 2),
    "buff": '<path fill-rule="evenodd" d="M0 -10A10 10 0 1 0 0.01 -10ZM0 -7.600A7.6 7.6 0 1 1 -0.01 -7.600Z"/>' + C(0, 0, 3.5),
    "spell": P("M0 -12L2.5 -2.500L12 0L2.5 2.500L0 12L-2.5 2.500L-12 0L-2.5 -2.500Z"),
}


def gem(color, sigil=""):
    outline = "M0 -29L15 -21L22 -7V8L14 21L0 29L-14 21L-22 8V-7L-15 -21Z"
    parts = [A("gold", P(outline), 2.2), A(color, T("scale(0.9)", P(outline)), 7, flat=True)]
    claws = "".join(T(f"rotate({a})", P("M-3 -31L0 -27L3 -31L2 -22L0 -20L-2 -22Z")) for a in (0, 180))
    if sigil:
        parts += [A("ink", T("translate(0.7 0.9)", SIGILS[sigil]), 3, depth=0.7), A("glow", SIGILS[sigil], 1)]
    return "", [*parts, A("gold", claws, 1.4)]


def support(color, sigil=""):
    outline = "M0 -17L16 -5L10 14H-10L-16 -5Z"
    marks = "".join(T(f"rotate({a})", P("M-3.5 -31L0 -26L3.5 -31L3 -22H-3Z")) for a in range(0, 360, 72))
    parts = [A("bronze", marks, 1.6), A("gold", C(0, 0, 27), 3), A("dark", C(0, 0, 22.5), 2, cut="".join(T(f"rotate({a})", S("M0 -21V-17", 1.4)) for a in range(36, 396, 72))),
             A("gold", T("scale(1.12)", P(outline)), 1.6), A(color, P(outline), 5, flat=True)]
    if sigil:
        mark = T("scale(0.82)", SIGILS[sigil])
        parts += [A("ink", T("translate(0.6 0.8)", mark), 3, depth=0.7), A("glow", mark, 1)]
    return "", parts


def ring(stone_=None, metal_="gold"):
    band_ = '<path fill-rule="evenodd" d="M0 -10A18.5 18.5 0 1 0 0.01 -10ZM0 -4.500A13.5 13.5 0 1 1 -0.01 -4.500Z"/>'
    if not stone_:
        return "", [A(metal_, T("translate(0 -6.5)", band_), 2.6, cut="".join(T(f"translate(0 2) rotate({a})", S("M0 -17.500V-14", 1)) for a in range(-60, 61, 15)))]
    seat = "M-10 -21L-6 -27H6L10 -21L6 -12H-6Z"
    return "", [A(metal_, band_, 2.6, cut=T("translate(0 8.5)", *(T(f"rotate({a})", S("M0 -17.500V-14.5", 0.9)) for a in (-62, -50, 50, 62)))),
                A(metal_, M(P("M4 -8C9 -9 12 -14 11 -20L7 -14Z")), 1.6), A(metal_, T("translate(0 -19.5) scale(1.18) translate(0 19.5)", P(seat)), 1.6),
                A(stone_, P(seat) if stone_ != "pearl" else C(0, -20, 8.5), 3.5 if stone_ != "pearl" else 8, flat=stone_ != "pearl"),
                A(metal_, M(C(8.5, -25, 1.5), C(7, -12.5, 1.5)), 1.2)]


def amulet(stone_, metal_="gold"):
    links = "".join(C(x, y, 1.9, 1.9) for x, y in ((a * 1.0, b) for a, b in
                    [(25, -29), (24.3, -24.5), (22.6, -20.3), (20, -16.5), (16.8, -13.2), (13.2, -10.4), (9.3, -8), (5.2, -6)]))
    return "", [A(metal_, M(links), 1.2), A(metal_, C(0, -5, 3.4), 1.6),
                A(metal_, P("M0 -5L6 0L15 5L13 14L6 23L0 30L-6 23L-13 14L-15 5L-6 0Z"), 2.4, cut=M(S("M10 6L8.5 13L4.5 20", 0.9))),
                A("dark", P("M0 1L9 9L6.5 17L0 25L-6.5 17L-9 9Z"), 1), A(stone_, P("M0 2.500L8 9.500L5.5 16.500L0 23.500L-5.5 16.500L-8 9.500Z"), 3.5, flat=stone_ != "pearl"),
                A(metal_, M(C(13, 5, 1.8)) + C(0, 28, 1.8), 1.2)]


def jewel(color):
    outline = "M-13 -24H13L27 -9L0 28L-27 -9Z"
    return "", [A("gold", P(outline), 1.8), A(color, T("translate(0 -1) scale(0.92)", P(outline)), 6, flat=True),
                A("shine", S("M-24 -9H24M-12 -21L-9 -9L0 24L9 -9L12 -21M-9 -9L0 -21L9 -9", 0.7), 1.5, depth=0.32)]


BLADE_GRIP = [A("leather", R(-2.3, 17, 4.6, 18, 1), 2.2, cut=wraps(17, 35, 2.5)), A("gold", C(0, 37.5, 4.2), 3), A("ruby", C(0, 37.5, 2), 1.4)]
HAFT = [shaft(-38, 41), A("leather", R(-2.5, 16, 5, 19, 1), 2.3, cut=wraps(16, 35, 2.7)), band(14, 3), band(35, 3), A("iron", P("M-2.5 37H2.500L3.2 41L0 44L-3.2 41Z"), 1.6)]

ICON = {
    # Armas
    "sword": (TILT, [A("steel", M(P("M0 -43L3.8 -35L4.3 13H0Z")), 4.3, cut=S("M0 -27V9", 1.1), flat=True), *BLADE_GRIP[:1],
                     A("gold", M(P("M0 12H6C9 12 11 10 14 7L16 10.500C14 16 10 18 5 18H0Z")), 2, cut=M(S("M5 15L12 12.5", 0.8))), A("ruby", C(0, 15, 2.2), 1.5), *BLADE_GRIP[1:]]),
    "greatsword": (TILT, [A("steel", M(P("M0 -44L5 -37L6 -20L7.5 -16L6.5 -11L8 6H0Z")), 7.5, cut=S("M0 -34V2", 1.6) + M(S("M3.5 -8V3", 0.7)), flat=True),
                          A("leather", R(-2.5, 12, 5, 24, 1), 2.3, cut=wraps(12, 36, 2.7)), band(23, 3.1, 2),
                          A("gold", M(P("M0 5H8L18 1L20 6L11 11L9 13H0Z")), 2.2, cut=M(S("M7 9L16 4.5", 0.8))), A("ruby", P("M0 5L3 9L0 13L-3 9Z"), 1.6, flat=True),
                          A("gold", P("M-3.5 35H3.500L5 39L0 44L-5 39Z"), 2.2), A("ruby", C(0, 39, 1.9), 1.4)]),
    "dagger": (TILT, [A("steel", P("M0 -38C5 -30 1 -24 4.5 -16C6 -10 3.5 -4 4 5H-4C-4.5 -4 -1.5 -9 -3 -16C-4.5 -23 -4 -29 0 -38Z"), 4, cut=S("M0.5 -25C-1 -18 2 -12 0 2", 0.9), flat=True),
                      A("darkleather", R(-2.5, 10, 5, 17, 1), 2.4, cut=wraps(10, 27, 2.7)), A("gold", M(P("M0 4H7L12 -1L13.5 3L9 10H0Z")), 2), A("emerald", C(0, 7, 2.3), 1.5),
                      A("gold", P("M-3 26H3L5 31L0 35L-5 31Z"), 2.2)]),
    "claw": ("", [A("steel", P("M-19 6C-23 -9 -19 -21 -9 -29C-11 -17 -9 -7 -7 4Z") + P("M-5 3C-6 -12 -1 -24 8 -31C5 -19 5 -8 7 3Z") + P("M9 4C10 -8 16 -18 25 -23C20 -13 19 -4 20 6Z"), 5, flat=True),
                  A("darkleather", P("M-13 14C-5 10 5 10 13 14L10 27C4 24 -4 24 -10 27Z"), 3, cut=S("M-11 19C-4 15.5 4 15.5 11 19M-10 23C-4 20 4 20 10 23", 0.8)),
                  A("gold", P("M-24 6C-10 -1 10 -1 24 6L21 16C10 9 -10 9 -21 16Z"), 2.6, cut=S("M-20 9C-9 4 9 4 20 9", 0.9)), A("ruby", C(0, 5.5, 2.8), 2), A("ruby", M(C(14, 8, 2)), 1.4)]),
    "axe": (HEAVY, [HAFT[0], A("steel", P("M1 -33C8 -33 13 -37 18 -41C26 -32 26 -18 18 -8C13 -13 8 -16 1 -16Z"), 6, cut=S("M7 -28C11 -28 13 -30 16 -32M7 -21C11 -21 14 -18 16 -16", 0.9), flat=True),
                   A("steel", P("M-1 -31L-13 -25L-1 -19Z"), 4, flat=True), A("gold", R(-3.5, -35, 7, 21, 1.5), 2.2, cut=S("M-3 -30H3M-3 -19H3", 0.8)), A("ruby", C(0, -24.5, 2.2), 1.5), *HAFT[1:]]),
    "greataxe": (HEAVY, [HAFT[0], A("steel", M(P("M1 -33C9 -33 14 -37 19 -42C28 -32 28 -17 19 -7C14 -12 9 -16 1 -16Z")), 6.5, cut=M(S("M8 -29C12 -29 15 -32 17 -34M8 -20C12 -20 15 -17 17 -15", 0.9)), flat=True),
                        A("steel", P("M0 -46L3 -36H-3Z"), 3, flat=True), A("gold", P("M-4 -36H4L5.5 -24.500L4 -13H-4L-5.5 -24.500Z"), 2.4, cut=S("M-3.5 -32H3.500M-3.5 -17H3.5", 0.8)), A("ruby", P("M0 -30L3.2 -24.500L0 -19L-3.2 -24.500Z"), 1.8, flat=True), *HAFT[1:]]),
    "mace": (HEAVY, [HAFT[0], A("steel", M(P("M1 -40L8 -37L13 -28L9 -18L1 -14Z")), 3.5, cut=M(S("M7 -34L9 -28L6.5 -20", 0.9)), flat=True), A("iron", P("M-2.5 -42H2.500L4 -28L2.5 -13H-2.500L-4 -28Z"), 3, flat=True),
                    A("gold", C(0, -42, 3), 2), band(-15, 4.5, 3.5), *HAFT[1:]]),
    "greatmace": (HEAVY, [HAFT[0], A("iron", P("M-16 -40H16L19 -36V-20L16 -16H-16L-19 -20V-36Z"), 3, cut=M(S("M12 -37V-19", 1)), flat=True), A("steel", M(P("M15 -41H20L23 -37V-19L20 -15H15Z")), 2.4, flat=True),
                         A("gold", P("M-5 -42H5V-14H-5Z"), 1.8), A("ruby", P("M0 -35L3.5 -28L0 -21L-3.5 -28Z"), 1.8, flat=True), *HAFT[1:]]),
    "spear": ("translate(-0.5 0.5) rotate(45) scale(0.95)", [shaft(-18, 43, 1.7), A("crimson", P("M-2 -13H2L6 -3L3 -5L2 3L0 -3L-3 2L-3 -5L-6 -3Z"), 1.6), A("steel", M(P("M0 -46L7 -29L4.5 -21L9 -18L3 -15H0Z")), 7, cut=S("M0 -36V-20", 1), flat=True),
                     band(-17, 3, 4), band(8, 2.5), A("leather", R(-2.1, 10, 4.2, 14, 1), 2, cut=wraps(10, 24, 2.3)), band(24, 2.5), A("iron", P("M-2 38H2.200L0 46Z"), 1.6)]),
    "flail": ("", [A("wood", S("M-24 25L-6 5", 4.4), 2.2), A("leather", S("M-23 24L-14 14", 5.2), 2.4, cut="".join(S(f"M{x - 2} {-x - 1}L{x + 3} {-x + 2.5}", 0.8) for x in np.arange(-23, -13, 2.2))),
                   A("iron", "".join(C(x, y, 2.3, 1.8) for x, y in ((-5, 1), (-5, -4), (-3, -9), (1, -12.5), (6, -13)))), A("gold", C(-5, 5, 3), 2),
                   A("steel", "".join(T(f"translate(14 -7) rotate({a})", P("M-3 -10L0 -18L3 -10Z")) for a in range(0, 360, 45)), 2.5, flat=True), A("iron", C(14, -7, 11), 9, cut=S("M4 -4C10 -1 18 -1 24 -4", 1)),
                   A("steel", P("M14 -11L17 -7L14 -3L11 -7Z"), 2.5, flat=True), A("gold", C(-24.5, 25.5, 3.3), 2.2)]),
    "staff": (HEAVY, [shaft(-20, 44, 2.1, "darkwood"), A("darkwood", M(S("M0 -16C10 -20 13 -30 7 -40", 3.4)), 1.8), A("gold", M(S("M8 -38C5 -42 3 -44 1 -45", 2.2)), 1.2), A("sapphire", P("M0 -42L6 -31L0 -19L-6 -31Z"), 5, flat=True),
                     A("gold", M(P("M0 -20L6 -24L4 -15H0Z")), 1.6), band(-14, 3.2, 3), band(4, 2.9), A("leather", R(-2.5, 6, 5, 12, 1), 2.3, cut=wraps(6, 18, 2.7)), band(18, 2.9), A("gold", P("M-2.5 38H2.500L0 46Z"), 1.6)]),
    "quarterstaff": (TILT, [shaft(-42, 42, 2.4), A("leather", R(-2.9, -10, 5.8, 20, 1), 2.6, cut=wraps(-10, 10, 3)), A("iron", R(-3.2, -43, 6.4, 17, 1.5), 3, cut="".join(S(f"M-3 {y}H3", 0.9) for y in (-39, -34, -30))),
                            A("iron", R(-3.2, 26, 6.4, 17, 1.5), 3, cut="".join(S(f"M-3 {y}H3", 0.9) for y in (39, 34, 30))), band(-26, 3.8, 3), band(23, 3.8, 3), band(-12, 3.4), band(10, 3.4)]),
    "wand": (TILT, [A("darkwood", P("M-1.5 -14H1.500L3 30C3 34 -3 34 -3 30Z"), 2.6), A("gold", S("M-2 24C4 21 -4 15 2 12C-3 8 3 4 -1 0C2 -4 -1 -8 1 -12", 1.2), 0.8), A("sapphire", P("M0 -38L5 -28L3 -17H-3L-5 -28Z"), 4, flat=True),
                    A("gold", M(P("M0 -12H3.500C9 -15 10 -22 7 -29C7 -22 5 -19 0 -17Z")), 1.6), A("gold", C(0, 33, 3.2), 2.2), A("sapphire", C(0, 33, 1.5), 1)]),
    "sceptre": (TILT, [A("gold", R(-2.2, -14, 4.4, 48, 1.5), 2.2, cut=wraps(4, 28, 2.4, 3.2)), A("gold", M(P("M1 -16C9 -17 13 -24 11 -34L7 -30L5 -38L0 -34V-16Z")), 2.4, cut=M(S("M8 -28C8 -23 6 -20 3 -19", 0.9))), A("ruby", C(0, -26, 5.5), 3.5, flat=True),
                       A("gold", P("M0 -44L3 -38L0 -33L-3 -38Z"), 2, flat=True), band(-15, 4, 3.5), band(2, 3.2), A("gold", C(0, 36, 4.2), 3), A("ruby", C(0, 36, 2), 1.4)]),
    "bow": ("translate(1 1) rotate(45) scale(0.94)", [A("string", S("M13 -40V40", 0.9), 0.8), A("wood", P("M15 -42C2 -39 -9 -27 -7.5 -9L-6 0L-7.5 9C-9 27 2 39 15 42C8 33 -1 24 -2 9V-9C-1 -24 8 -33 15 -42Z"), 2.8, cut=S("M-5 -12C-5 -24 2 -33 8 -37M-5 12C-5 24 2 33 8 37", 0.8)),
                   A("bronze", P("M15 -43L8 -40L10 -34Z") + P("M15 43L8 40L10 34Z"), 1.6), A("leather", P("M-8.5 -8H-1V8H-8.500Z"), 2.8, cut="".join(S(f"M-8.5 {y + 1}L-1 {y - 1}", 0.8) for y in (-5, -2, 1, 4))), A("gold", R(-9, -11, 9, 3, 1) + R(-9, 8, 9, 3, 1), 1.4)]),
    "crossbow": (TILT, [A("string", S("M-25 -13L0 -3L25 -13", 0.9), 0.8), A("wood", P("M-3 -30H3L4 10L6 34L1 40H-3L-4 10Z"), 3, cut=S("M0 -26V4", 1.4)), A("steel", P("M0 -31C12 -31 22 -25 27 -12L23 -13C18 -21 10 -24 0 -24S-18 -21 -23 -13L-27 -12C-22 -25 -12 -31 0 -31Z"), 2.4),
                        A("steel", S("M0 -34V-4", 1.6) + P("M0 -44L3 -34H-3Z"), 1.6), A("gold", R(-5, -31, 10, 6, 1.5), 1.8), A("gold", R(-4.5, -4, 9, 4, 1.2), 1.6), A("iron", S("M3 12C9 14 9 20 4 21", 1.8), 1), A("bronze", R(-3.5, 32, 9, 4, 1), 1.6)]),
    "talisman": ("", [A("feather", M(P("M12 8C22 12 27 20 26 30C18 27 12 21 9 13Z")), 3, cut=M(S("M12 11C18 16 22 22 25 28", 0.8))), A("bone", M(P("M13 -14C24 -16 28 -23 25 -31C22 -25 17 -23 9 -21Z")), 3.5), A("darkwood", P("M0 -22C14 -22 21 -14 18 0C17 12 8 24 0 28C-8 24 -17 12 -18 0C-21 -14 -14 -22 0 -22Z"), 4, cut=M(S("M4 -16C9 -16 13 -13 14 -9M13 8C11 13 9 17 5 21", 1.2)) + S("M0 -20V-6", 1.2)),
                      A("black", M(P("M3 -4L14 -9C15 -2 10 3 5 2Z")), 1), A("emerald", M(C(9, -3, 2.8)), 2), A("bone", P("M0 -5L3 5L0 8L-3 5Z"), 1.8), A("black", P("M-9 12H9C7 19 -7 19 -9 12Z"), 1), A("bone", "".join(P(f"M{x - 1.9} 11.5H{x + 1.9}L{x} 16.5Z") for x in (-6, -2, 2, 6)), 1), A("gold", C(0, -16, 3.5), 2), A("emerald", C(0, -16, 1.8), 1.2)]),
    "trap": ("", [A("iron", '<path fill-rule="evenodd" d="M0 -14C18 -14 29 -5 29 5S18 24 0 24S-29 15 -29 5S-18 -14 0 -14ZM0 -8C-14 -8 -22 -2 -22 5S-14 18 0 18S22 12 22 5S14 -8 0 -8Z"/>', 2.6),
                  A("steel", "".join(P(f"M{x - 3.5} {y}L{x} {y - 13}L{x + 3.5} {y}Z") for x, y in ((-19, -2), (-10, -7), (0, -9), (10, -7), (19, -2))), 2, flat=True), A("gold", C(0, 5, 9, 5), 2.4, cut=C(0, 5, 5, 2.6)), A("ruby", C(0, 4.5, 2.5, 1.8), 1.2),
                  A("steel", "".join(P(f"M{x - 3.5} {y}L{x} {y - 13}L{x + 3.5} {y}Z") for x, y in ((-24, 13), (-13, 20), (0, 23), (13, 20), (24, 13))), 2, flat=True)]),
    # Mano izquierda
    "shield": ("", [A("gold", P("M0 -29C8 -25 16 -24 23 -25C26 -2 19 18 0 30C-19 18 -26 -2 -23 -25C-16 -24 -8 -25 0 -29Z"), 2.6), A("iron", P("M0 -24.500C7 -21.5 14 -20.5 19 -21C21 -2 15 15 0 25C-15 15 -21 -2 -19 -21C-14 -20.5 -7 -21.5 0 -24.500Z"), 3, cut=M(S("M12 -16C13 -5 10 6 5 13", 0.9))),
                    A("gold", P("M-2 -22H2V-7H16V-3H2V21L0 23L-2 21V-3H-16V-7H-2Z"), 1.4), A("gold", C(0, -5, 7), 3), A("ruby", C(0, -5, 3.6), 2.2)]),
    "tower": ("", [A("iron", P("M-19 -27C-8 -31 8 -31 19 -27V23C8 30 -8 30 -19 23Z"), 3), A("darkwood", P("M-15 -23C-6 -26 6 -26 15 -23V20C6 25 -6 25 -15 20Z"), 2, cut=S("M-7.5 -23V22M7.5 -23V22M0 -24V23", 0.8)), A("iron", R(-19, -15, 38, 5, 1) + R(-19, 9, 38, 5, 1), 1.6),
                   A("steel", P("M0 -14L10 -2L0 12L-10 -2Z"), 5, flat=True), A("gold", M(C(15.5, -12.5, 1.5), C(15.5, 11.5, 1.5), C(7.5, -12.5, 1.5), C(7.5, 11.5, 1.5)), 1), A("gold", C(0, -1.5, 3), 2)]),
    "crest": ("", [A("silver", P("M0 -30L7 -23L20 -26L24 -8L16 10L0 30L-16 10L-24 -8L-20 -26L-7 -23Z"), 2.6), A("cloth", P("M0 -23L7 -18L16 -20L19 -7L12 8L0 23L-12 8L-19 -7L-16 -20L-7 -18Z"), 2.5), A("silver", M(S("M3 -4C8 -8 13 -9 15 -14M3 2C8 2 11 0 14 -4M2 8C5 9 7 8 9 5", 1.8)), 1), A("sapphire", P("M0 -15L6 -3L0 12L-6 -3Z"), 4, flat=True)]),
    "targe": ("", [A("bronze", P("M0 -28C10 -26 18 -26 25 -22C22 -8 23 6 17 18C10 21 5 24 0 29C-5 24 -10 21 -17 18C-23 6 -22 -8 -25 -22C-18 -26 -10 -26 0 -28Z"), 2.6), A("leather", P("M0 -23C8 -21.5 15 -21.5 20 -19C18 -7 18 5 13 14.500C8 17 4 19 0 23C-4 19 -8 17 -13 14.500C-18 5 -18 -7 -20 -19C-15 -21.5 -8 -21.5 0 -23Z"), 3, cut=M(S("M4 -17L14 -14M5 13L10 10M13 -8L12 4", 0.9))),
                   A("bronze", M(P("M2 -5L17 -13L15 -7L3 2Z"), P("M1 2L11 13L5 14L0 6Z")), 1.6), A("steel", C(0, -1, 7), 4), A("emerald", C(0, -1, 3), 2)]),
    "buckler": ("", [A("steel", C(0, 0, 28), 3), A("leather", C(0, 0, 23), 3, cut="".join(T(f"rotate({a})", S("M0 -21V-15", 0.9)) for a in range(0, 360, 30))), A("bronze", C(0, 0, 14.5), 2, cut=C(0, 0, 11.5)), A("steel", C(0, 0, 9), 7), A("bronze", "".join(T(f"rotate({a})", C(0, -25.5, 1.7)) for a in range(0, 360, 45)), 1.2)]),
    "focus": ("", [A("gold", P("M0 31L-6 22L-16 17C-24 6 -21 -10 -12 -20L-9 -11C-15 -4 -14 6 -8 12L0 17L8 12C14 6 15 -4 9 -11L12 -20C21 -10 24 6 16 17L6 22Z"), 2.4, cut=M(S("M14 -10C18 -3 17 6 12 13", 0.9))), A("sapphire", C(0, -1, 12), 9), A("shine", C(-4, -6, 3, 2), 6, depth=0.6), A("glow", SIGILS["spell"].replace("<path", '<path transform="translate(0 -1) scale(0.6)"'), 2, depth=0.7), A("gold", P("M0 -31L4 -20L0 -14L-4 -20Z"), 2, flat=True), A("ruby", C(0, 22, 2.6), 1.6)]),
    "quiver": ("rotate(18)", [A("wood", S("M-7 -8V-23M0 -8V-27M7 -8V-22", 1.4), 0.8), A("crimson", "".join(P(f"M{x} {y}L{x + 3.2} {y + 3}V{y + 10}L{x} {y + 8}L{x - 3.2} {y + 10}V{y + 3}Z") for x, y in ((-7, -27), (0, -31), (7, -26))), 1.4, cut="".join(S(f"M{x} {y + 1}V{y + 8}", 0.6) for x, y in ((-7, -27), (0, -31), (7, -26)))),
                              A("leather", P("M-12 -14H12L9 27C4 31 -4 31 -9 27Z"), 5, cut=S("M-7 -6L-5 22M7 -6L5 22", 0.7)), A("bronze", P("M-13 -15C-5 -12 5 -12 13 -15L12.5 -8C5 -5 -5 -5 -12.5 -8Z"), 1.8), A("bronze", P("M-10.3 14C-4 17 4 17 10.3 14L9.8 20C4 23 -4 23 -9.8 20Z"), 1.6), A("emerald", P("M0 -3L4 4L0 11L-4 4Z"), 2, flat=True)]),
    # Armadura: pesada, de cuero y de tela
    "helmet": ("", [A("iron", P("M-17 8C-21 -14 -12 -27 0 -28C12 -27 21 -14 17 8L14 24L4 29H-4L-14 24Z"), 6), A("steel", P("M-18 -1C-20 -18 -11 -28 0 -29C11 -28 20 -18 18 -1L3 4V14H-3V4Z"), 5, cut=M(S("M7 -24C13 -19 15 -11 14 -3", 0.9))), A("black", M(P("M4 4.500L16 0L15 6L5 9Z")), 0.8),
                    A("black", "".join(R(x, 15, 1.5, 7, 0.7) for x in (-10, -6.5, 5, 8.5)), 0.6), A("gold", P("M-2.5 -31H2.500L3 14L0 18L-3 14Z"), 1.6), A("gold", M(P("M2 1L19 -4L18.5 1L3 6Z")), 1.4), A("gold", M(C(15.5, 8, 1.5), C(13, 21, 1.5)), 1)]),
    "helmet-dex": ("", [A("darkleather", P("M0 -30C14 -28 22 -14 20 4C22 14 24 20 25 27C16 31 8 27 0 30C-8 27 -16 31 -25 27C-24 20 -22 14 -20 4C-22 -14 -14 -28 0 -30Z"), 6, cut=M(S("M15 12C16 18 18 22 20 26M17 -8C18 0 17 6 15 10", 1))), A("black", P("M0 -17C9 -15 12 -5 11 5C10 14 5 19 0 21C-5 19 -10 14 -11 5C-12 -5 -9 -15 0 -17Z"), 2),
                        A("leather", P("M0 3C5 1 9 0 11 1C11 12 6 19 0 22C-6 19 -11 12 -11 1C-9 0 -5 1 0 3Z"), 3, cut=S("M0 4V20", 0.9) + M(S("M4 9L8 7M4 13L7.5 11.5", 0.8))), A("glow", M(P("M3 -2L8.5 -4.500L7.5 -1.500Z")), 2), A("bronze", S("M0 -19C11 -17 14 -6 13 5", 1.8) + S("M0 -19C-11 -17 -14 -6 -13 5", 1.8), 1), A("emerald", P("M0 -25L3 -20L0 -15L-3 -20Z"), 1.6, flat=True)]),
    "helmet-int": ("", [A("silver", P("M-24 10C-10 20 10 20 24 10L25 1C10 10 -10 10 -25 1Z"), 2.4, cut=S("M-22 7C-9 15 9 15 22 7", 0.9)), A("silver", P("M0 -28L5 -12L11 -20L13 -5L22 -12L24 6C10 14 -10 14 -24 6L-22 -12L-13 -5L-11 -20L-5 -12Z"), 2.6, cut=M(S("M9 5L11 -12M18 2L20 -6", 0.9))), A("sapphire", P("M0 -13L5.5 -2L0 9L-5.5 -2Z"), 3.5, flat=True), A("amethyst", M(P("M12 -2L15 3L12 8L9 3Z")), 1.8, flat=True), A("silver", M(C(11, -21, 1.8), C(22.5, -13, 1.8)) + C(0, -28, 2.2), 1.4)]),
    "body": ("", [A("dark", P("M-11 -22H11L16 -8L15 24L9 29H-9L-15 24L-16 -8Z"), 3), A("steel", P("M0 -17L10 -20C15 -16 17 -8 16 1L12 9C5 12 -5 12 -12 9L-16 1C-17 -8 -15 -16 -10 -20Z"), 6, cut=S("M0 -15V10", 1.2) + M(S("M4 3C8 3 11 0 13 -4", 1))),
                  A("steel", P("M-13 9C-5 13 5 13 13 9L14 16C5 20 -5 20 -14 16Z"), 1.8), A("steel", P("M-14 16C-5 20 5 20 14 16L17 26C6 31 -6 31 -17 26Z"), 2),
                  A("steel", M(P("M10 -24C20 -27 29 -20 29 -8L27 2C24 -3 19 -6 14 -7C14 -13 13 -19 10 -24Z")), 4, cut=M(S("M14 -11C20 -11 25 -8 28 -3M14 -17C20 -18 25 -15 28 -11", 1))), A("gold", M(S("M10 -23C14 -17 14.5 -12 14 -7", 1.8)), 1), A("gold", P("M-9 -23C-5 -15 5 -15 9 -23L11 -20C6 -11 -6 -11 -11 -20Z"), 1.4), A("ruby", P("M0 -12L3.5 -7L0 -1L-3.5 -7Z"), 1.8, flat=True), A("gold", P("M-13.5 7.500C-5 11.5 5 11.5 13.5 7.500V10.500C5 14.5 -5 14.5 -13.5 10.500Z"), 1)]),
    "body-dex": ("", [A("green", M(P("M10 -23C20 -23 25 -16 26 -7L25 4L17 2L14 -8Z")), 4), A("leather", P("M-12 -25L-5 -20H5L12 -25C17 -18 17 -10 15 -2L18 26C6 31 -6 31 -18 26L-15 -2C-17 -10 -17 -18 -12 -25Z"), 5, cut=M(S("M9 -18C11 -8 9 2 11 24", 0.9))), A("black", P("M-5 -21H5L1.5 4H-1.500Z"), 1.2), A("string", S("M-4 -15L3 -10M4 -15L-3 -10M-3 -8L2 -3M3 -8L-2 -3", 0.9), 0.6),
                      A("darkleather", M(P("M10 -26C18 -28 27 -22 28 -13C23 -14 18 -14 13 -11Z")), 3, cut=M(S("M14 -16C19 -19 23 -18 26 -16", 0.9))), A("darkleather", S("M-13 -20L14 9", 3), 1.4, cut=S("M-13 -20L14 9", 0.6)), A("darkleather", P("M-16.5 7C-5 11 5 11 16.5 7L17 13C5 17 -5 17 -17 13Z"), 1.8), A("bronze", R(-4, 7.5, 8, 8, 1.5), 1.6, cut=R(-1.7, 9.8, 3.4, 3.4)), A("bronze", M(C(22, -20, 1.5)) + C(3, -3, 1.8), 1)]),
    "body-int": ("", [A("cloth", M(P("M9 -23C19 -22 25 -12 30 10L20 15L12 -3Z")), 4, cut=M(S("M17 -13C20 -5 23 4 25 11", 1.4))), A("cloth", P("M-10 -25L0 -19L10 -25C15 -16 13 -5 12 2L20 29C7 32 -7 32 -20 29L-12 2C-13 -5 -15 -16 -10 -25Z"), 5, cut=M(S("M8 6L13 28M4 8L6 29", 1.5))), A("crimson", P("M-6 -23L0 -14L6 -23L4 4L6 30H-6L-4 4Z"), 2), A("gold", M(S("M8.5 -25C5 -14 4.5 -4 4.5 4L7 30", 1.8)), 1), A("gold", M(S("M20 15L30 10", 2.6)), 1.3), A("gold", P("M-12.5 0C-5 4 5 4 12.5 0V5C5 9 -5 9 -12.5 5Z"), 1.5, cut=S("M-11 3C-5 6 5 6 11 3", 0.7)), A("sapphire", P("M0 -2L4.5 4L0 11L-4.5 4Z"), 2.2, flat=True), A("gold", M(P("M9 -27C14 -26 18 -21 19 -16C14 -18 11 -20 8 -22Z")), 1.6)]),
    "gloves": ("rotate(8)", [A("darkleather", P("M-15 5L-24 -7C-26 -12 -21 -15 -18 -11L-12 -4L-13 -20C-13 -25 -7 -25 -6.5 -20V-23C-6.5 -28 0 -28 0 -23V-21C0 -26 6.5 -26 6.5 -21V-16C7 -20 12.5 -20 12.5 -15L13 5L10 12H-11Z"), 3, cut=S("M-6.5 -20V-6M0 -22V-6M6.5 -19V-6", 1.1)),
                             A("steel", "".join(P(f"M{x} {y}H{x + 5.4}V{y + 6}C{x + 4} {y + 8} {x + 1.4} {y + 8} {x} {y + 6}Z") for x, y in ((-12.6, -20), (-6, -22), (0.6, -20), (7, -15), (-12.6, -11.5), (-6, -13), (0.6, -11.5), (7, -7.5))), 1.6), A("steel", P("M-14 -3C-5 -7 6 -6 14 0L12 11H-12Z"), 3, cut=S("M-10 0C-3 -2.5 4 -2 10 2", 0.9)), A("steel", P("M-22 -11L-17.5 -12L-13 -5L-16 1Z"), 1.6),
                             A("steel", P("M-12 9H12L18 26C8 31 -8 31 -18 26Z"), 3.5, cut=S("M-7 13L-10 27M7 13L10 27M0 13V28", 0.9)), A("gold", P("M-12.5 8H12.500L13.5 12H-13.500Z"), 1.4), A("gold", P("M-17 23C-8 28 8 28 17 23L18.5 27C8 32 -8 32 -18.5 27Z"), 1.4)]),
    "gloves-dex": ("rotate(8)", [A("leather", P("M-14 5L-23 -7C-25 -12 -20 -15 -17 -11L-11 -4L-12.5 -20C-12.5 -25 -6.5 -25 -6.5 -20V-23C-6.5 -28 0 -28 0 -23V-21C0 -26 6.5 -26 6.5 -21V-16C7 -20 12.5 -20 12.5 -15L12 6L15 27C6 31 -6 31 -15 27Z"), 3.5, cut=S("M-6.3 -20V-5M0 -22V-5M6.3 -19V-5M-9 -1C-3 -4 4 -3 9 0", 1.1)), A("black", S("M-12.2 -16H-6.800M-6 -18H-0.500M0.5 -16H6M7 -11H12", 0.8), 0.5, depth=0.5),
                                 A("darkleather", P("M-12.5 8H12L13 14H-13.500Z") + P("M-14 19H13.800L14.8 25H-15Z"), 1.8), A("bronze", R(2, 7, 6, 8, 1.2) + R(2, 18, 6, 8, 1.2), 1.3, cut=R(4, 9.5, 2, 3) + R(4, 20.5, 2, 3)), A("string", S("M-9 2L-4 6M-4 2L-9 6", 0.9), 0.6)]),
    "gloves-int": ("rotate(8)", [A("cloth", P("M-13 5L-23 -8C-25 -13 -20 -16 -17 -12L-10 -5L-12 -21C-12 -26 -6.5 -26 -6 -21V-24C-6 -29 0 -29 0 -24V-22C0 -27 6 -27 6 -22V-17C7 -21 12 -21 12 -16L11 5L10 11H-10Z"), 3.5, cut=S("M-6 -20V-6M0 -22V-6M6 -19V-6", 1.1)), A("cloth", P("M-10 9H10C13 14 17 20 21 25C8 33 -8 33 -21 25C-17 20 -13 14 -10 9Z"), 4, cut=S("M-5 13L-10 28M5 13L10 28M0 13V30", 1.4)), A("silver", P("M-20 23C-8 29.5 8 29.5 20 23L22 26C8 34 -8 34 -22 26Z"), 1.2), A("silver", P("M-11 7H11V11H-11Z"), 1.4), A("silver", S("M0 -1L-6 -7M0 -1L6 -7M0 -1V7", 1), 0.7), A("sapphire", P("M0 -6L4.5 0L0 6L-4.5 0Z"), 2.2, flat=True)]),
    "boots": ("", [A("darkleather", P("M-15 -28H8L6 4C12 8 22 11 26 17C28 21 27 25 26 27H-17Z"), 4), A("steel", P("M-16 -29C-8 -26 2 -26 9 -29L7 1C0 4 -9 4 -14 1Z"), 5, cut=S("M-3 -24V1", 1.1)), A("steel", P("M-14 2C-8 5 2 5 7 2L12 9C6 14 -8 14 -16 10Z"), 2), A("steel", P("M-16 11C-8 15 5 14 12 9L19 13C12 20 -4 22 -17 20Z"), 2), A("steel", P("M18 12C25 15 28 20 27 26H-17V20C-3 22 12 20 18 12Z"), 2.4), A("dark", P("M-18 25H28V29H-18Z"), 1.2), A("gold", P("M-16.5 -30C-8 -27 2 -27 9.5 -30L9 -25C2 -22 -8 -22 -16 -25Z"), 1.4), A("gold", C(-3.5, -8, 3), 1.8)]),
    "boots-dex": ("", [A("leather", P("M-14 -28H8L6 5C12 9 22 11 26 17C28 21 27 25 26 27H-17Z"), 5, cut=S("M7 5C3 10 -4 12 -15 11M12 9C10 15 9 20 10 25", 1)), A("darkleather", P("M-17 -29C-8 -25 2 -25 11 -29L9 -17L4 -20L1 -15L-4 -20L-8 -15L-12 -20L-16 -17Z"), 2), A("darkleather", P("M-15.5 -6H7L6.8 -1H-15.300Z") + P("M-16 6C-6 9 4 8 9 5L13 9C5 14 -7 14 -16.5 12Z"), 1.6), A("bronze", R(-3, -7.5, 6, 8, 1.2) + T("translate(2 10) rotate(-12)", R(-3, -4, 6, 8, 1.2)), 1.3, cut=R(-1, -5.5, 2, 4)), A("dark", P("M-18 25H28V29H-18Z"), 1.2)]),
    "boots-int": ("", [A("cloth", P("M-13 -27H7L5 6C11 10 22 12 29 8C30 17 25 24 20 27H-15Z"), 5, cut=S("M-7 -14C-5 -6 -8 2 -6 8M0 -14C2 -6 -1 2 1 9", 1.3)), A("silver", P("M-16 -29C-8 -25 2 -25 10 -29L8 -19C2 -15 -8 -15 -14 -19Z"), 1.8, cut=S("M-13 -23C-7 -20 1 -20 7 -23", 0.8)), A("silver", S("M6 6C2 12 -6 14 -14 12", 2) + S("M28 9C25 16 20 20 13 22", 1.8), 1), A("sapphire", P("M-3.5 -25L0 -20L-3.5 -14L-7 -20Z"), 2, flat=True), A("darkleather", P("M-16 25H22L20 29H-16Z"), 1.2)]),
    "belt": ("", [A("leather", P("M-31 -9C-14 0 14 0 31 -9V8C14 17 -14 17 -31 8Z"), 3, cut=S("M-30 -5C-14 3.5 14 3.5 30 -5M-30 4.500C-14 13 14 13 30 4.5", 0.8)), A("bronze", M(C(19, 3, 2.3), C(26, 0, 2.3)), 1.4), A("gold", P("M-9 -13H9L13 -9V13L9 17H-9L-13 13V-9Z"), 2.6, cut=P("M-7 -9H7V13H-7Z")), A("dark", P("M-6 -8H6L8 -5V9L6 12H-6L-8 9V-5Z"), 1.4), A("ruby", P("M0 -7L6 2L0 11L-6 2Z"), 3, flat=True), A("gold", M(C(9.5, -9.5, 1.5), C(9.5, 13.5, 1.5)), 1)]),
    "life-flask": flask("ruby"), "mana-flask": flask("sapphire"),
    "charm": ("", [A("darkleather", S("M-8 -30C-6 -22 -3 -20 0 -18C3 -20 6 -22 8 -30", 2), 1), A("gold", '<path fill-rule="evenodd" d="M0 -22A5 5 0 1 0 0.01 -22ZM0 -19.500A2.5 2.5 0 1 1 -0.01 -19.500Z"/>', 1.2), A("gold", P("M0 -14L15 -5L19 9L10 21L0 29L-10 21L-19 9L-15 -5Z"), 2.6, cut=M(S("M12 -3L15.5 8L8 18.5", 0.9))), A("emerald", P("M0 -8L9.5 -1L11.5 9L6 17L0 22L-6 17L-11.5 9L-9.5 -1Z"), 4, flat=True), A("gold", M(C(15, -5, 1.7), C(18.5, 9, 1.7)), 1.1)]),
    "orb": ("", [A("gold", C(0, 0, 25), 22, cut=S("M-24 -5C-10 3 10 3 24 -5M-23 9C-10 16 10 16 23 9", 1.6)), A("bronze", S("M0 -25C-13 -12 -13 12 0 25M0 -25C13 -12 13 12 0 25", 2.6), 1.4), A("gold", C(0, 0, 9.5), 2.4), A("ruby", C(0, 0, 6), 3.5, flat=True)]),
    # Secciones de la ventana
    "character": ("", [A("crimson", P("M0 6C15 6 24 14 26 30H-26C-24 14 -15 6 0 6Z"), 5, cut=M(S("M12 13C15 18 16 24 16 29", 1.3)))]),
    "inspect": ("", [A("wood", S("M11 11L25 25", 7), 3.4, cut=S("M16 21L21 16M20 25L25 20", 1)), A("gold", C(-6, -6, 22), 3), A("sapphire", C(-6, -6, 17), 8), A("shine", S("M-17 -9C-16 -14 -13 -17 -8 -18", 2.4), 4, depth=0.6), A("gold", S("M9 9L13 13", 7, "butt"), 2)]),
    "tome": ("", [A("paper", P("M-20 -22H24V27H-20Z"), 2, cut="".join(S(f"M-20 {y}H24", 0.4) for y in (21, 23, 25)) + S("M20 -22V27M22 -22V27", 0.4)), A("leather", P("M-24 -29H18C20 -29 21 -28 21 -26V20C21 22 20 23 18 23H-24Z"), 2.6, cut=S("M-15 -28V22", 1.4)), A("gold", P("M21 -29V-18L10 -29Z") + P("M21 23V12L10 23Z"), 1.4), A("gold", P("M2 -17L13 -3L2 11L-9 -3Z"), 2.2), A("ruby", P("M2 -10L7.5 -3L2 4L-3.5 -3Z"), 2.4, flat=True), A("gold", R(-25, -22, 9, 4, 1) + R(-25, 11, 9, 4, 1), 1.3)]),
    "keys": ("", [A("gold", R(-31, -19, 62, 38, 5), 2.2), A("dark", R(-28, -16, 56, 32, 3), 1.6), A("silver", "".join(R(x, -12, 10, 10, 2) for x in (-24, -11.5, 1, 13.5)) + R(-24, 2, 8, 10, 2) + R(-13, 2, 25, 10, 2) + R(15, 2, 9, 10, 2), 2.2)]),
    "cog": ("", [A("gold", "".join(T(f"rotate({a})", P("M-5.5 -18L-4 -30H4L5.5 -18Z")) for a in range(0, 360, 45)) + C(0, 0, 21), 2.8, cut=C(0, 0, 15.5)), A("bronze", C(0, 0, 13), 2.4), A("black", C(0, 0, 7), 1.5)]),
    "tree": ("", [A("gold", S("M0 25V-22M0 12L-18 -5V-22M0 8L18 -7V-22", 2.6), 1.3), A("gold", C(0, 24, 7) + M(C(18, -6, 7.5), C(18, -23, 5)) + C(0, -20, 8.5), 1.8), A("sapphire", C(0, 24, 4.8), 3, flat=True), A("ruby", C(-18, -6, 5.2), 3.2, flat=True), A("emerald", C(18, -6, 5.2), 3.2, flat=True), A("topaz", C(0, -20, 6), 3.6, flat=True), A("clear", M(C(18, -23, 3)), 2, flat=True)]),
}
ICON["character"] = ("", [*ICON["character"][1], *(Part(p.material, T("translate(0 -8) scale(0.74)", p.shape), p.bevel * 0.74, p.cut and T("translate(0 -8) scale(0.74)", p.cut)) for p in ICON["helmet"][1])])
for word, stone_ in {"str": "ruby", "dex": "emerald", "int": "sapphire", "any": "clear"}.items():
    ICON[f"gem-{word}"], ICON[f"support-{word}"] = gem(stone_), support(stone_)
    for mark in SIGILS:
        ICON[f"gem-{word}-{mark}"], ICON[f"support-{word}-{mark}"] = gem(stone_, mark), support(stone_, mark)
ICON |= {"ring": ring(), "ring-iron": ring(None, "iron"), "amulet": amulet("ruby"), "jewel": jewel("emerald")}
for color in ("ruby", "emerald", "sapphire", "diamond"):
    ICON[f"jewel-{color}"] = jewel(color)
for color in ("ruby", "emerald", "sapphire", "topaz", "amethyst", "diamond", "pearl", "onyx", "lapis"):
    ICON[f"ring-{color}"] = ring(color, "silver" if color in ("sapphire", "diamond", "onyx") else "gold")
for color in ("ruby", "sapphire", "jade", "amber", "pearl", "onyx", "lapis", "topaz", "diamond"):
    ICON[f"amulet-{color}"] = amulet(color, "silver" if color in ("sapphire", "diamond", "onyx", "pearl") else "gold")
for color in ("ruby", "sapphire", "topaz", "amethyst", "diamond", "onyx"):
    ICON[f"charm-{color}"] = ICON["charm"][0], [Part(color if p.material == "emerald" else p.material, p.shape, p.bevel, p.cut, p.rise, p.depth, p.flat) for p in ICON["charm"][1]]


def build(name):
    draw(name, *ICON[name]).save(ICONS / f"pc-{name}.png", optimize=True)


if __name__ == "__main__":
    ICONS.mkdir(exist_ok=True)
    with ProcessPoolExecutor() as pool:
        list(pool.map(build, sys.argv[1:] or ICON))
