"""Pictures the deck is dressed in, made from the dashboard's own textures and screenshots (PIL; Chrome for the emblem).

Everything is written to screenshots/deck/build/ and remade only when missing (delete the folder to start over):
the marble backgrounds, brass plates, the seal, and the screenshots cropped into bronze display-case frames.
"""
from __future__ import annotations

import hashlib
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "screenshots" / "deck" / "build"
SHOTS = ROOT / "screenshots" / "deck"
TEX = ROOT / "dashboard" / "assets" / "textures"
W, H = 2400, 1350  # backgrounds (16:9)


def _hex(c: str) -> np.ndarray:
    return np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)


def _tile(src: Path, scale: float, size=(W, H)) -> Image.Image:
    tex = Image.open(src).convert("RGB")
    tex = tex.resize((int(tex.width * scale), int(tex.height * scale)), Image.LANCZOS)
    out = Image.new("RGB", size)
    for x in range(0, size[0], tex.width):
        for y in range(0, size[1], tex.height):
            out.paste(tex, (x, y))
    return out


def _vignette(img: np.ndarray, strength: float, centre=(0.5, 0.42)) -> np.ndarray:
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx / w - centre[0]) * 1.25) ** 2 + ((yy / h - centre[1])) ** 2)
    return img * (1 - strength * np.clip(d / 0.8, 0, 1) ** 2)[..., None]


def background(kind: str) -> Path:
    """'dark' (navy marble: title, dividers, close), 'light' (white Carrara: content) or 'bronze'."""
    path = OUT / f"bg_{kind}.png"
    if path.exists():
        return path
    OUT.mkdir(parents=True, exist_ok=True)
    if kind == "dark":
        base = np.asarray(_tile(TEX / "marble-dark.jpg", 1.6).convert("L"), dtype=np.float32) / 255
        lum = np.clip((base - 0.08) / 0.75, 0, 1) ** 1.15
        img = _hex("0e1830")[None, None] * (1 - lum[..., None]) + _hex("b9c6e0")[None, None] * lum[..., None] * 0.85
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        glow = np.exp(-(((xx / W - 0.5) / 0.42) ** 2 + ((yy / H + 0.05) / 0.45) ** 2))
        img = img + glow[..., None] * _hex("2b3f73")[None, None] * 0.55   # lamp light from above
        img = _vignette(img, 0.55)
    elif kind == "light":
        base = np.asarray(_tile(TEX / "marble.jpg", 1.5), dtype=np.float32)
        img = base * 0.5 + _hex("f6f4ef")[None, None] * 0.5
        img = _vignette(img, 0.07)
    else:
        img = np.asarray(_tile(TEX / "bronze.jpg", 1.4), dtype=np.float32) * 1.05
        img = _vignette(img, 0.35)
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(path, optimize=True)
    return path


