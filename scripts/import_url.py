"""Importiert ein Rezept von einer URL (schema.org/Recipe JSON-LD) als rezepte/<slug>.md.

Aufruf: python scripts/import_url.py <URL> [zusätzliche Notiz]
Gibt den Pfad der neuen Datei aus. Exit-Code 2, wenn kein Rezept gefunden wurde
(dann wird trotzdem eine Platzhalter-Datei mit pruefen: true angelegt).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from rezeptlib import BILDER, REZEPTE, aufwand_aus_zeit, schreibe_rezept, slugify

UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Mobile Safari/537.36"


def finde_recipe(daten):
    if isinstance(daten, list):
        for d in daten:
            r = finde_recipe(d)
            if r:
                return r
    elif isinstance(daten, dict):
        typ = daten.get("@type")
        if typ == "Recipe" or (isinstance(typ, list) and "Recipe" in typ):
            return daten
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in daten:
                r = finde_recipe(daten[key])
                if r:
                    return r
    return None


def iso_minuten(s):
    if not s or not isinstance(s, str):
        return None
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?", s)
    if not m:
        return None
    d, h, mi = (int(x or 0) for x in m.groups())
    return d * 1440 + h * 60 + mi or None


def text(x):
    return re.sub(r"\s+", " ", html.unescape(BeautifulSoup(str(x), "html.parser").get_text(" "))).strip()


def schritte_aus(instr):
    out = []
    if isinstance(instr, str):
        teile = [t for t in re.split(r"\n+|(?<=\.)\s+(?=\d+\.\s)", text(instr)) if t.strip()]
        return [re.sub(r"^\d+[.)]\s*", "", t).strip() for t in teile]
    for i in instr or []:
        if isinstance(i, str):
            out.append(text(i))
        elif isinstance(i, dict):
            if i.get("@type") == "HowToSection":
                out.extend(schritte_aus(i.get("itemListElement")))
            else:
                out.append(text(i.get("text") or i.get("name") or ""))
    return [s for s in out if s]


def portionen_aus(y):
    if isinstance(y, list):
        y = next((v for v in y if re.search(r"\d", str(v))), y[0] if y else None)
    m = re.search(r"\d+", str(y or ""))
    return int(m.group()) if m else None


def bild_url(img):
    if isinstance(img, list):
        img = img[0] if img else None
    if isinstance(img, dict):
        img = img.get("url")
    return img if isinstance(img, str) else None


WOERTER = {
    "gang": {
        "Frühstück": ["frühstück", "porridge", "overnight oats", "pancake", "pfannkuchen", "müsli", "granola"],
        "Suppe": ["suppe", "eintopf", "brühe", "chili con carne"],
        "Salat": ["salat", "bowl"],
        "Dessert": ["dessert", "nachtisch", "pudding", "mousse", "tiramisu", "eis ", "creme"],
        "Kuchen & Gebäck": ["kuchen", "torte", "muffin", "plätzchen", "kekse", "cookies", "brownie", "gebäck", "waffel"],
        "Brot & Brötchen": ["brot", "brötchen", "baguette", "focaccia"],
        "Soße & Dip": ["soße", "sauce", "dip", "pesto", "dressing", "hummus"],
        "Getränk": ["smoothie", "cocktail", "limonade", "getränk", "drink", "latte"],
        "Snack": ["snack", "fingerfood", "riegel"],
    },
    "kueche": {
        "Italienisch": ["pasta", "risotto", "pizza", "lasagne", "gnocchi", "italienisch", "carbonara", "bolognese"],
        "Asiatisch": ["asiatisch", "curry", "wok", "soja", "teriyaki", "ramen", "sushi", "thai", "kimchi", "gochujang"],
        "Indisch": ["indisch", "dal", "masala", "tikka", "naan"],
        "Orientalisch": ["orientalisch", "couscous", "falafel", "shakshuka", "hummus", "bulgur"],
        "Mexikanisch": ["mexikanisch", "taco", "burrito", "enchilada", "quesadilla", "tortilla"],
        "Mediterran": ["mediterran", "feta", "griechisch", "gyros"],
        "Amerikanisch": ["burger", "bbq", "pulled", "amerikanisch", "cheesecake"],
        "Deutsch": ["schnitzel", "spätzle", "knödel", "rouladen", "gulasch", "kartoffelsalat", "maultaschen"],
    },
    "hauptzutat": {
        "Pasta": ["pasta", "nudel", "spaghetti", "penne", "lasagne", "gnocchi", "tortellini"],
        "Reis": ["reis", "risotto"],
        "Kartoffeln": ["kartoffel"],
        "Geflügel": ["hähnchen", "huhn", "hühnchen", "pute", "chicken"],
        "Fisch & Meeresfrüchte": ["lachs", "fisch", "thunfisch", "garnelen", "shrimps", "kabeljau"],
        "Fleisch": ["rind", "schwein", "hack", "steak", "speck", "lamm", "wurst"],
        "Hülsenfrüchte": ["linsen", "kichererbsen", "bohnen"],
        "Tofu": ["tofu", "tempeh"],
        "Eier": ["ei ", "eier", "omelett", "frittata"],
    },
    "geraet": {
        "Airfryer": ["airfryer", "heißluftfritteuse", "air fryer"],
        "Thermomix": ["thermomix"],
        "One Pot": ["one pot", "onepot"],
    },
}
FLEISCH = ["fleisch", "hähnchen", "huhn", "rind", "schwein", "hack", "speck", "schinken", "wurst", "salami",
           "lachs", "fisch", "thunfisch", "garnelen", "pute", "lamm", "bacon", "chorizo", "sardellen", "guanciale", "pancetta", "prosciutto",
           "hähnchen", "ente", "gans", "kalb", "garnele", "muschel", "tintenfisch", "gelatine"]
TIERISCH = FLEISCH + ["ei", "eier", "milch", "sahne", "butter", "käse", "joghurt", "quark", "honig",
                      "parmesan", "mozzarella", "feta", "schmand", "crème fraîche", "mascarpone"]


def kategorien_raten(titel, zutaten, extra):
    voll = f" {titel} {' '.join(zutaten)} {extra} ".lower()
    kopf = f" {titel} {extra} ".lower()
    meta = {}
    for kat, regeln in WOERTER.items():
        treffer = [w for w, ws in regeln.items() if any(x in (voll if kat in ("hauptzutat", "geraet") else kopf) for x in ws)]
        if treffer:
            meta[kat] = treffer if kat == "geraet" else treffer[0]
    meta.setdefault("gang", "Hauptgericht")
    meta.setdefault("kueche", "International")
    z = " ".join(zutaten).lower()
    ern = []
    if not any(re.search(rf"\b{re.escape(f)}", z) for f in FLEISCH):
        ern.append("vegetarisch")
        if not any(re.search(rf"\b{re.escape(f)}\b", z) for f in TIERISCH) and "vegan" in voll:
            ern.append("vegan")
    if "low carb" in voll:
        ern.append("low carb")
    if "protein" in voll:
        ern.append("high protein")
    meta["ernaehrung"] = ern
    return meta


def quelle_typ(url):
    host = urlparse(url).netloc.lower()
    for name in ("instagram", "tiktok", "facebook", "pinterest", "youtube"):
        if name in host:
            return name
    return "website"


def importiere(url, notiz=""):
    resp = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"}, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "html.parser")
    recipe = None
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            recipe = finde_recipe(json.loads(tag.string or tag.get_text() or "null"))
        except (json.JSONDecodeError, TypeError):
            continue
        if recipe:
            break

    heute = dt.date.today().isoformat()
    if not recipe:
        og = {m.get("property"): m.get("content") for m in soup.find_all("meta") if m.get("property")}
        titel = og.get("og:title") or (soup.title.string if soup.title else None) or "Neues Rezept"
        meta = {"title": text(titel), "quelle": url, "quelle_typ": quelle_typ(url), "hinzugefuegt": heute,
                "pruefen": True, "pruefen_grund": "Kein strukturiertes Rezept auf der Seite gefunden – bitte ergänzen."}
        beschr = og.get("og:description", "")
        pfad = REZEPTE / f"{slugify(meta['title'])}.md"
        schreibe_rezept(pfad, meta, [], [], (beschr + "\n\n" + notiz).strip())
        return pfad, False

    titel = text(recipe.get("name") or "Neues Rezept")
    zutaten = [text(z) for z in recipe.get("recipeIngredient") or recipe.get("ingredients") or []]
    schritte = schritte_aus(recipe.get("recipeInstructions"))
    extra = " ".join(str(recipe.get(k) or "") for k in ("recipeCategory", "recipeCuisine", "keywords"))
    meta = {"title": titel}
    meta.update(kategorien_raten(titel, zutaten, extra))
    gesamt = iso_minuten(recipe.get("totalTime")) or (
        (iso_minuten(recipe.get("prepTime")) or 0) + (iso_minuten(recipe.get("cookTime")) or 0)) or None
    meta["aufwand"] = aufwand_aus_zeit(gesamt)
    kw = recipe.get("keywords")
    if isinstance(kw, str):
        kw = [k.strip() for k in kw.split(",")]
    meta["tags"] = [k.lower() for k in (kw or []) if k and len(k) < 30][:8]
    meta["portionen"] = portionen_aus(recipe.get("recipeYield")) or 4
    meta["zeit_vorbereitung"] = iso_minuten(recipe.get("prepTime"))
    meta["zeit_gesamt"] = gesamt
    meta["quelle"] = url
    meta["quelle_typ"] = quelle_typ(url)
    meta["hinzugefuegt"] = heute
    meta["pruefen"] = True
    meta["pruefen_grund"] = "Automatisch importiert – Kategorien bitte kurz prüfen."

    slug = slugify(titel)
    pfad = REZEPTE / f"{slug}.md"
    n = 2
    while pfad.exists():
        pfad = REZEPTE / f"{slug}-{n}.md"
        n += 1
    slug = pfad.stem

    bild = bild_url(recipe.get("image"))
    if bild:
        try:
            r = requests.get(bild, headers={"User-Agent": UA}, timeout=30)
            r.raise_for_status()
            endung = ".png" if "png" in r.headers.get("content-type", "") else ".webp" if "webp" in r.headers.get("content-type", "") else ".jpg"
            (BILDER / slug).mkdir(parents=True, exist_ok=True)
            (BILDER / slug / f"titel{endung}").write_bytes(r.content)
            meta["bilder"] = [f"../bilder/{slug}/titel{endung}"]
        except requests.RequestException:
            pass

    schreibe_rezept(pfad, meta, zutaten, schritte, notiz)
    return pfad, True


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    pfad, ok = importiere(sys.argv[1].strip(), " ".join(sys.argv[2:]))
    print(pfad)
    sys.exit(0 if ok else 2)
