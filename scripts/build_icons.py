"""Dibuja los iconos propios de la app con aspecto pintado y gastado. Son originales: ninguno sale del juego. No forma parte de la app.

Uso: python3 -I scripts/build_icons.py [nombre…]   (necesita numpy, Pillow, rsvg-convert y magick, solo para esto)
Genera assets/icons/*.png. Con nombres, solo esos dibujos, en todos sus acabados.

Cada icono es una lista de piezas, de atrás adelante. De la silueta de cada una, algo deformada para que no parezca trazada con regla, se calcula
el relieve por la distancia al borde, y con él la luz, el desgaste, la suciedad y los arañazos de su material. Al final, un filtro lo reduce a pinceladas.
Los acabados cambian los materiales: gastado, normal, noble, con runas y único. src/pathcompanion/art.py elige el dibujo y el acabado de cada objeto.
"""
import io
import subprocess
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ICONS = Path(__file__).resolve().parents[1] / "assets/icons"
UNIT = 6  # píxeles por unidad al dibujar; el lienzo mide 64 unidades
SIZE = 64 * UNIT
OUTPUT, SMALL, COLORS = 128, 96, 96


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
    rough: float
    shine: float
    rust: float  # cuánto cubre el óxido o la pátina
    stain: tuple = (92, 50, 26)


METALS = {
    "steel": Metal((150, 154, 156), 0.8, 0.75, 0.22), "iron": Metal((92, 92, 94), 1.2, 0.42, 0.34), "dark": Metal((52, 50, 52), 1.3, 0.35, 0.2),
    "gold": Metal((186, 134, 58), 0.8, 0.75, 0.3, (62, 44, 22)), "bronze": Metal((134, 90, 50), 1.1, 0.5, 0.36, (48, 66, 52)), "silver": Metal((168, 168, 168), 0.7, 0.85, 0.25, (52, 50, 52)),
    "rusted": Metal((116, 104, 94), 1.6, 0.35, 0.72, (112, 56, 26)), "tarnished": Metal((116, 86, 48), 1.4, 0.35, 0.55, (50, 44, 30)),
    "blacksteel": Metal((84, 88, 98), 0.7, 0.95, 0.12, (40, 34, 38)), "verisium": Metal((104, 128, 136), 0.8, 0.85, 0.2, (34, 58, 66)),
    "relic": Metal((136, 116, 100), 0.8, 0.85, 0.3, (84, 34, 22)),
}
CLOTHS = {
    "wood": (112, 74, 44), "darkwood": (70, 48, 34), "leather": (104, 66, 42), "darkleather": (62, 43, 33), "blackleather": (46, 38, 36), "bloodleather": (92, 38, 28),
    "cloth": (74, 68, 98), "crimson": (112, 32, 28), "green": (62, 72, 46), "rag": (112, 98, 78), "midnight": (44, 46, 66), "bone": (186, 170, 136), "oldbone": (134, 108, 76), "blackbone": (98, 92, 92), "gildedbone": (196, 146, 78),
    "paper": (192, 174, 138), "string": (178, 164, 136), "black": (14, 12, 11), "feather": (96, 100, 76), "fur": (104, 84, 64), "greyfur": (92, 90, 88), "rock": (112, 108, 100), "skin": (150, 110, 84),
}
STONES = {
    "ruby": (190, 26, 24), "emerald": (36, 142, 56), "sapphire": (34, 88, 196), "topaz": (212, 146, 26), "amethyst": (124, 52, 178), "diamond": (170, 184, 198),
    "jade": (54, 132, 98), "amber": (194, 92, 20), "pearl": (200, 188, 176), "lapis": (28, 52, 142), "onyx": (52, 44, 70), "clear": (138, 122, 158),
}
# Acabado: qué material sustituye a cada uno.
FINISHES = {
    "": {},
    "worn": {"bone": "oldbone", "steel": "rusted", "iron": "rusted", "gold": "tarnished", "silver": "tarnished", "leather": "leather", "cloth": "rag", "crimson": "rag", "ruby": "onyx", "sapphire": "onyx", "emerald": "onyx", "amethyst": "onyx"},
    "fine": {"bone": "blackbone", "steel": "blacksteel", "bronze": "gold", "leather": "blackleather", "darkleather": "blackleather", "cloth": "midnight", "wood": "darkwood", "green": "blackleather", "fur": "greyfur"},
    "rune": {"steel": "verisium", "iron": "verisium", "gold": "silver", "bronze": "silver", "ruby": "sapphire", "emerald": "sapphire", "amethyst": "sapphire", "leather": "darkleather", "cloth": "midnight"},
    "unique": {"bone": "gildedbone", "steel": "relic", "iron": "relic", "bronze": "gold", "silver": "gold", "leather": "bloodleather", "cloth": "crimson", "crimson": "midnight", "green": "bloodleather", "sapphire": "amber", "wood": "darkwood"},
}


# Cálculo

class Painter:
    """El lienzo de un icono: dónde caen las formas y el azar que las estropea."""

    def __init__(self, name, view):
        self.view, self.shapes, self.fields = view, {}, {}
        self.rng = np.random.default_rng(zlib.crc32(name.encode()))  # el mismo en todos los acabados
        drift = [(self.noise(2.0) * 0.55 + self.noise(1.1) * 0.22) * UNIT for _ in range(2)]
        y, x = np.mgrid[0:SIZE, 0:SIZE].astype(float)
        self.x, self.y = np.clip(x + drift[0], 0, SIZE - 1.001), np.clip(y + drift[1], 0, SIZE - 1.001)
        self.turn = np.pi / 4 if "rotate(45" in view else np.pi / 2

    def raster(self, shapes, bent=True):
        key = shapes, bent
        if key not in self.shapes:
            self.shapes[key] = self._raster(shapes, bent)
        return self.shapes[key]

    def _raster(self, shapes, bent):
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="-32 -32 64 64"><g fill="#fff" transform="{self.view}">{shapes}</g></svg>'
        png = subprocess.run(["rsvg-convert"], input=svg.encode(), capture_output=True, check=True).stdout
        flat = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"), float)[..., 3] / 255
        if not bent:
            return flat
        x, y = self.x.astype(int), self.y.astype(int)
        fx, fy = self.x - x, self.y - y
        return (flat[y, x] * (1 - fx) + flat[y, x + 1] * fx) * (1 - fy) + (flat[y + 1, x] * (1 - fx) + flat[y + 1, x + 1] * fx) * fy

    def noise(self, power, stretch=1.0, turn=0.0):
        """Ruido entre -1 y 1. Encaja consigo mismo: basta desplazar uno ya hecho para tener otro."""
        fields = self.fields.setdefault((power, stretch, turn), [])
        if len(fields) >= 2:
            return np.roll(fields[int(self.rng.integers(2))], tuple(self.rng.integers(0, SIZE, 2)), (0, 1))
        fy, fx = np.meshgrid(np.fft.fftfreq(SIZE), np.fft.fftfreq(SIZE), indexing="ij")
        along, across = fx * np.cos(turn) + fy * np.sin(turn), fy * np.cos(turn) - fx * np.sin(turn)
        radius = np.hypot(along * stretch, across)
        radius[0, 0] = 1
        spectrum = np.fft.fft2(self.rng.standard_normal((SIZE, SIZE))) / np.maximum(radius, 0.006) ** power
        spectrum[0, 0] = 0
        field = np.real(np.fft.ifft2(spectrum))
        fields.append(np.clip(field / (2.2 * field.std()), -1, 1))
        return fields[-1]

    def scratches(self, count):
        """Arañazos finos en todas direcciones, más a lo largo de la pieza."""
        image = Image.new("L", (SIZE, SIZE))
        pen = ImageDraw.Draw(image)
        for _ in range(count):
            x, y = self.rng.uniform(0, SIZE, 2)
            angle = -self.turn + self.rng.normal(0, 0.7) if self.rng.random() < 0.7 else self.rng.uniform(0, np.pi)
            length = self.rng.uniform(10, 60)
            bend = self.rng.normal(0, 0.2)
            points = [(x + np.cos(angle + bend * t) * length * t, y + np.sin(angle + bend * t) * length * t) for t in (0, 0.5, 1)]
            pen.line(points, fill=int(self.rng.uniform(90, 255)), width=int(self.rng.integers(1, 3)))
        return np.asarray(image, float) / 255


def blur(field, units):
    """Desenfoque gaussiano, con el borde del lienzo a cero."""
    radius = max(1, int(units * UNIT * 3))
    kernel = np.exp(-0.5 * (np.arange(-radius, radius + 1) / (units * UNIT)) ** 2)
    kernel /= kernel.sum()
    size = 2 ** int(np.ceil(np.log2(SIZE + 2 * radius)))
    line = np.fft.rfft(kernel, size)
    for axis in (0, 1):
        field = np.fft.irfft(np.fft.rfft(field, size, axis) * line.reshape((-1, 1) if axis == 0 else (1, -1)), size, axis)
        field = np.take(field, range(radius, radius + SIZE), axis)
    return field


def shifted(field, step, axis):
    moved = np.roll(field, step, axis)
    edge = slice(None, step) if step > 0 else slice(step, None)
    moved[(edge, slice(None)) if axis == 0 else (slice(None), edge)] = 0
    return moved