def plate(w_in: float, h_in: float, *, dpi: int = 220, screws: bool | None = None, tone: str = "brass") -> Path:
    """A brass (or navy enamel) plate the size of its slide box, with a bevelled edge and, on long plates, two screws."""
    key = f"plate_{tone}_{w_in:.2f}x{h_in:.2f}.png"
    path = OUT / key
    if path.exists():
        return path
    OUT.mkdir(parents=True, exist_ok=True)
    w, h = max(int(w_in * dpi), 8), max(int(h_in * dpi), 8)
    stops = {"brass": ["f4dc9c", "dcb262", "b48a3c", "8f6a2a"], "enamel": ["34497f", "24365f", "1b2a4e", "141f3b"],
             "bronze": ["6b5236", "4a3826", "3a2e22", "2a2118"]}[tone]
    t = np.linspace(0, 1, h)[:, None]
    cols = [_hex(c) for c in stops]
    grad = np.where(t < 0.45, cols[0] + (cols[1] - cols[0]) * (t / 0.45),
                    np.where(t < 0.8, cols[1] + (cols[2] - cols[1]) * ((t - 0.45) / 0.35), cols[2] + (cols[3] - cols[2]) * ((t - 0.8) / 0.2)))
    img = np.repeat(grad[:, None, :] if grad.ndim == 2 else grad, w, axis=1).reshape(h, w, 3)
    rng = np.random.default_rng(7)
    brushed = rng.normal(0, 1, (h, 1)) * 2.2 + rng.normal(0, 1, (h, w)) * 1.2   # brushed metal: horizontal streaks
    img = np.clip(img + brushed[..., None], 0, 255).astype(np.uint8)
    rgba = Image.fromarray(img).convert("RGBA")
    r = max(min(int(min(w, h) * 0.16), int(0.09 * dpi)), 3)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=255)
    rgba.putalpha(mask)
    d = ImageDraw.Draw(rgba)
    edge = min(max(int(h * 0.05), 2), 9)
    light = {"brass": (255, 244, 205, 210), "enamel": (120, 150, 210, 150), "bronze": (176, 138, 62, 170)}[tone]
    dark = {"brass": (110, 80, 30, 255), "enamel": (10, 16, 32, 255), "bronze": (20, 14, 8, 255)}[tone]
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=r, outline=dark, width=max(edge // 2, 2))
    d.rounded_rectangle((edge, edge, w - 1 - edge, h - 1 - edge), radius=max(r - edge, 2), outline=light, width=max(edge // 3, 1))
    if screws if screws is not None else (w / h > 4.5):
        s = int(h * 0.11)
        for cx in (int(h * 0.42), w - int(h * 0.42)):
            cy = h // 2
            d.ellipse((cx - s, cy - s, cx + s, cy + s), fill=(140, 104, 44, 255) if tone == "brass" else (176, 138, 62, 255),
                      outline=dark)
            d.line((cx - s + 2, cy, cx + s - 2, cy), fill=dark, width=max(s // 3, 1))
    rgba.save(path, optimize=True)
    return path


def emblem() -> Path:
    """The dashboard's seal (dashboard/assets/brand/emblem.svg) as a transparent PNG, drawn by headless Chrome."""
    path = OUT / "emblem.png"
    if path.exists():
        return path
    import sys
    sys.path.insert(0, str(ROOT))
    from utils.chrome_pdf import find_browser
    OUT.mkdir(parents=True, exist_ok=True)
    svg = (ROOT / "dashboard" / "assets" / "brand" / "emblem.svg").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "emblem.html"
        page.write_text("<html><body style='margin:0;background:transparent'>"
                        + svg.replace("<svg ", "<svg width='1000' height='1000' style='clip-path:circle(49.2% at 50% 50%)' ", 1) + "</body></html>", encoding="utf-8")
        shot = Path(tmp) / "shot.png"
        subprocess.run([find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--default-background-color=00000000",
                        f"--user-data-dir={Path(tmp) / 'profile'}", "--window-size=1000,1000", f"--screenshot={shot}", page.as_uri()],
                       check=True, capture_output=True, timeout=60)
        img = Image.open(shot).convert("RGBA")
    box = img.getbbox()
    img.crop(box).save(path, optimize=True)
    return path


def framed(name: str, box: tuple[int, int, int, int], *, width_px: int = 1700, tone: str = "bronze") -> tuple[Path, tuple[float, ...]]:
    """Screenshot `name` (in screenshots/deck/, or a path) cropped to `box` (x, y, w, h in its pixels), set in a bronze display-case
    frame with a brass inner rule and a soft shadow. Returns the PNG and the shadow's share of the picture on each side
    (left, top, right, bottom), so a slide can place the frame itself exactly."""
    src = Path(name) if Path(name).is_absolute() or "/" in str(name) else SHOTS / name
    tag = hashlib.md5(f"{src}|{box}|{width_px}|{tone}|{src.stat().st_mtime}".encode()).hexdigest()[:10]
    path = OUT / f"frame_{Path(name).stem}_{tag}.png"
    x, y, w, h = box
    img = Image.open(src).convert("RGB")
    h = min(h, img.height - y)
    shot = img.crop((x, y, x + w, y + h))
    inner_w = width_px
    shot = shot.resize((inner_w, int(h * inner_w / w)), Image.LANCZOS)
    t = max(int(inner_w * 0.013), 10)          # bronze frame thickness
    rule = max(t // 4, 2)                       # brass rule inside it
    fw, fh = shot.width + 2 * t, shot.height + 2 * t
    pad, drop = int(t * 2.2), int(t * 0.9)
    if not path.exists():
        OUT.mkdir(parents=True, exist_ok=True)
        tex = _tile(TEX / ("bronze.jpg" if tone == "bronze" else "marble-dark.jpg"), 0.8, (fw, fh))
        frame = Image.new("RGBA", (fw, fh))
        frame.paste(tex, (0, 0))
        d = ImageDraw.Draw(frame)
        d.rectangle((0, 0, fw - 1, fh - 1), outline=(24, 18, 12), width=2)
        d.rectangle((2, 2, fw - 3, fh - 3), outline=(150, 118, 62), width=1)                  # outer bevel highlight
        d.rectangle((t - rule - 1, t - rule - 1, fw - t + rule, fh - t + rule), outline=(214, 178, 104), width=rule)  # brass rule
        frame.paste(shot, (t, t))
        canvas = Image.new("RGBA", (fw + 2 * pad, fh + 2 * pad + drop), (0, 0, 0, 0))
        shadow = Image.new("L", canvas.size, 0)
        ImageDraw.Draw(shadow).rectangle((pad, pad + drop, pad + fw, pad + fh + drop), fill=120)
        shadow = shadow.filter(ImageFilter.GaussianBlur(pad / 2.2))
        canvas.paste(Image.new("RGBA", canvas.size, (12, 10, 8, 255)), (0, 0), shadow)
        canvas.alpha_composite(frame, (pad, pad))
        canvas.save(path, optimize=True)
    cw, ch = fw + 2 * pad, fh + 2 * pad + drop
    return path, (pad / cw, pad / ch, pad / cw, (pad + drop) / ch)


def clear_white(src: Path, out_name: str) -> Path:
    """A copy of an image with its white background made transparent (for pictures dropped onto marble)."""
    path = OUT / out_name
    img = Image.open(src).convert("RGBA")
    arr = np.asarray(img).astype(np.int16)
    white = (arr[..., :3] > 244).all(axis=2)
    arr[white, 3] = 0
    Image.fromarray(arr.astype(np.uint8)).save(path)
    return path


def size_of(name: str) -> tuple[int, int]:
    """A deck screenshot's size in pixels."""
    src = Path(name) if "/" in str(name) else SHOTS / name
    with Image.open(src) as im:
        return im.size


def diff_ok(a: Path, b: Path) -> bool:
    """Whether two images are the same (used when checking a rebuild)."""
    return ImageChops.difference(Image.open(a).convert("RGB"), Image.open(b).convert("RGB")).getbbox() is None
