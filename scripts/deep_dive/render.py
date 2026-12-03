"""Render the deck to PNGs with LibreOffice (Windows install) and pypdfium2, for checking: screenshots/deck/render/slide-NN.png.

    python -m scripts.deep_dive.render [deck.pptx]

LibreOffice substitutes nothing here: Cambria and Franklin Gothic are installed with Office on this machine.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOFFICE = Path(r"C:\Program Files\LibreOffice\program\soffice.exe")
OUT = ROOT / "screenshots" / "deck" / "render"


def render(deck: Path, scale: float = 1.0) -> list[Path]:
    """Convert to PDF, then each page to a PNG; returns the PNGs."""
    import pypdfium2 as pdfium
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("slide-*.png"):
        old.unlink()
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp, "profile").as_uri()
        subprocess.run([str(SOFFICE), f"-env:UserInstallation={profile}", "--headless", "--convert-to", "pdf", "--outdir", tmp, str(deck)],
                       check=True, capture_output=True, timeout=600)
        pdf = pdfium.PdfDocument(str(Path(tmp, deck.with_suffix(".pdf").name)))
        out = []
        for i, page in enumerate(pdf, 1):
            img = page.render(scale=scale * 1.5).to_pil()
            path = OUT / f"slide-{i:02d}.png"
            img.save(path)
            out.append(path)
        pdf.close()
    return out


if __name__ == "__main__":
    deck = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "ChallengeX - Technical Deep Dive.pptx"
    for p in render(deck):
        print(p)
