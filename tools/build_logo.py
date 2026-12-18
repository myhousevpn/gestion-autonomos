"""Genera los recursos del logotipo a partir de la imagen original (fondo blanco -> transparente)."""
import sys
from pathlib import Path

from PIL import Image

PALETTE = [(27, 30, 35), (246, 176, 2), (0, 123, 252)]  # negro, ámbar y azul del logotipo
src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
im = Image.open(src).convert("RGB")
w, h = im.size
px = im.load()
rgba = Image.new("RGBA", im.size)
qx = rgba.load()
for y in range(h):
    for x in range(w):
        r, g, b = px[x, y]
        a = max(255 - r, 255 - g, 255 - b) / 255          # "blanco a alfa"
        a = min(1.0, a / 0.86)                            # el interior de las formas queda opaco
        if a < 0.04:                                      # ruido JPEG del fondo
            qx[x, y] = (255, 255, 255, 0)
            continue
        un = lambda c: max(0, min(255, round((c - 255 * (1 - a)) / a)))  # quita el blanco del borde
        col = (un(r), un(g), un(b))
        if a == 1.0:                                      # tintas planas: quita el ruido JPEG
            near = min(PALETTE, key=lambda p: sum((p[i] - col[i]) ** 2 for i in range(3)))
            if sum((near[i] - col[i]) ** 2 for i in range(3)) < 30 ** 2:
                col = near
        qx[x, y] = (*col, round(a * 255))
box = rgba.getbbox()
mark = rgba.crop(box)
print("bbox", box, mark.size)


def square(img, size, pad, bg=None):
    """Logo centrado en un lienzo cuadrado con margen `pad` (fracción del lado)."""
    canvas = Image.new("RGBA", (size, size), bg or (255, 255, 255, 0))
    inner = round(size * (1 - 2 * pad))
    m = img.copy()
    m.thumbnail((inner, inner), Image.LANCZOS)
    canvas.alpha_composite(m, ((size - m.width) // 2, (size - m.height) // 2))
    return canvas


def save(img, name, **kw):
    img.save(out / name, optimize=True, **kw)
    print(name, (out / name).stat().st_size)


white = (255, 255, 255, 255)
save(square(mark, 512, 0.0), "logo.png")                                  # transparente, sin margen
save(square(mark, 192, 0.0), "logo-192.png")
save(square(mark, 180, 0.10, white).convert("RGB"), "apple-touch-icon.png")
save(square(mark, 192, 0.08, white).convert("RGB"), "icon-192.png")
save(square(mark, 512, 0.08, white).convert("RGB"), "icon-512.png")
save(square(mark, 512, 0.20, white).convert("RGB"), "icon-maskable-512.png")  # zona segura del 80 %
save(square(mark, 32, 0.0), "favicon-32.png")
ico = square(mark, 256, 0.0)
ico.save(out / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
print("favicon.ico", (out / "favicon.ico").stat().st_size)