def distance(mask, limit):
    """Distancia al borde en unidades, hasta «limit»."""
    inside, reach = mask > 0.5, int(limit * UNIT) + 2
    across = np.where(inside, float(reach), 0.0)
    for step in range(1, reach):
        for side in (step, -step):
            across = np.where(inside & ~shifted(inside, side, 1), np.minimum(across, step), across)
    best = across ** 2
    for step in range(1, reach):
        for side in (step, -step):
            best = np.minimum(best, shifted(across, side, 0) ** 2 + step ** 2)
    return np.sqrt(best) / UNIT


LIGHT = np.array((-0.52, -0.66, 0.54))
LIGHT /= np.linalg.norm(LIGHT)
HALF = LIGHT + np.array((0, 0, 1))
HALF /= np.linalg.norm(HALF)


def normals(height, strength):
    dy, dx = np.gradient(height * UNIT)
    field = np.stack((-dx * strength, -dy * strength, np.ones_like(dx)), -1)
    return field / np.linalg.norm(field, axis=-1, keepdims=True)


def ramp(field, low, high):
    t = np.clip((field - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def mix(a, b, amount):
    return a * (1 - amount[..., None]) + b * amount[..., None]


def relief(paint, part, mask):
    key = part.shape, part.bevel, part.cut, part.rise, part.depth, part.flat
    if key not in paint.shapes:
        paint.shapes[key] = _relief(paint, part, mask)
    return paint.shapes[key]


def _relief(paint, part, mask):
    t = np.clip(distance(mask, part.bevel) / part.bevel, 0, 1)
    height = blur(t * part.bevel if part.flat else np.sqrt(1 - (1 - t) ** 2) * part.bevel, 0.14 if part.flat else 0.28)
    if part.rise:
        height += np.sqrt(1 - (1 - np.clip(distance(paint.raster(part.rise), 0.9) / 0.9, 0, 1)) ** 2) * 0.9
    if part.cut:
        height -= blur(paint.raster(part.cut), 0.32) * (0.75 + 0.45 * paint.noise(1.2))  # surcos de hondura desigual
    return height * part.depth


def metal(paint, part, material, height):
    kind = METALS[material]
    blotches, pits, dents = paint.noise(1.3), paint.noise(0.35), paint.noise(1.7)
    grain = paint.noise(0.8, 0.12, paint.turn)
    scratches = paint.scratches(70)
    n = normals(height + kind.rough * (0.085 * blotches + 0.028 * pits + 0.16 * dents) - 0.10 * scratches, 1.15)
    up = -(n[..., 0] * 0.62 + n[..., 1] * 0.78) * n[..., 2] * 2  # lo que refleja: claro arriba a la izquierda, oscuro en el horizonte
    sky = np.clip(up * 1.05 + 0.32, 0, 1) ** 1.5
    diffuse, shine = np.clip(n @ LIGHT, 0, 1), np.clip(n @ HALF, 0, 1) ** 22
    tone = (0.10 + 0.55 * diffuse + 0.62 * sky * (0.4 + 0.6 * kind.shine)) * (1 + 0.20 * blotches + 0.13 * grain + 0.10 * pits)
    color = np.array(kind.color, float)
    result = color[None, None] * tone[..., None] + (shine * 105 * kind.shine)[..., None] * (0.5 + 0.5 * color / color.max())
    hollow = np.clip(blur(height, 0.8) - height, 0, 1)
    rust = ramp(0.55 * paint.noise(1.2) + 0.25 * pits + 1.1 * hollow + kind.rust - 0.5, -0.1, 0.45) * min(1, 0.35 + kind.rust)
    stain = np.array(kind.stain, float)[None, None] * ((0.35 + 1.0 * diffuse) * (1 + 0.45 * paint.noise(0.6)))[..., None]
    result = mix(result, stain, rust * 0.9)
    worn = np.clip(height - blur(height, 0.8), 0, 1) * ramp(blotches + 0.5 * pits, -0.5, 0.7)  # cantos pelados
    result += (worn * 80 + scratches * diffuse * 34)[..., None] * (0.5 + 0.5 * color / color.max())
    return 172 * np.tanh(np.maximum(result, 0) / 172)  # sin blancos quemados


def cloth(paint, part, material, height):
    color = np.array(CLOTHS[material], float)
    blotches, fine = paint.noise(1.4), paint.noise(0.4)
    gloss, power = 0.0, 8
    if "wood" in material:
        grain = paint.noise(1.1, 0.05, paint.turn)
        texture, bumps, gloss = 0.42 * grain + 0.16 * blotches, 0.16 * grain - 0.22 * ramp(np.abs(paint.noise(1.3, 0.07, paint.turn)), 0.10, 0.0), 0.4
    elif "leather" in material or material == "skin":
        cracks = ramp(np.abs(paint.noise(1.0)), 0.13, 0.0)
        texture, bumps, gloss = 0.34 * blotches + 0.16 * fine - 0.28 * cracks, 0.10 * blotches - 0.13 * cracks + 0.03 * fine, 0.6
    elif "fur" in material or material == "feather":
        hair = paint.noise(0.7, 0.10, np.pi / 2 + 0.25)
        texture, bumps = 0.55 * hair + 0.22 * blotches, 0.26 * hair
    elif material in ("bone", "rock"):
        cracks = ramp(np.abs(paint.noise(1.2)), 0.07, 0.0)
        texture, bumps, gloss = 0.26 * blotches + 0.14 * fine - 0.35 * cracks, 0.14 * blotches - 0.12 * cracks + 0.05 * fine, 0.35
    else:
        y, x = np.mgrid[0:SIZE, 0:SIZE]
        weave = np.sin(x * 1.45 + 2 * blotches) * np.sin(y * 1.45)
        texture, bumps = 0.30 * blotches + 0.13 * fine + 0.10 * weave, 0.55 * paint.noise(2.1) + 0.04 * weave
    n = normals(height + bumps, 1.0)
    diffuse, shine = np.clip(n @ LIGHT, 0, 1), np.clip(n @ HALF, 0, 1) ** power
    result = color[None, None] * ((0.15 + 1.08 * diffuse) * (1 + texture))[..., None] + (shine * gloss * 42)[..., None] * np.array((1.0, 0.88, 0.72))
    worn = np.clip(height - blur(height, 0.8), 0, 1) * ramp(blotches + 0.6 * fine, -0.4, 0.8)
    return result + (worn * 60)[..., None] * (0.35 + 0.65 * color / max(color.max(), 60))


def stone(paint, material, mask, height):
    """Piedra tallada: la luz entra por arriba y sale por el lado contrario. Turbia por dentro y con los cantos mellados."""
    color = np.array(STONES[material], float)
    murk = paint.noise(1.3)
    n = normals(height + 0.05 * murk + 0.02 * paint.noise(0.4), 1.0)
    ys, xs = np.nonzero(mask > 0.5)
    y, x = np.mgrid[0:SIZE, 0:SIZE]
    reach = max(np.ptp(xs), np.ptp(ys), 1) / 2
    dx, dy = (x - xs.mean()) / reach, (y - ys.mean()) / reach
    table = np.clip(1 - np.clip(1 - n[..., 2], 0, 1) * 9, 0, 1)
    inner = np.sign(np.sin(np.arctan2(dy, dx) * 5 + 0.7 + murk)) * np.sign(np.sin(np.hypot(dx, dy) * 7 + 0.4 + murk))
    through = np.clip(0.36 + 0.55 * (dx * 0.62 + dy * 0.78) + 0.20 * murk, 0, 1.2)
    diffuse, shine = np.clip(n @ LIGHT, 0, 1), np.clip(n @ HALF, 0, 1) ** 40
    tone = 0.12 + 0.60 * through + 1.1 * np.clip(diffuse - 0.55, 0, 1) * (1 - table) + table * 0.055 * inner
    if material == "pearl":
        tone, table = 0.18 + 0.8 * diffuse + 0.08 * murk, table * 0
    glow = np.clip(through - 0.55, 0, 1)
    gleam = table * ramp(1 - np.abs((dx + dy) * 1.2 + 0.6 + 0.2 * murk) * 3, 0, 1) * 0.35
    chips = paint.scratches(18)
    return color[None, None] * tone[..., None] + glow[..., None] * (0.5 * color + 34) + (shine * (1 - table) * 0.7 + gleam + 0.12 * chips)[..., None] * np.array((170, 166, 160))


def strokes(pixels, radius):
    """Filtro de Kuwahara: cada punto toma el color del cuadrante más liso de su alrededor, y quedan manchas como pinceladas."""
    def box(field, dy, dx):
        total = np.cumsum(np.cumsum(np.pad(field, ((1 + 2 * radius, 2 * radius), (1 + 2 * radius, 2 * radius)), "edge"), 0), 1)
        y0, x0 = np.mgrid[0:SIZE, 0:SIZE]
        y0, x0 = y0 + 2 * radius + dy, x0 + 2 * radius + dx
        side = radius + 1
        return (total[y0 + side, x0 + side] - total[y0, x0 + side] - total[y0 + side, x0] + total[y0, x0]) / side ** 2

    light = pixels.mean(-1)
    best, result = None, np.zeros_like(pixels)
    for dy in (-radius, 0):
        for dx in (-radius, 0):
            spread = box(light ** 2, dy, dx) - box(light, dy, dx) ** 2
            color = np.stack([box(pixels[..., c], dy, dx) for c in range(3)], -1)
            chosen = np.ones_like(spread, bool) if best is None else spread < best
            result[chosen] = color[chosen]
            best = spread if best is None else np.minimum(best, spread)
    return result


GLYPHS = ("M0 -5V5M0 -5L3 -2M0 -1L3 2", "M-2 5V-5L2 0L-2 1", "M-2 -5V5M2 -5V5M-2 -1L2 1", "M0 5V-5M-3 -2L0 -5L3 -2", "M-2 -5L2 -1L-2 2L2 5", "M0 -5L3 0L0 5L-3 0Z")


def runes(paint, canvas, alpha):
    """Graba hasta cinco runas encendidas donde hay sitio, empezando por lo más ancho."""
    room = distance(alpha, 9)
    room *= 1 - 0.25 * np.linspace(0, 1, SIZE)[:, None]
    y, x = np.mgrid[0:SIZE, 0:SIZE]
    drawn = []
    for number in range(5):
        row, column = np.unravel_index(np.argmax(room), room.shape)
        size = min(room[row, column], 6.5)
        if size < 1.5:
            break
        drawn.append(T(f"translate({column / UNIT - 32:.2f} {row / UNIT - 32:.2f}) scale({size * 0.13:.3f})", S(GLYPHS[(number + int(paint.rng.integers(6))) % 6], 1.15)))
        room = np.where(np.hypot(x - column, y - row) < (size * 1.1 + 4) * UNIT, 0, room)
    view, paint.view = paint.view, ""
    marks = paint.raster("".join(drawn), bent=False)
    paint.view = view
    halo = blur(marks, 0.9)
    canvas = canvas * (1 - 0.7 * np.clip(blur(marks, 0.3) * 1.5, 0, 1))[..., None]
    return canvas + ((marks * (0.62 + 0.3 * paint.noise(1.0)))[..., None] * np.array((104, 196, 206)) + (halo * 0.62)[..., None] * np.array((36, 130, 160))) * alpha[..., None]


def inlay(paint, color, height):
    """Filigrana dorada: las curvas de nivel de un ruido, como un damasquinado."""
    field = paint.noise(2.0) * 9
    line = ramp(np.abs(np.sin(field)), 0.42, 0.12) * ramp(paint.noise(1.4), -0.4, 0.1)
    diffuse = np.clip(normals(height, 1.0) @ LIGHT, 0, 1)
    return mix(color, np.array((206, 142, 58))[None, None] * (0.3 + 0.9 * diffuse)[..., None], line * 0.8)


def draw(name, paint, parts, finish=""):
    canvas, alpha = np.zeros((SIZE, SIZE, 3)), np.zeros((SIZE, SIZE))
    for part in parts:
        material = FINISHES[finish].get(part.material, part.material)
        if material in ("shine", "ink", "glow"):  # pintura: brillo, sombra o luz de color
            amount = blur(paint.raster(part.shape), 0.1 * part.bevel) * part.depth * alpha
            if material == "glow":
                canvas = mix(canvas, np.array((224, 200, 156))[None, None] * (0.82 + 0.25 * paint.noise(0.8))[..., None], np.clip(amount * 0.85, 0, 1))
            else:
                canvas = mix(canvas, np.full(3, 170.0 if material == "shine" else 6.0)[None, None], np.clip(amount * (0.5 if material == "shine" else 1), 0, 1))
            continue
        mask = paint.raster(part.shape)
        height = relief(paint, part, mask)
        if material in METALS:
            color = metal(paint, part, material, height)
        elif material in CLOTHS:
            color = cloth(paint, part, material, height)
        else:
            color = stone(paint, material, mask, height)
        if finish == "unique" and part.bevel >= 2 and material in ("relic", "bloodleather", "crimson", "midnight", "darkwood"):
            color = inlay(paint, color, height)
        hollow = np.clip(blur(height, 0.8) - height, 0, 1) * (mask > 0.5)  # la mugre se queda en los huecos
        color = np.clip(color, 0, 255) * np.clip(1 - 1.9 * hollow, 0.12, 1)[..., None]
        edge = np.clip(distance(mask, 0.8) / 0.8, 0, 1)
        color *= (0.22 + 0.78 * edge)[..., None]
        shadow = np.roll(blur(mask, 1.2), (int(1.3 * UNIT), int(0.9 * UNIT)), (0, 1))  # sombra sobre lo que hay detrás
        canvas *= (1 - 0.82 * np.clip(shadow, 0, 1))[..., None]
        canvas = mix(canvas, color, mask)
        alpha = np.maximum(alpha, mask)
    body = normals(blur(alpha, 3.2) * 13 + blur(alpha, 1.2) * 2, 1.0) @ LIGHT  # volumen del conjunto, no solo de cada pieza
    canvas *= (0.50 + 0.86 * np.clip(body, 0, 1))[..., None]
    if finish == "rune":
        canvas = runes(paint, canvas, alpha)
    y, x = np.mgrid[0:SIZE, 0:SIZE] / SIZE
    canvas = np.clip(canvas * (1.28 - 0.62 * (0.45 * x + 0.55 * y))[..., None], 0, 255)  # un solo foco, arriba a la izquierda
    canvas = 0.3 * canvas + 0.7 * strokes(canvas, 2)
    grey = canvas.mean(-1, keepdims=True)
    canvas = (grey + (canvas - grey) * 0.88) * np.array((1.05, 0.99, 0.90))  # tono cálido y apagado, como las texturas de la app
    canvas *= (1 + 0.09 * paint.noise(0.3) + 0.10 * paint.noise(1.0))[..., None]
    canvas = 255 * np.clip(canvas / 255, 0, 1) ** 1.02
    ring = np.clip(blur(alpha, 0.7) * 1.5, 0, 1) * 0.7  # sombra suave alrededor en vez de un contorno trazado
    total = np.maximum(alpha, ring)
    pixels = np.dstack((canvas * alpha[..., None] / np.maximum(total, 1e-6)[..., None], total * 255))
    size = SMALL if name.startswith(("gem", "support")) else OUTPUT
    # Reducir con el color multiplicado por la opacidad evita bordes sucios.
    return Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8), "RGBA").convert("RGBa").resize((size, size), Image.LANCZOS).convert("RGBA")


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


