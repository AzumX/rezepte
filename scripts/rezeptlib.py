"""Gemeinsame Hilfsfunktionen: Rezept-Markdown lesen/schreiben, Zutaten parsen, Kategorien."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
REZEPTE = ROOT / "rezepte"
BILDER = ROOT / "bilder"

# Feste Kategorie-Werte. Die Web-App zeigt diese als Filter.
KATEGORIEN = {
    "gang": ["Frühstück", "Vorspeise", "Suppe", "Salat", "Hauptgericht", "Beilage",
             "Soße & Dip", "Snack", "Dessert", "Kuchen & Gebäck", "Brot & Brötchen", "Getränk"],
    "kueche": ["Deutsch", "Italienisch", "Mediterran", "Asiatisch", "Indisch", "Orientalisch",
               "Mexikanisch", "Amerikanisch", "International"],
    "ernaehrung": ["vegetarisch", "vegan", "glutenfrei", "laktosefrei", "low carb", "high protein"],
    "aufwand": ["schnell", "mittel", "aufwendig"],
    "saison": ["Frühling", "Sommer", "Herbst", "Winter", "Weihnachten", "ganzjährig"],
    "hauptzutat": ["Fleisch", "Geflügel", "Fisch & Meeresfrüchte", "Pasta", "Reis", "Kartoffeln",
                   "Gemüse", "Hülsenfrüchte", "Eier", "Käse", "Tofu", "Obst", "Schokolade"],
    "geraet": ["Backofen", "Airfryer", "Thermomix", "Slow Cooker", "Grill", "One Pot", "Ohne Kochen"],
}

LISTEN_FELDER = {"ernaehrung", "saison", "geraet", "tags", "bilder"}


def slugify(text: str) -> str:
    text = text.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:70] or "rezept"


def aufwand_aus_zeit(minuten: int | None) -> str | None:
    if not minuten:
        return None
    if minuten <= 30:
        return "schnell"
    if minuten <= 60:
        return "mittel"
    return "aufwendig"


# ---------------------------------------------------------------- Markdown
def lese_rezept(pfad: Path) -> tuple[dict, str]:
    text = pfad.read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if not m:
        return {}, text
    return yaml.safe_load(m.group(1)) or {}, m.group(2)


def schreibe_rezept(pfad: Path, meta: dict, zutaten: list, schritte: list[str], notizen: str = "") -> None:
    """zutaten: Liste von Strings oder ("## Gruppe", None)-Überschriften als '# Gruppe'-String."""
    reihenfolge = ["title", "gang", "kueche", "ernaehrung", "aufwand", "saison", "hauptzutat",
                   "geraet", "tags", "portionen", "portionen_einheit", "zeit_vorbereitung",
                   "zeit_gesamt", "quelle", "quelle_typ", "bilder", "screenshots", "hinzugefuegt", "pruefen",
                   "pruefen_grund"]
    sortiert = {k: meta[k] for k in reihenfolge if k in meta and meta[k] not in (None, "", [])}
    for k, v in meta.items():
        if k not in sortiert and v not in (None, "", []):
            sortiert[k] = v
    fm = yaml.safe_dump(sortiert, allow_unicode=True, sort_keys=False, width=1000).strip()
    teile = [f"---\n{fm}\n---\n", f"# {meta.get('title', 'Rezept')}\n"]
    teile.append("## Zutaten\n")
    for z in zutaten:
        if z.startswith("#"):
            teile.append(f"\n### {z.lstrip('# ').strip()}\n")
        else:
            teile.append(f"- {z}")
    teile.append("\n## Zubereitung\n")
    for i, s in enumerate(schritte, 1):
        teile.append(f"{i}. {s}")
    if notizen.strip():
        teile.append("\n## Notizen\n")
        teile.append(notizen.strip())
    if meta.get("bilder"):
        teile.append("\n## Original\n")
        teile.extend(f"![]({b})" for b in meta["bilder"])
    pfad.write_text("\n".join(teile).rstrip() + "\n", encoding="utf-8")


def parse_body(body: str) -> dict:
    """Zerlegt den Markdown-Body in Zutaten (mit Gruppen), Schritte und Notizen."""
    abschnitt = None
    gruppe = None
    zutaten, schritte, notizen = [], [], []
    for zeile in body.splitlines():
        s = zeile.strip()
        if s.startswith("## "):
            titel = s[3:].strip().lower()
            abschnitt = ("zutaten" if titel.startswith("zutat") else
                         "schritte" if titel.startswith(("zubereitung", "anleitung", "schritte")) else
                         "original" if titel.startswith(("original", "screenshot", "quelle")) else
                         "notizen")
            gruppe = None
            continue
        if abschnitt == "zutaten":
            if s.startswith("### "):
                gruppe = s[4:].strip()
            elif re.match(r"^[-*]\s+", s):
                z = parse_zutat(re.sub(r"^[-*]\s+", "", s))
                z["gruppe"] = gruppe
                zutaten.append(z)
        elif abschnitt == "schritte":
            m = re.match(r"^(\d+[.)]|[-*])\s+(.*)", s)
            if m:
                schritte.append(m.group(2))
            elif s and schritte:
                schritte[-1] += " " + s
        elif abschnitt == "notizen" and s:
            notizen.append(s)
    return {"zutaten": zutaten, "schritte": schritte, "notizen": "\n".join(notizen)}


# ---------------------------------------------------------------- Zutaten
BRUECHE = {"½": 0.5, "⅓": 1 / 3, "⅔": 2 / 3, "¼": 0.25, "¾": 0.75, "⅛": 0.125}
EINHEITEN = [
    "kg", "g", "mg", "l", "ml", "cl", "dl", "EL", "TL", "Msp.", "Msp", "Prise", "Prisen", "Tasse", "Tassen",
    "Becher", "Dose", "Dosen", "Pck.", "Pck", "Päckchen", "Packung", "Packungen", "Bund", "Zehe", "Zehen",
    "Scheibe", "Scheiben", "Stück", "Stk.", "Stk", "Handvoll", "Glas", "Gläser", "Würfel", "Zweig", "Zweige",
    "Stange", "Stangen", "Stängel", "Stiel", "Stiele", "St.", "Blatt", "Blätter", "Tropfen", "Schuss", "Spritzer", "Knolle", "Knollen", "Kopf",
    "Köpfe", "Tafel", "Tafeln", "Beutel", "cm", "Tüte", "Liter", "Gramm", "Kilo",
]
_einheit_re = "|".join(re.escape(e) for e in sorted(EINHEITEN, key=len, reverse=True))
_zahl = r"\d+\s+\d+/\d+|\d+\s*[½⅓⅔¼¾⅛]|\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?|[½⅓⅔¼¾⅛]|\d+\s*[½⅓⅔¼¾⅛]"
ZUTAT_RE = re.compile(
    rf"^(?P<menge>{_zahl})(?:\s*(?:-|–|bis)\s*(?P<bis>{_zahl}))?\s*(?P<einheit>(?:{_einheit_re})(?![a-zäöüß]))?\.?\s*(?P<name>.*)$",
    re.I,
)


def zahl(s: str | None) -> float | None:
    if not s:
        return None
    s = s.strip().replace(",", ".")
    m = re.match(r"^(\d+)\s*([½⅓⅔¼¾⅛])$", s)
    if m:
        return int(m.group(1)) + BRUECHE[m.group(2)]
    if s in BRUECHE:
        return BRUECHE[s]
    m = re.match(r"^(\d+)\s+(\d+)/(\d+)$", s)
    if m:
        return int(m.group(1)) + int(m.group(2)) / int(m.group(3))
    if "/" in s:
        a, b = s.split("/")
        return float(a) / float(b) if float(b) else None
    return float(s)


def parse_zutat(text: str) -> dict:
    text = text.strip()
    m = ZUTAT_RE.match(text)
    if not m:
        return {"text": text, "menge": None, "bis": None, "einheit": None, "name": text}
    einheit = m.group("einheit")
    if einheit:
        for e in EINHEITEN:
            if e.lower() == einheit.lower():
                einheit = e
                break
    return {
        "text": text,
        "menge": zahl(m.group("menge")),
        "bis": zahl(m.group("bis")),
        "einheit": einheit,
        "name": m.group("name").strip() or text,
    }
