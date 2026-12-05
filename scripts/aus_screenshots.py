"""Legt Rezepte aus einer YAML-Liste (von Claude aus Screenshots abgeschrieben) an.

Aufruf: python scripts/aus_screenshots.py <rezepte.yaml> <screenshot-ordner>
Jeder Eintrag: title, bilder (Dateinamen der Screenshots), Kategorien, zutaten, schritte, …
Screenshots werden verkleinert nach bilder/<slug>/1.jpg, 2.jpg … kopiert.
Bereits verarbeitete Screenshots (Feld `screenshots` in bestehenden Rezepten) werden übersprungen.
"""
import datetime as dt
import sys
from pathlib import Path

import yaml
from PIL import Image

from rezeptlib import BILDER, REZEPTE, lese_rezept, schreibe_rezept, slugify

MAX_BREITE = 900


def schon_verarbeitet():
    fertig = set()
    for p in REZEPTE.glob("*.md"):
        meta, _ = lese_rezept(p)
        fertig.update(meta.get("screenshots") or [])
    ohne = REZEPTE.parent / "daten" / "ohne-rezept.yaml"
    if ohne.exists():
        for e in yaml.safe_load(ohne.read_text(encoding="utf-8")) or []:
            fertig.update(e.get("screenshots") or [])
    return fertig


def main(spec_datei, quelle):
    quelle = Path(quelle)
    fertig = schon_verarbeitet()
    for r in yaml.safe_load(Path(spec_datei).read_text(encoding="utf-8")):
        shots = r.pop("bilder")
        if fertig.intersection(shots):
            print("übersprungen (schon da):", r["title"])
            continue
        slug = slugify(r["title"])
        doppelt_ok = r.pop("doppelt_ok", False)
        if (REZEPTE / f"{slug}.md").exists() and not doppelt_ok:
            print(f"WARNUNG: '{r['title']}' gibt es schon ({slug}.md) – übersprungen. "
                  "Als Duplikat in daten/ohne-rezept.yaml eintragen oder 'doppelt_ok: true' setzen.")
            continue
        pfad, n = REZEPTE / f"{slug}.md", 2
        while pfad.exists():
            pfad, n = REZEPTE / f"{slug}-{n}.md", n + 1
        slug = pfad.stem
        ziel = BILDER / slug
        ziel.mkdir(parents=True, exist_ok=True)
        bilder = []
        for i, name in enumerate(shots, 1):
            im = Image.open(quelle / name).convert("RGB")
            if im.width > MAX_BREITE:
                im = im.resize((MAX_BREITE, round(im.height * MAX_BREITE / im.width)), Image.LANCZOS)
            im.save(ziel / f"{i}.jpg", quality=72, optimize=True, progressive=True)
            bilder.append(f"../bilder/{slug}/{i}.jpg")
        zutaten = r.pop("zutaten", [])
        schritte = r.pop("schritte", [])
        notizen = r.pop("notizen", "")
        meta = {**r, "bilder": bilder, "screenshots": shots,
                "hinzugefuegt": r.get("hinzugefuegt") or dt.date.today().isoformat()}
        schreibe_rezept(pfad, meta, zutaten, schritte, notizen)
        print("angelegt:", pfad.name)


if __name__ == "__main__":
    main(*sys.argv[1:3])