def mail(top, bottom, half):
    """Anillas de una cota de malla."""
    rows = np.arange(top, bottom, 2.3)
    return "".join(S("".join(f"M{x:.1f} {y:.1f}a1.2 1.3 0 0 0 2.4 0" for x in np.arange(-half + (i % 2) * 1.2, half, 2.4)), 0.55) for i, y in enumerate(rows))


def fringe(top, bottom, half, teeth, seed=3):
    """Tira de piel con el borde de abajo a mechones."""
    rng = np.random.default_rng(seed)
    xs = np.linspace(half, -half, teeth * 2 + 1)
    return P(f"M{-half} {top}H{half}" + "".join(f"L{x:.1f} {bottom - (rng.uniform(3, 7) if i % 2 == 0 else rng.uniform(-1.5, 1.5)):.1f}" for i, x in enumerate(xs)) + "Z")


def curved(blade, cut):
    """Espada de un filo, con guarda en ese."""
    return "translate(1 3) rotate(45) scale(0.94)", [A("steel", P(blade), 4.2, cut=S(cut, 0.9), flat=True), A("darkleather", R(-2.3, 17, 4.6, 17, 1), 2.2, cut=wraps(17, 34, 2.5)),
                  A("bronze", P("M-9 15C-10 11 -6 12 -3 13H5C10 13 11 18 8 21C8 18 6 17 4 17.5H-4C-7 18 -9 17 -9 15Z"), 1.8), A("bronze", P("M-3.5 33C0 31 5 33 5 37C4 41 -2 41 -4 37Z"), 2.4)]


def pole(material="wood"):
    return [shaft(-34, 43, 1.8, material), A("leather", R(-2.3, 8, 4.6, 13, 1), 2.1, cut=wraps(8, 21, 2.5)), band(6, 2.8), band(21, 2.8), A("iron", P("M-2.2 38H2.2L0 45Z"), 1.6)]


