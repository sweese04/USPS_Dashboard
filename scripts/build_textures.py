"""Generate the stone and metal textures behind the dashboard's post-office-lobby look.

    python scripts/build_textures.py        # writes dashboard/assets/textures/*.jpg

Every texture tiles seamlessly: the noise is made in the frequency domain (random
phases under a 1/f falloff), which is periodic by construction, and the marble
veins run along whole sine periods across the tile.

- marble.jpg        white Carrara: soft grey clouding and thin branching veins
- marble-dark.jpg   Nero Marquina: near-black with white veins
- bronze.jpg        cast bronze: brushed grain with darker patina mottling
- granite.jpg       grey granite: fine speckle of feldspar, quartz and mica
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parents[1] / "dashboard" / "assets" / "textures"


def noise(size: int, beta: float, rng: np.random.Generator) -> np.ndarray:
    """Tileable fractal noise in 0..1; larger beta = smoother."""
    fx = np.fft.fftfreq(size)[:, None]
    fy = np.fft.fftfreq(size)[None, :]
    f = np.sqrt(fx ** 2 + fy ** 2)
    f[0, 0] = 1.0
    spectrum = (rng.normal(size=(size, size)) + 1j * rng.normal(size=(size, size))) / f ** beta
    spectrum[0, 0] = 0
    field = np.real(np.fft.ifft2(spectrum))
    return (field - field.min()) / (field.max() - field.min())


def veins(size: int, rng: np.random.Generator, *, periods: tuple[int, int], warp: float, sharp: float, beta: float = 1.6) -> np.ndarray:
    """Marble veins: |sin| of a slanted wave, warped by noise; 1 on a vein, 0 between."""
    y, x = np.mgrid[0:size, 0:size] / size
    turbulence = noise(size, beta, rng)
    phase = 2 * np.pi * (periods[0] * x + periods[1] * y) + warp * 2 * np.pi * turbulence
    return (1 - np.abs(np.sin(phase))) ** sharp


def mix(a, b, t) -> np.ndarray:
    """Blend colour `a` into colour `b` by the per-pixel weight array `t` (0 gives `a`, 1 gives `b`)."""
    t = t[..., None]
    return np.asarray(a, float) * (1 - t) + np.asarray(b, float) * t


def save(rgb: np.ndarray, name: str) -> None:
    """Write an RGB array to dashboard/assets/textures/<name> as a progressive JPEG."""
    OUT.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(OUT / name, quality=86, optimize=True, progressive=True)
    print("wrote", OUT / name)


def carrara(size: int = 1024) -> None:
    """White Carrara marble: soft grey drifts with flowing veins (the walls and panels)."""
    rng = np.random.default_rng(1924)
    cloud = noise(size, 1.9, rng)
    grain = noise(size, 0.6, rng)
    band = veins(size, rng, periods=(1, 1), warp=1.1, sharp=3, beta=2.8)       # broad soft grey drifts
    main = veins(size, rng, periods=(2, 1), warp=1.3, sharp=22, beta=2.5)      # the flowing veins
    fine = veins(size, rng, periods=(3, -1), warp=1.8, sharp=55, beta=2.2) * 0.6
    hair = veins(size, rng, periods=(5, 2), warp=2.4, sharp=110, beta=2.0) * 0.4
    rgb = mix((244, 243, 240), (228, 228, 226), cloud * 0.8)
    rgb = mix(rgb, (214, 215, 216), band * 0.55)
    rgb = mix(rgb, (138, 141, 148), np.clip(main * (0.45 + 0.55 * cloud), 0, 1) * 0.7)
    rgb = mix(rgb, (168, 171, 177), np.clip(fine + hair, 0, 1) * 0.55)
    rgb += (grain[..., None] - 0.5) * 6
    save(rgb, "marble.jpg")


def nero(size: int = 768) -> None:
    """Nero Marquina: black marble with white veins."""
    rng = np.random.default_rng(1931)
    cloud = noise(size, 1.8, rng)
    main = veins(size, rng, periods=(2, -1), warp=1.4, sharp=30, beta=2.5)
    fine = veins(size, rng, periods=(3, 1), warp=2.0, sharp=80, beta=2.2) * 0.6
    rgb = mix((22, 24, 28), (36, 38, 43), cloud)
    rgb = mix(rgb, (214, 214, 210), np.clip(main * (0.4 + 0.6 * cloud), 0, 1) * 0.85)
    rgb = mix(rgb, (150, 150, 148), np.clip(fine, 0, 1) * 0.5)
    save(rgb, "marble-dark.jpg")


def bronze(size: int = 768) -> None:
    """Cast bronze with brushed grain and patina (the sidebar plaque)."""
    rng = np.random.default_rng(1901)
    patina = noise(size, 2.0, rng)
    spots = noise(size, 1.2, rng)
    # Brushed grain: noise stretched along x by blurring each row (wraps, so it still tiles).
    streak = rng.normal(size=(size, size))
    kernel = np.ones(48) / 48
    streak = np.real(np.fft.ifft(np.fft.fft(streak, axis=1) * np.fft.fft(kernel, size), axis=1))
    streak = (streak - streak.min()) / (streak.max() - streak.min())
    rgb = mix((74, 56, 38), (50, 38, 27), patina)
    rgb = mix(rgb, (38, 30, 22), np.clip((spots - 0.55) * 3, 0, 1) * 0.7)
    rgb += (streak[..., None] - 0.5) * np.array([26, 20, 14])
    save(rgb, "bronze.jpg")


def granite(size: int = 512) -> None:
    """Grey granite with dark, light and warm specks."""
    rng = np.random.default_rng(1913)
    base = noise(size, 1.4, rng)
    rgb = mix((148, 150, 154), (122, 124, 129), base)
    for color, share, beta in (((40, 40, 44), 0.20, 0.25), ((214, 212, 206), 0.18, 0.3), ((176, 160, 150), 0.10, 0.4)):
        speck = noise(size, beta, rng)
        rgb = mix(rgb, color, (speck > np.quantile(speck, 1 - share)).astype(float) * 0.85)
    save(rgb, "granite.jpg")


if __name__ == "__main__":
    carrara()
    nero()
    bronze()
    granite()
