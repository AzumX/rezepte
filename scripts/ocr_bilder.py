"""Lädt die Bilder aus einem Issue-Text herunter und liest ihren Text per Texterkennung (Tesseract).

Aufruf: python scripts/ocr_bilder.py <zielordner>   (Issue-Text kommt über die Umgebungsvariable BODY)
Legt die Bilder als bild-1.jpg, bild-2.jpg … und den erkannten Text als text.txt im Zielordner ab.
Gedacht für Screenshots einer Instagram-Beschreibung, die sich in der App nicht kopieren lässt.
"""
from __future__ import annotations

import io
import os
import re
import subprocess
import sys
from pathlib import Path

import requests
from PIL import Image, ImageOps

BILD_RE = re.compile(r"https://(?:github\.com/user-attachments/assets/[\w-]+|"
                     r"user-images\.githubusercontent\.com/[\w./-]+|private-user-images\.githubusercontent\.com/[^\s\")]+)")


def bild_urls(body: str) -> list[str]:
    gesehen = []
    for u in BILD_RE.findall(body or ""):
        if u not in gesehen:
            gesehen.append(u)
    return gesehen


def lade(url: str) -> Image.Image:
    headers = {}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"token {os.environ['GH_TOKEN']}"
    r = requests.get(url, headers=headers, timeout=60)
    if r.status_code in (401, 403, 404) and headers:
        r = requests.get(url, timeout=60)  # öffentliche Repos: ohne Token
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content))


def fuer_ocr(img: Image.Image) -> Image.Image:
    """Graustufen, dunklen Modus umkehren (Tesseract mag dunkle Schrift auf hell), klein → größer."""
    g = ImageOps.grayscale(img)
    if sum(g.resize((50, 50)).getdata()) / 2500 < 110:
        g = ImageOps.invert(g)
    if g.width < 1400:
        f = 1400 / g.width
        g = g.resize((int(g.width * f), int(g.height * f)), Image.LANCZOS)
    return g


def ocr(img: Image.Image) -> str:
    puffer = io.BytesIO()
    fuer_ocr(img).save(puffer, format="PNG")
    r = subprocess.run(["tesseract", "stdin", "stdout", "-l", "deu+eng", "--psm", "4"],
                       input=puffer.getvalue(), capture_output=True, check=True)
    return r.stdout.decode("utf-8", "replace")


def main() -> None:
    ziel = Path(sys.argv[1])
    ziel.mkdir(parents=True, exist_ok=True)
    texte = []
    for i, url in enumerate(bild_urls(os.environ.get("BODY", "")), 1):
        try:
            img = lade(url)
        except (requests.RequestException, OSError) as e:
            print(f"Bild {i} nicht ladbar: {e}", file=sys.stderr)
            continue
        img.convert("RGB").save(ziel / f"bild-{i}.jpg", quality=85)
        texte.append(ocr(img))
    text = "\n".join(texte).strip()
    (ziel / "text.txt").write_text(text, encoding="utf-8")
    print(f"{len(texte)} Bild(er), {len(text)} Zeichen erkannt", file=sys.stderr)
    print(text)


if __name__ == "__main__":
    main()