HEAD = "M0 -28C13 -28 20 -17 18 -2C18 12 9 22 0 28C-9 22 -18 12 -18 -2C-20 -17 -13 -28 0 -28Z"
FAMILY = {
    # Cascos
    "helmet-crown": ("", [A("iron", P("M-17 8C-18 -12 -10 -20 0 -20C10 -20 18 -12 17 8Z"), 7), A("gold", P("M-20 4L-24 -20L-13 -9L-8 -27L0 -11L8 -27L13 -9L24 -20L20 4C8 9 -8 9 -20 4Z"), 2.4, cut=M(S("M8 -20L9 -4M18 -12L16 -2", 0.9))), A("iron", M(P("M18 5L16 22L8 29L5 13L9 7Z")), 3, cut=M(S("M14 9L12 23", 0.8))),
                          A("iron", P("M-2.5 2H2.5L2 18L0 21L-2 18Z"), 2), A("gold", P("M-21 -1C-8 5 8 5 21 -1L20 6C8 11 -8 11 -20 6Z"), 1.8), A("ruby", P("M0 -1L4 5L0 11L-4 5Z"), 2, flat=True), A("ruby", M(C(11, 4.5, 2)), 1.4)]),
    "helmet-horned": ("", [A("bone", M(P("M13 -8C22 -7 26 -15 25 -30C32 -18 31 1 14 4Z")), 4, cut=M(S("M19 -6L20 2M23 -9L26 -3", 0.8))), A("iron", P("M-16 4H16L15 21C9 27 4 29 0 29C-4 29 -9 27 -15 21Z"), 3, cut=mail(6, 28, 15)), A("steel", P("M-17 5C-19 -14 -10 -24 0 -24C10 -24 19 -14 17 5C6 1 -6 1 -17 5Z"), 7, cut=M(S("M8 -20C12 -14 13 -7 13 0", 0.8))),
                           A("bronze", P("M-18 -1C-6 -5 6 -5 18 -1V5C6 1 -6 1 -18 5Z"), 1.6), A("bronze", P("M-2.5 -25H2.5L3 13L0 17L-3 13Z"), 1.8), A("bronze", M(C(9, 0, 1.4), C(15, 1.5, 1.4)), 1), A("iron", M(C(15.5, -3, 4)), 2)]),
    "helmet-mask": ("", [A("darkleather", P("M-19 -16C-14 -30 14 -30 19 -16L22 4L17 6L-17 6L-22 4Z"), 4), A("bone", P(HEAD), 8, cut=M(S("M4 -22C9 -21 13 -17 14 -12M13 5C12 11 9 16 5 20M4 13L6 18", 1)) + S("M0 -26V-12", 1)), A("black", M(P("M3 -5L15 -10C15 -2 10 2 5 1Z")), 0.8), A("bone", P("M0 -10L3 5L0 9L-3 5Z"), 2), A("black", P("M-8 14C-3 12 3 12 8 14C4 17 -4 17 -8 14Z"), 0.8), A("crimson", M(P("M7 4L15 2L14 5L8 7Z")), 1), A("bronze", M(C(17, -9, 1.6)), 1.1)]),
    "helmet-cap": ("", [A("feather", P("M8 -12C14 -26 24 -31 30 -29C29 -18 22 -8 11 -4Z"), 2.5, cut=S("M10 -7C16 -17 22 -24 28 -28", 0.9)), A("leather", P("M-16 8C-19 -14 -11 -23 0 -23C11 -23 19 -14 16 8Z"), 8, cut=S("M0 -22V4M-9 -19C-12 -10 -12 -2 -11 5M9 -19C12 -10 12 -2 11 5", 0.8)), A("darkleather", P("M-30 6C-22 -2 -10 0 0 0S22 -2 30 6C24 16 12 20 0 20S-24 16 -30 6Z"), 4, cut=S("M-25 9C-14 3 14 3 25 9", 0.8)), A("leather", P("M-17 0C-6 4 6 4 17 0V-5C6 -1 -6 -1 -17 -5Z"), 1.6), A("bronze", R(-4, -4, 8, 7, 1.5), 1.6, cut=R(-1.5, -2, 3, 3))]),
    "helmet-circlet": ("", [A("silver", P("M-26 -4C-20 -14 20 -14 26 -4C20 -9 -20 -9 -26 -4Z"), 1.4), A("silver", P("M-26 -5C-26 8 -12 15 0 15S26 8 26 -5C22 4 10 7 0 7S-22 4 -26 -5Z"), 2.4, cut=S("M-24 2C-16 11 16 11 24 2", 0.8)), A("silver", M(P("M4 8C10 2 14 -4 24 -9C22 0 14 8 6 13Z")), 1.6), A("silver", P("M0 -12L8 4L0 24L-8 4Z"), 2), A("sapphire", P("M0 -7L5 4L0 18L-5 4Z"), 3, flat=True), A("amethyst", M(C(14, 6, 2.2)), 1.5)]),
    # Armaduras
    "body-mail": ("", [A("iron", P("M-10 -24H10L21 -19L30 0L22 6L17 -4L18 28C6 32 -6 32 -18 28L-17 -4L-22 6L-30 0L-21 -19Z"), 5, cut=mail(-22, 30, 30)), A("darkleather", P("M-9 -26C-5 -17 5 -17 9 -26L12 -22C6 -12 -6 -12 -12 -22Z"), 1.8), A("steel", M(P("M10 -24C19 -26 27 -19 29 -10C23 -12 17 -12 13 -9Z")), 3, cut=M(S("M13 -16C18 -18 23 -16 27 -12", 0.8))), A("leather", P("M-17.5 5C-6 9 6 9 17.5 5V11C6 15 -6 15 -17.5 11Z"), 1.8), A("bronze", R(-4.5, 5, 9, 9, 1.5), 1.8, cut=R(-2, 7.5, 4, 4)), A("leather", P("M-3 13H3L2 27H-2Z"), 1.6)]),
    "body-mantle": ("", [A("leather", P("M-14 -14H14L18 27C6 31 -6 31 -18 27Z"), 5, cut=M(S("M8 0L10 27", 0.9)) + S("M0 0V29", 0.9)), A("darkleather", P("M-16.5 10C-5 14 5 14 16.5 10L17 16C5 20 -5 20 -17 16Z"), 1.8), A("fur", T("translate(0 2)", fringe(-14, 8, 28, 11)), 4), A("fur", "".join((P("M-10 -25C-22 -25 -30 -14 -30 -2C-22 -4 -14 -4 0 -2C14 -4 22 -4 30 -2C30 -14 22 -25 10 -25C6 -19 -6 -19 -10 -25Z"),)), 8), A("bone", "".join(P(f"M{x - 1.8} {y}L{x} {y + 7}L{x + 1.8} {y}Z") for x, y in ((-10, -12), (-5, -10), (0, -9), (5, -10), (10, -12))), 1.4), A("bronze", M(C(13, -14, 3)), 2), A("bone", P("M-4 9H4L3 18L0 20L-3 18Z"), 2)]),
    "body-vestment": ("", [A("cloth", P("M-10 -24H10L24 -16L28 4L19 7L15 -4L20 29C7 32 -7 32 -20 29L-15 -4L-19 7L-28 4L-24 -16Z"), 5, cut=M(S("M11 6L15 29M21 -12L23 4", 1.2))), A("steel", P("M0 -19L11 -21C16 -14 16 -5 14 1C5 5 -5 5 -14 1C-16 -5 -16 -14 -11 -21Z"), 6, cut=S("M0 -17V2", 1)), A("steel", M(P("M10 -24C18 -26 26 -20 27 -11C21 -12 16 -12 13 -10Z")), 3), A("crimson", P("M-6 2H6L8 31H-8Z"), 1.8), A("gold", P("M-1.5 9H1.5V14H6V17H1.5V27H-1.5V17H-6V14H-1.5Z"), 1.1), A("gold", P("M-14.5 -1C-5 3 5 3 14.5 -1V4C5 8 -5 8 -14.5 4Z"), 1.5), A("ruby", C(0, 4.5, 2.6), 1.8)]),
    "body-coat": ("", [A("leather", M(P("M9 -24C19 -24 25 -14 29 8L21 12L13 -3Z")), 4, cut=M(S("M22 3L28 1", 1.4))), A("rag", P("M-9 -22H9L7 28H-7Z"), 2, cut=S("M0 -12V28", 0.8)), A("leather", M(P("M4 -26L12 -25C15 -14 14 -6 13 2L22 30L7 31L3 6L3 -10Z")), 4.5, cut=M(S("M12 6L16 30", 1))), A("darkleather", M(P("M3 -27L12 -25L10 -14L3 -8Z")), 1.8), A("darkleather", P("M-14 0C-5 4 5 4 14 0L15 6C5 10 -5 10 -15 6Z"), 1.6), A("bronze", R(-4, 1, 8, 7, 1.3), 1.5, cut=R(-1.8, 3, 3.6, 3)), A("bronze", M(C(5.5, -3, 1.2), C(6, 12, 1.2), C(7, 18, 1.2)), 0.9)]),
    "body-garb": ("", [A("rag", M(P("M9 -23C20 -22 26 -12 29 4L20 8L13 -4Z")), 4, cut=M(S("M19 -14L24 4", 1.1))), A("green", P("M-10 -25L0 -16L10 -25C15 -16 14 -4 12 4L18 29C6 32 -6 32 -18 29L-12 4C-14 -4 -15 -16 -10 -25Z"), 5, cut=S("M8 -20L-10 2M13 9L15 28M-7 10L-9 29M4 9L5 30", 1.2)), A("rag", P("M8 -26L13 -22L-10 3L-13 -1Z"), 1.8, cut=S("M10 -23L-11 1", 0.6)), A("crimson", P("M-13 1C-5 5 5 5 13 1L14 9C5 13 -5 13 -14 9Z"), 2, cut=S("M-12 5C-5 9 5 9 12 5", 0.8)), A("crimson", P("M5 9L11 9L13 25L8 23L6 26Z"), 1.6), A("bone", M(C(24, -4, 2)), 1.4)]),
    "body-raiment": ("", [A("feather", M(P("M10 -24C22 -29 30 -21 31 -11L26 -13L27 -5L21 -9L20 -2L12 -10Z")), 3, cut=M(S("M14 -20L28 -12M14 -17L22 -7", 0.8))), A("cloth", P("M-10 -25L0 -18L10 -25C15 -15 13 -5 12 2L21 29C7 32 -7 32 -21 29L-12 2C-13 -5 -15 -15 -10 -25Z"), 5, cut=M(S("M9 7L15 28", 1.4))), A("midnight", M(P("M5 -20L10 -22L11 3L13 27L6 31L4 4Z")), 1.8), A("silver", P("M-9 -25L0 -16L9 -25L11 -20L0 -9L-11 -20Z"), 1.6), A("silver", P("M-12.5 0C-5 4 5 4 12.5 0V4C5 8 -5 8 -12.5 4Z"), 1.4), A("amethyst", P("M0 -14L4 -9L0 -3L-4 -9Z"), 2, flat=True), A("silver", C(0, 5, 3.5), 2), A("amethyst", C(0, 5, 1.8), 1.2)]),
    # Botas
    "boots-sabatons": ("", [A("iron", P("M-13 -16H8L7 6H-14Z"), 3, cut=mail(-15, 5, 14)), A("steel", P("M-15 -19C-8 -16 3 -16 10 -19L9 -10C3 -7 -8 -7 -14 -10Z"), 2), A("steel", P("M-15 4C-8 7 2 7 8 3L14 9C6 14 -8 14 -17 11Z"), 2.2), A("steel", P("M-17 10C-8 14 6 13 14 8L21 13C12 19 -4 21 -17 19Z"), 2.2), A("steel", P("M20 12C28 15 32 22 30 26H-17V18C-2 21 13 19 20 12Z"), 3), A("bronze", M(C(0, 0, 0.1)) + C(-10, 7.5, 1.4) + C(4, 7.5, 1.4) + C(10, 13, 1.4) + C(-11, 15, 1.4), 1)]),
    "boots-leggings": ("", [A("leather", P("M-13 -30H11L7 6C13 10 22 13 25 19C27 22 26 25 25 27H-16Z"), 4, cut=S("M-8 -28L-9 8M6 8C2 13 -6 14 -14 13", 0.9)), A("steel", P("M-10 -21C-4 -25 6 -24 10 -19L8 -9C4 -4 -4 -4 -9 -9Z"), 5, cut=S("M0 -23V-6", 0.9)), A("steel", P("M-8 -5C-3 -2 3 -2 7 -5L5 7C2 10 -5 10 -8 7Z"), 3), A("darkleather", P("M-14 -28C-6 -25 5 -25 12 -28L11 -23C5 -20 -6 -20 -13 -23Z"), 1.5), A("darkleather", P("M-15 9C-6 12 4 11 9 8L12 11C6 16 -7 17 -16 15Z"), 1.6), A("dark", P("M-17 25H27V29H-17Z"), 1.2)]),
    "boots-shoes": ("", [A("rag", P("M-13 -16H5L5 8H-14Z"), 3, cut=S("M-13 -11L5 -14M-13 -6L5 -9M-14 -1L5 -4", 0.8)), A("leather", P("M-17 -1C-8 3 2 1 7 -4C12 6 24 9 29 17C31 21 30 25 29 27H-18Z"), 5, cut=S("M10 6C6 11 3 17 4 26", 0.9)), A("string", S("M8 1L13 8M13 0L8 9M14 5L18 12M19 5L13 12", 1.1), 0.7), A("darkleather", P("M-17 -4C-8 0 2 -2 7 -7L9 -1C2 5 -8 7 -18 3Z"), 1.6), A("bronze", C(-5, 2, 2.2), 1.5), A("dark", P("M-19 25H31V29H-19Z"), 1.2)]),
    "boots-sandals": ("", [A("skin", P("M-13 -24H3L4 4C10 9 22 14 28 21C29 24 28 25 26 25H-14Z"), 6), A("leather", P("M-14 -22L4 -13L4 -9L-14 -18Z") + P("M4 -22L-14 -13V-9L4 -18Z") + P("M-14 -8L4 1V5L-14 -4Z") + P("M4 -7L-14 2V6L4 -3Z") + P("M-14 9C-4 12 6 10 11 6L15 9C8 16 -4 17 -14 15Z") + P("M19 12L24 15C20 21 17 23 13 25H8C14 22 17 18 19 12Z"), 1.6), A("gold", C(-5, -14, 2.4) + C(-5, 0, 2.4), 1.6), A("sapphire", C(1, 12, 2.4), 1.7), A("leather", P("M-17 23H29C32 25 31 29 28 29H-17Z"), 1.6)]),
    # Guantes
    "gloves-mitts": ("rotate(8)", [A("steel", P("M-13 3L-23 -9C-25 -15 -19 -18 -15 -13L-10 -6Z"), 4), A("steel", P("M-12 -14C-12 -25 -4 -29 3 -28C11 -27 14 -20 13 -12L12 -2H-13Z"), 5, cut=S("M-12 -17C-4 -21 6 -21 13 -16", 1)), A("steel", P("M-14 -9C-4 -13 6 -13 14 -8L13 1C4 -3 -4 -3 -13 0Z"), 3), A("steel", P("M-13 -2C-4 -6 5 -6 13 -1L11 11H-12Z"), 3), A("leather", P("M-12 9H12L17 26C7 30 -7 30 -17 26Z"), 3.5, cut=S("M-6 13L-9 27M6 13L9 27", 0.9)), A("iron", P("M-14 14H14L16 20H-16Z"), 1.6), A("bronze", C(-9, 17, 1.4) + C(0, 17, 1.4) + C(9, 17, 1.4) + C(-8, -5, 1.4) + C(8, -5, 1.4), 1)]),
    "gloves-cuffs": ("", [A("steel", T("translate(-13 2) rotate(-10)", P("M-10 -22C-3 -26 5 -26 12 -22L9 20C4 24 -4 24 -9 20Z")), 5, cut=T("translate(-13 2) rotate(-10)", S("M-9 -14C-3 -17 5 -17 11 -14M-8 12C-3 15 4 15 9 12", 1))), A("steel", T("translate(13 3) rotate(10)", P("M-12 -22C-5 -26 3 -26 10 -22L9 20C4 24 -4 24 -9 20Z")), 5, cut=T("translate(13 3) rotate(10)", S("M-11 -14C-5 -17 3 -17 9 -14M-9 12C-4 15 3 15 8 12", 1))), A("bronze", T("translate(-13 2) rotate(-10)", P("M1 -11L6 -1L1 9L-4 -1Z")) + T("translate(13 3) rotate(10)", P("M-1 -11L4 -1L-1 9L-6 -1Z")), 2), A("ruby", T("translate(-13 2) rotate(-10)", C(1, -1, 2.4)) + T("translate(13 3) rotate(10)", C(-1, -1, 2.4)), 1.6)]),
    "gloves-wraps": ("rotate(8)", [A("skin", P("M-12 -4C-14 -20 -8 -25 0 -25C9 -25 14 -20 13 -8L11 2H-11Z"), 5, cut=S("M-6 -24V-12M0 -25V-12M6.5 -24V-12", 1.2)), A("skin", P("M-13 2L-19 -7C-20 -12 -14 -14 -11 -10L2 -7C5 -4 3 0 0 0Z"), 3), A("rag", P("M-14 -9L13 -13L14 -7L-14 -2Z") + P("M-14 -2L13 -5L13 1L-13 5Z"), 2, cut=S("M-13 -5L13 -9M-13 2L13 -2", 0.7)), A("rag", P("M-12 4L12 1L13 8L-12 11Z") + P("M-12 10L13 7L14 15L-13 18Z") + P("M-13 17L14 14L15 22L-14 25Z") + P("M-14 24L15 21L16 27C6 30 -6 31 -15 29Z"), 2.2, cut=S("M-12 14L13 11M-13 21L14 18", 0.7)), A("rag", P("M12 22L21 26L18 28L22 32L13 28Z"), 1.2)]),
    # Una mano
    "sword-curved": curved("M4.5 13H-3.5C-2 0 -3 -12 -9 -24C-13 -32 -17 -37 -22 -40C-9 -38 2 -28 5 -14C7 -4 6 4 4.5 13Z", "M1.5 9C2 -6 -1 -20 -11 -32"),
    "sword-short": (TILT, [A("steel", M(P("M0 -34C3 -28 8 -22 7.5 -14C7 -6 5 -2 6 9H0Z")), 7, cut=S("M0 -24V6", 1.8), flat=True), A("darkwood", R(-2.6, 14, 5.2, 17, 1.2), 2.4, cut=wraps(14, 31, 3)), A("bronze", P("M-10 8H10L11 13C6 16 -6 16 -11 13Z"), 2.2), A("bronze", P("M-6 31C-4 29 4 29 6 31C7 36 4 39 0 39S-7 36 -6 31Z"), 2.8)]),
    "dagger-kris": (TILT, [A("steel", P("M1 -42C5 -35 -3 -31 1 -25C6 -19 -3 -15 1 -9C5 -4 1 1 5 6H-4C-5 0 -1 -3 -4 -9C-7 -15 1 -19 -4 -25C-7 -31 1 -35 1 -42Z"), 3.5, cut=S("M0 -34C2 -31 -4 -28 -1 -24C3 -18 -4 -15 -1 -9C1 -4 0 0 0 4", 0.7), flat=True), A("bronze", P("M-9 4C-4 8 5 7 11 2C11 8 6 12 0 12S-8 9 -9 4Z"), 2), A("darkwood", P("M-2.5 12H2.5L4 24C6 29 2 33 -2 31C-4 29 -3 26 -3 22Z"), 2.5, cut=wraps(13, 26, 3)), A("emerald", C(1, 28.5, 2), 1.4)]),
    "dagger-knife": (TILT, [A("steel", P("M-3 6V-24C-2 -31 2 -36 7 -40C8 -28 6 -14 5 6Z"), 4.5, cut=S("M-1 2V-24", 0.8), flat=True), A("bronze", R(-5, 5, 11.5, 4, 1.4), 1.8), A("bone", P("M-3 9H4L5 20C6 27 4 30 0 30C-4 30 -5 26 -3 20Z"), 3.2, cut=S("M-3 15H4.5M-3 21H5", 0.8)), A("bronze", C(0.5, 13, 1.2) + C(0.5, 25, 1.2), 0.9)]),
    "claw-hook": ("", [A("bone", P("M-20 12C-27 -4 -20 -22 -4 -29C-9 -18 -11 -8 -8 10Z") + P("M-5 10C-9 -8 0 -24 16 -29C9 -18 6 -6 8 10Z") + P("M10 12C9 -4 16 -16 29 -20C23 -10 21 0 21 12Z"), 5, cut=S("M-17 4C-20 -6 -15 -17 -8 -23M-1 4C-3 -8 4 -18 11 -24M14 6C14 -3 19 -11 25 -16", 0.8)), A("fur", T("translate(0 8)", fringe(0, 18, 24, 9)), 3), A("leather", P("M-23 7C-9 2 9 2 23 7L21 17C9 12 -9 12 -21 17Z"), 2.4, cut=S("M-20 12C-8 7 8 7 20 12", 0.8)), A("iron", M(C(8, 8.5, 1.8), C(16, 10.5, 1.8)), 1.3)]),
    "axe-crescent": (HEAVY, [HAFT[0], A("steel", P("M1 -29L9 -31C12 -38 16 -43 22 -47C32 -33 32 -13 20 0C16 -4 12 -10 10 -17L1 -19Z"), 7, cut=S("M21 -38C26 -29 25 -17 20 -8", 1), flat=True), A("bronze", R(-3.6, -34, 7.2, 19, 1.5), 2.2, cut=S("M-3 -29H3M-3 -20H3", 0.8)), A("steel", P("M0 -44L3 -34H-3Z"), 2.5, flat=True), *HAFT[1:]]),
    "axe-cleaver": (HEAVY, [HAFT[0], A("steel", P("M-3 -42H17L22 -36L21 -12L17 -8C10 -12 6 -12 -3 -12Z"), 5, cut=S("M4 -36H13M19 -32V-16", 0.9) + C(14, -34, 1.8), flat=True), A("iron", R(-4, -40, 6.5, 27, 1.2), 2), A("bronze", C(-0.5, -34, 1.5) + C(-0.5, -26, 1.5) + C(-0.5, -18, 1.5), 1), *HAFT[1:]]),
    "mace-hammer": (HEAVY, [HAFT[0], A("steel", P("M-12 -38H12L16 -35V-19L12 -16H-12L-16 -19V-35Z"), 4, cut=M(S("M9 -36V-18", 0.9)), flat=True), A("bronze", R(-4, -40, 8, 26, 1.5), 2), A("bronze", C(0, -27, 3), 2), *HAFT[1:]]),
    "mace-club": (HEAVY, [A("darkwood", P("M-3 38L-2.5 10L-8 -22C-9 -36 -5 -42 1 -42C8 -42 11 -35 8 -20L3 10L3 38Z"), 6, cut=S("M-3 -30L-1 8M4 -28L1 4", 0.8)), A("iron", R(-9, -20, 18, 4, 1.4) + R(-9.5, -33, 19, 4, 1.4), 1.6), A("steel", P("M-8 -37L-16 -34L-8 -31Z") + P("M9 -37L17 -34L9 -31Z") + P("M-8 -24L-15 -20L-7 -17Z") + P("M8 -24L15 -20L7 -17Z") + P("M-3 -41L1 -49L5 -41Z"), 2.2, flat=True), A("steel", C(0, -26, 2.6), 2), A("leather", R(-3.2, 16, 6.4, 19, 1), 2.6, cut=wraps(16, 35, 3.2))]),
    "mace-pick": (HEAVY, [HAFT[0], A("steel", P("M0 -33C12 -34 22 -29 29 -17C20 -23 10 -24 0 -22Z"), 5, flat=True), A("steel", P("M0 -36H-10L-14 -34V-20L-10 -18H0Z"), 3, flat=True), A("bronze", R(-4, -38, 8, 22, 1.5), 2.2, cut=S("M-3 -32H3M-3 -22H3", 0.8)), A("steel", P("M0 -46L3 -38H-3Z"), 2.4, flat=True), *HAFT[1:]]),
    "flail-twin": ("", [A("darkwood", S("M-24 25L-7 6", 4.4), 2.2), A("leather", S("M-23 24L-15 15", 5.2), 2.4), A("iron", "".join(C(x, y, 2.1, 1.7) for x, y in ((-7, 1), (-8, -4), (-8, -9), (-1, 3), (4, 2), (9, 3), (14, 6)))), A("bronze", C(-6, 5, 3), 2), A("steel", "".join(T(f"translate({x} {y}) rotate({a})", P("M-2.2 -7L0 -13L2.2 -7Z")) for x, y in ((-7, -18), (18, 14)) for a in range(0, 360, 60)), 2, flat=True), A("iron", C(-7, -18, 8) + C(18, 14, 8), 6.5), A("bronze", C(-24.5, 25.5, 3.2), 2.2)]),
    "sceptre-bone": (HEAVY, [A("darkwood", R(-2.2, -16, 4.4, 52, 1.5), 2.2, cut=wraps(-4, 30, 2.4, 4)), A("bone", P("M0 -42C10 -42 12 -34 11 -28C10 -23 6 -22 5 -16H-5C-6 -22 -10 -23 -11 -28C-12 -34 -10 -42 0 -42Z"), 6, cut=S("M-2 -18V-22M2 -18V-22", 0.8)), A("black", M(C(5, -30, 2.8, 3.2)) + P("M0 -28L1.8 -24H-1.8Z"), 0.8), A("bronze", R(-4, -17, 8, 4, 1.3), 1.8), A("feather", P("M-4 -12L-13 2L-9 3L-3 -7Z") + P("M4 -12L11 5L7 4L2 -7Z"), 1.8), A("bone", C(0, 37, 3.6), 2.6)]),
    "wand-bone": (TILT, [A("bone", P("M-3 -30C-6 -36 -1 -40 1 -36C4 -40 8 -35 4 -30C2 -22 2 -10 2.5 4H-2.5C-2 -10 -2 -22 -3 -30Z"), 3, cut=S("M0 -26V0", 0.7)), A("darkleather", R(-2.8, 3, 5.6, 22, 1.3), 2.5, cut=wraps(3, 25, 2.9)), A("string", S("M-3 -6L3 -9M-3 -3L3 -6M-3 -13L3 -16", 1.1), 0.7), A("bone", P("M-3 24H3C7 28 4 33 0 31C-4 33 -7 28 -3 24Z"), 2.5), A("emerald", C(0.5, -31, 2.4), 1.6)]),
    "wand-twisted": (TILT, [A("darkwood", S("M0 32C5 22 -5 14 0 4C5 -4 -4 -10 0 -18", 4.4), 2.4), A("darkwood", S("M0 -16C-10 -20 -9 -34 1 -38M0 -16C9 -18 11 -28 6 -33", 3), 1.6), A("amethyst", P("M0 -33L4.5 -26L0 -18L-4.5 -26Z"), 3, flat=True), A("bronze", P("M-4 -14L4 -17L4.5 -12L-3.5 -9Z") + P("M-4 18L4 15V20L-4 23Z"), 1.5)]),
    # Dos manos
    "greatsword-saw": (HEAVY, [A("steel", M(P("M0 -44L6 -36L4 -33L8 -29L5 -25L9 -20L6 -16L10 -11L6.5 -7L9 -1L7 5H0Z")), 7, cut=S("M0 -34V2", 1.5), flat=True), A("darkleather", R(-2.6, 12, 5.2, 24, 1), 2.4, cut=wraps(12, 36, 2.9)), A("iron", M(P("M0 5H8L17 9L15 -2L21 7L17 14H0Z")), 2.2), A("ruby", C(0, 9.5, 2.6), 1.8), A("iron", P("M-3.5 35H3.5L5 39L0 45L-5 39Z"), 2.2)]),
    "greatsword-curved": (HEAVY, [A("steel", P("M5 7H-4C-2 -8 -4 -18 -9 -28C-12 -34 -16 -39 -21 -42C-6 -42 6 -31 9 -16C10 -7 8 0 5 7Z"), 6, cut=S("M2 3C4 -12 0 -26 -10 -36", 1.1), flat=True), A("darkleather", R(-2.5, 11, 5, 25, 1), 2.3, cut=wraps(11, 36, 2.8)), A("bronze", P("M-11 9C-8 5 9 4 13 8C11 13 -8 14 -11 9Z"), 2.4), A("crimson", P("M-2 36L5 35L9 45L4 42L1 46L-1 41L-5 43Z"), 1.6), A("bronze", C(0, 37, 3.4), 2.4)]),
    "greataxe-halberd": (HEAVY, [*pole(), A("steel", P("M0 -50L3.5 -38L2 -32H-2L-3.5 -38Z"), 3.4, flat=True), A("steel", P("M1 -36L9 -36L18 -42C24 -34 24 -22 17 -12L9 -19L1 -19Z"), 6, cut=S("M14 -34C17 -29 17 -23 14 -18", 0.9), flat=True), A("steel", P("M-1 -33L-15 -30L-10 -25L-1 -22Z"), 3.5, flat=True), A("bronze", R(-3.4, -37, 6.8, 21, 1.4), 2, cut=S("M-3 -31H3M-3 -22H3", 0.8))]),
    "greataxe-glaive": (HEAVY, [*pole("darkwood"), A("steel", P("M3 -14H-4C-5 -24 -6 -32 -2 -41C1 -47 7 -50 13 -51C13 -42 14 -26 3 -14Z"), 6, cut=S("M0 -18C-1 -28 1 -38 8 -46", 1), flat=True), A("steel", P("M-3 -26L-11 -31L-5 -20Z"), 2, flat=True), A("bronze", P("M-5 -16H4L3 -7H-4Z"), 2), A("crimson", P("M-4 -8L4 -8L7 4L3 1L1 6L-2 1L-6 4Z"), 1.6)]),
    "greatmace-maul": (HEAVY, [HAFT[0], A("rock", P("M-15 -41L10 -44L20 -36L19 -20L10 -13L-13 -15L-20 -24L-19 -35Z"), 7, cut=S("M-12 -34L-4 -28L-8 -19M8 -38L6 -30L14 -25", 0.9)), A("iron", R(-4.5, -45, 9, 33, 1.5) + P("M-20 -31H20V-25H-20Z"), 1.8), A("iron", C(0, -28, 4), 2.6), A("bronze", M(C(12, -28, 1.7)), 1.2), *HAFT[1:]]),
    "greatmace-club": (HEAVY, [A("darkwood", P("M-3 42L-3 12L-12 -18C-15 -34 -10 -44 0 -45C11 -45 15 -34 12 -17L4 12L3 42Z"), 9, cut=S("M-5 -36C-7 -26 -3 -10 -1 8M5 -37C7 -26 4 -12 2 4", 1)), A("iron", P("M-13 -22H13L12 -16H-12Z") + P("M-14 -36H14L14 -30H-14Z"), 1.8), A("steel", M(P("M13 -39L22 -35L13 -29Z"), P("M12 -24L20 -19L11 -14Z")) + P("M-4 -44L0 -53L4 -44Z") + P("M-3.5 -30L0 -23L3.5 -30L0 -36Z"), 2.4, flat=True), A("fur", T("translate(0 4)", fringe(0, 10, 5.5, 4)), 1.8), A("leather", R(-3.6, 18, 7.2, 20, 1), 2.8, cut=wraps(18, 38, 3.6))]),
    "spear-forked": ("translate(-1 1) rotate(45) scale(0.93)", [*pole(), A("steel", P("M-1.8 -24L-2.5 -40L0 -48L2.5 -40L1.8 -24Z"), 2.6, flat=True), A("steel", M(P("M0 -24C7 -24 8 -30 7 -36L10 -46L12.5 -35C13 -24 8 -18 0 -17Z")), 2.8, flat=True), A("bronze", R(-3.4, -21, 6.8, 9, 1.4), 2, cut=S("M-3 -17H3", 0.8))]),
    "spear-barbed": ("translate(-1 1) rotate(45) scale(0.93)", [*pole("darkwood"), A("steel", M(P("M0 -48L5 -34L10 -27L5 -28L10 -19L4 -21L3 -14H0Z")), 5, cut=S("M0 -38V-18", 0.9), flat=True), A("string", S("M-3 -13L3 -11M-3 -10L3 -8M-3 -7L3 -5", 1.4), 0.9), A("feather", P("M2 -8L10 4L6 4L1 -3Z") + P("M-2 -8L-8 5L-5 5L-1 -2Z"), 1.5)]),
    "quarterstaff-crescent": ("translate(-4 4) rotate(45) scale(0.84)", [shaft(-34, 40, 2.2, "darkwood"), A("leather", R(-2.8, -10, 5.6, 20, 1), 2.5, cut=wraps(-10, 10, 3)), A("steel", P("M0 -32C-9 -33 -13 -40 -11 -49C-7 -41 7 -41 11 -49C13 -40 9 -33 0 -32Z"), 4, flat=True), A("bronze", R(-3.4, -34, 6.8, 8, 1.4), 2), band(-13, 3.3), band(10, 3.3), A("steel", P("M-3 35H3L2 42L0 46L-2 42Z"), 2.4, flat=True), A("bronze", R(-3.2, 30, 6.4, 6, 1.4), 2), A("crimson", P("M-2 -26L-8 -15L-5 -15L-1 -21Z") + P("M2 -26L7 -14L4 -15L1 -21Z"), 1.4)]),
    "quarterstaff-bladed": (TILT, [shaft(-32, 32, 2.3), A("leather", R(-2.9, -10, 5.8, 20, 1), 2.6, cut=wraps(-10, 10, 3)), *(A("steel", T(f"rotate({a})", P("M-3 -20C-6 -30 -4 -39 3 -45C5 -37 6 -28 3 -20Z")), 4.5, cut=T(f"rotate({a})", S("M0 -23C-1 -30 0 -36 2 -40", 0.8)), flat=True) for a in (0, 180)), A("iron", R(-3.8, -23, 7.6, 7, 1.4) + R(-3.8, 16, 7.6, 7, 1.4), 2), band(-13, 3.4), band(10, 3.4)]),
    "staff-crook": (HEAVY, [A("darkwood", S("M0 43C2 28 -2 10 0 -14C1 -26 12 -26 12 -34C12 -42 2 -45 -5 -40C-10 -35 -6 -28 -1 -30", 4.2), 2.3), A("darkwood", S("M0 -12L-7 -20M1 2L7 -4", 2.4), 1.3), A("green", P("M-7 -20C-13 -22 -13 -28 -10 -30C-6 -28 -5 -24 -7 -20Z") + P("M7 -4C13 -5 15 -11 13 -14C8 -13 6 -9 7 -4Z") + P("M12 -30C18 -30 21 -35 20 -39C15 -39 12 -35 12 -30Z"), 1.6), A("emerald", C(1.5, -36, 3.6), 2.6), A("leather", R(-2.8, 8, 5.6, 14, 1), 2.4, cut=wraps(8, 22, 3)), A("string", S("M-3 -8L3 -10M-3 -5L3 -7", 1.3), 0.9)]),
    "staff-skull": (HEAVY, [shaft(-24, 44, 2.1, "darkwood"), A("bone", M(P("M3 -28C12 -28 17 -36 14 -47C11 -40 8 -37 2 -37Z")), 3), A("bone", P("M0 -42C9 -42 10 -35 9 -30C8 -26 5 -25 4 -19H-4C-5 -25 -8 -26 -9 -30C-10 -35 -9 -42 0 -42Z"), 5), A("black", M(C(4, -31, 2.5, 2.8)) + P("M0 -28L1.5 -25H-1.5Z"), 0.8), A("glow", M(C(4, -31, 1)), 2, depth=0.7), A("iron", R(-3.4, -20, 6.8, 7, 1.4), 2), A("rag", P("M-3 -13L3 -14L7 2L3 -1L1 5L-2 0L-6 3Z"), 1.6), A("leather", R(-2.6, 8, 5.2, 13, 1), 2.4, cut=wraps(8, 21, 2.8)), A("iron", P("M-2.5 38H2.5L0 46Z"), 1.6)]),
    "bow-recurve": ("translate(1 1) rotate(45) scale(0.94)", [A("string", S("M12 -36V36", 0.9), 0.8), A("darkwood", P("M19 -43C13 -45 9 -41 8 -36C5 -28 -9 -24 -8.5 -9L-6 0L-8.5 9C-9 24 5 28 8 36C9 41 13 45 19 43C15 42 14 39 13 35C11 26 -2 22 -2 9V-9C-2 -22 11 -26 13 -35C14 -39 15 -42 19 -43Z"), 3, cut=S("M-5 -12C-4 -22 5 -27 9 -35M-5 12C-4 22 5 27 9 35", 0.8)), A("bone", P("M19 -44C13 -46 9 -42 8 -37L13 -35C14 -39 15 -42 19 -44Z") + P("M19 44C13 46 9 42 8 37L13 35C14 39 15 42 19 44Z"), 1.8), A("leather", P("M-9 -8H-1V8H-9Z"), 2.8, cut="".join(S(f"M-9 {y + 1}L-1 {y - 1}", 0.8) for y in (-5, -2, 1, 4))), A("string", S("M-8 -14L0 -12M-7 -17L1 -15M-8 14L0 12M-7 17L1 15", 1.2), 0.8)]),
    "bow-great": ("translate(1 1) rotate(45) scale(0.94)", [A("string", S("M13 -40V40M10 -40V40", 0.8), 0.7), A("iron", P("M16 -43C0 -41 -13 -28 -12 -10L-8 0L-12 10C-13 28 0 41 16 43C6 33 -3 24 -4 10V-10C-3 -24 6 -33 16 -43Z"), 3.4, cut=S("M-8 -12C-8 -24 1 -33 8 -38M-8 12C-8 24 1 33 8 38", 0.9)), A("steel", P("M-11 -20L-19 -24L-9 -28Z") + P("M-11 20L-19 24L-9 28Z"), 2, flat=True), A("bronze", P("M-13 -11H-2V-7H-12Z") + P("M-13 11H-2V7H-12Z") + P("M17 -44L8 -42L10 -35Z") + P("M17 44L8 42L10 35Z"), 1.5), A("darkleather", P("M-11 -8H-2V8H-11Z"), 3, cut="".join(S(f"M-11 {y + 1}L-2 {y - 1}", 0.8) for y in (-5, -2, 1, 4)))]),
    "crossbow-cannon": (HEAVY, [A("wood", P("M-4 -8H4L6 12L8 34L2 41H-3L-5 12Z"), 3.2, cut=S("M0 0V24", 1)), A("iron", P("M-7 -40H7L6 -4H-6Z"), 6, cut=S("M-7 -30H7M-6.5 -14H6.5", 1)), A("bronze", R(-9, -43, 18, 7, 1.8) + R(-8, -24, 16, 5, 1.5) + R(-8, -7, 16, 5, 1.5), 2.2), A("black", C(0, -42.5, 4.5, 1.6), 0.8), A("steel", P("M7 -26L22 -20L20 -15L7 -17Z") + P("M-7 -26L-22 -20L-20 -15L-7 -17Z"), 2.4), A("iron", S("M4 13C11 15 11 22 5 23", 2), 1), A("bronze", R(-4.5, 32, 12, 4, 1), 1.6)]),
    # Mano izquierda
    "tower-stone": ("", [A("rock", P("M-20 -26L-6 -30L8 -29L20 -25L21 0L19 23L6 30L-7 29L-19 24L-21 0Z"), 5, cut=S("M-16 -20L-8 -12L-12 -3M14 -22L10 -14M12 24L8 16L14 10", 1)), A("rock", P("M0 -21C8 -21 12 -15 11 -6C11 4 7 9 5 18H-5C-7 9 -11 4 -11 -6C-12 -15 -8 -21 0 -21Z"), 4, cut=M(S("M3 -9L9 -12", 1.6)) + S("M-5 9H5", 1.6) + S("M0 -8V2", 1.2)), A("iron", M(P("M15 -27L21 -25L22 -12L16 -13Z"), P("M16 12L21 11L19 24L14 26Z")), 1.6), A("bronze", M(C(18.5, -19, 1.4), C(17.5, 18, 1.4)), 1)]),
    "tower-spiked": ("", [A("steel", M(P("M18 -22L29 -27L19 -13Z"), P("M19 10L30 14L18 20Z")) + P("M-5 -27L0 -32L5 -27Z"), 2.6, flat=True), A("iron", P("M-18 -26C-6 -29 6 -29 18 -26L20 0L17 22L0 31L-17 22L-20 0Z"), 3), A("steel", P("M-14 -22C-5 -25 5 -25 14 -22L16 0L13 19L0 26L-13 19L-16 0Z"), 5, cut=S("M0 -24V25M-15 0H15", 1.2)), A("bronze", P("M0 -13L11 0L0 13L-11 0Z"), 2.4), A("ruby", P("M0 -8L6.5 0L0 8L-6.5 0Z"), 3, flat=True), A("bronze", M(C(16.5, -20, 1.5), C(18, 0, 1.5), C(14, 19, 1.5)), 1)]),
    "targe-hide": ("", [A("fur", "".join(T(f"rotate({a})", P("M-6 -20L-3 -30L0 -26L4 -31L6 -20Z")) for a in range(0, 360, 24)), 3), A("leather", C(0, 0, 23), 8, cut="".join(T(f"rotate({a})", S("M0 -20V-9", 0.9)) for a in range(0, 360, 60))), A("bone", M(P("M4 -4C14 -6 18 -13 16 -21C12 -15 8 -13 2 -12Z")), 3), A("bone", P("M0 -13C7 -13 8 -7 7 -2L4 5L3 14H-3L-4 5L-7 -2C-8 -7 -7 -13 0 -13Z"), 4), A("black", M(P("M2 -5L6 -6L5 -2L2 -1Z")), 0.7), A("string", "".join(T(f"rotate({a})", S("M-2 -22L2 -20", 1.2)) for a in range(0, 360, 20)), 0.8)]),
    "crest-sun": ("", [A("gold", "".join(T(f"rotate({a})", P("M-4 -20L0 -31L4 -20Z")) for a in range(0, 360, 30)), 2, flat=True), A("silver", C(0, 0, 23), 3), A("cloth", C(0, 0, 18.5), 5, cut="".join(T(f"rotate({a})", S("M0 -17V-10", 1)) for a in range(15, 375, 30))), A("gold", C(0, 0, 10.5), 3, cut=C(0, 0, 8)), A("amethyst", C(0, 0, 6.5), 4, flat=True)]),
    "buckler-spiked": ("", [A("steel", "".join(T(f"rotate({a})", P("M-3.5 -21L0 -31L3.5 -21Z")) for a in range(0, 360, 45)), 2.2, flat=True), A("iron", C(0, 0, 23.5), 3), A("darkwood", C(0, 0, 19), 4, cut=S("M-11 -16V16M-4 -19V19M4 -19V19M11 -16V16", 0.8)), A("iron", R(-20, -2.5, 40, 5, 1) + R(-2.5, -20, 5, 40, 1), 1.6), A("steel", P("M0 -10L8 0L0 10L-8 0Z"), 6, flat=True)]),
    "focus-antler": ("", [A("bone", M(S("M0 24C8 16 6 8 10 0C14 -8 22 -10 24 -22M10 0C8 -10 10 -18 6 -28M17 -8C24 -8 28 -12 29 -16", 4)), 2.2), A("darkwood", P("M-7 12C-3 9 3 9 7 12L4 29L0 32L-4 29Z"), 3, cut=S("M0 12V29", 0.8)), A("string", S("M-6 15L6 13M-6 18L6 16M-5 21L5 19", 1.3), 0.9), A("emerald", P("M0 -14L7 -4L0 9L-7 -4Z"), 4, flat=True), A("string", S("M0 -14L-7 -20M0 -14L7 -20", 0.8), 0.6)]),
    "focus-crystal": ("", [A("sapphire", P("M-3 14L-14 -8L-11 -18L-4 -8Z") + P("M3 14L14 -10L12 -20L4 -8Z"), 4, flat=True), A("sapphire", P("M-6 14L-7 -14L0 -31L7 -14L6 14Z"), 5, flat=True), A("silver", P("M-16 8L-9 14H9L16 8L13 20L6 24L4 30H-4L-6 24L-13 20Z"), 2.6, cut=S("M-11 18H11", 0.8)), A("amethyst", C(0, 18.5, 2.6), 1.8)]),
    # Cinturones
    "belt-plate": ("", [A("darkleather", P("M-31 -8C-14 1 14 1 31 -8V8C14 17 -14 17 -31 8Z"), 3), A("steel", M(P("M9 -5L19 -7V13L9 15Z"), P("M21 -8L30 -11V8L21 12Z")), 2.4, cut=M(S("M14 -4V12M25.5 -7V8", 0.8))), A("steel", P("M-10 -14H10L14 -8V14L10 20H-10L-14 14V-8Z"), 3, flat=True), A("bronze", P("M0 -10L8 3L0 16L-8 3Z"), 2.2), A("ruby", C(0, 3, 3.6), 2.4)]),
    "belt-sash": ("", [A("crimson", P("M5 4L15 5L19 30L12 27L9 31Z") + P("M-2 6L6 6L4 31L-1 27L-5 30Z"), 2.4, cut=S("M9 8L13 27M2 9L0 27", 0.9)), A("crimson", P("M-31 -11C-14 -3 14 -3 31 -11V5C14 13 -14 13 -31 5Z"), 4, cut=S("M-30 -6C-14 2 14 2 30 -6M-30 0C-14 8 14 8 30 0", 1.1)), A("string", P("M-31 -11C-14 -3 14 -3 31 -11V-9C14 -1 -14 -1 -31 -9Z"), 0.9), A("crimson", P("M-6 -7C0 -11 9 -9 10 -2C12 5 6 11 0 10C-7 10 -10 -2 -6 -7Z"), 4, cut=S("M-5 -2C0 -5 5 -4 9 0M-5 4C0 1 4 2 8 5", 0.9)), A("gold", C(22, -2, 2) + C(-22, -2, 2), 1.4)]),
}
ICON |= FAMILY
_KINDS = ("sword greatsword dagger claw axe greataxe mace greatmace spear flail staff quarterstaff wand sceptre bow crossbow talisman trap shield tower crest targe buckler focus quiver "
          "helmet body gloves boots belt")
GEAR = [name for name in ICON if name.split("-")[0] in _KINDS.split()]
# Las clases que tienen bases Runeforged o Runemastered.
RUNIC = {name for name in GEAR if name.split("-")[0] not in "claw axe greataxe staff trap flail sceptre quiver belt shield".split()}


PLAIN, WORKED = ("",), ("", "worn", "fine", "unique")
FAMILIES = {name: (*WORKED, "rune") if name in RUNIC else WORKED for name in GEAR}  # los demás, solo con el acabado normal


def build(name):
    view, parts = ICON[name]
    paint = Painter(name, view)
    for finish in FAMILIES.get(name, PLAIN):
        image = io.BytesIO()
        draw(name, paint, parts, finish).save(image, "PNG")
        target = ICONS / f"pc-{name}{'_' if finish else ''}{finish}.png"
        # 96 colores bastan para algo de este tamaño y ocupan menos de la mitad.
        subprocess.run(["magick", "png:-", "-dither", "FloydSteinberg", "-colors", str(COLORS), "-strip", "-define", "png:compression-level=9", f"png8:{target}"],
                       input=image.getvalue(), check=True)


if __name__ == "__main__":
    ICONS.mkdir(exist_ok=True)
    with ProcessPoolExecutor() as pool:
        list(pool.map(build, sys.argv[1:] or ICON))
