"""Importiert ein Rezept von einer URL als rezepte/<slug>.md.

Reihenfolge: 1. schema.org/Recipe als JSON-LD, 2. schema.org-Microdata (itemprop),
3. HTML-Heuristik: Überschrift „Zutaten“ + folgende Liste, Überschrift „Zubereitung“ +
folgende Liste/Absätze (für Magazin-Artikel wie familie.de ohne Rezept-Markup).

Aufruf: python scripts/import_url.py <URL> [zusätzliche Notiz]
Gibt den Pfad der neuen Datei aus. Exit-Code 2, wenn kein Rezept gefunden wurde
(dann wird trotzdem eine Platzhalter-Datei mit pruefen: true angelegt).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from beitragstext import IG_RE, hashtags, instagram_beitrag, portionen_aus_text, rezept_aus_text, titel_aus_text
from rezeptlib import BILDER, REZEPTE, aufwand_aus_zeit, lese_rezept, parse_body, schreibe_rezept, slugify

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


# ---------------------------------------------------------------- Fallbacks ohne JSON-LD
# Überschriften werden nur bis 90 Zeichen betrachtet; das Stichwort darf irgendwo stehen
# („Diese Zutaten braucht ihr für etwa zwei bis drei Bleche:“).
ZUTATEN_RE = re.compile(r"\b(zutaten|ingredients|das brauchst du|das braucht ihr|das brauchen sie|einkaufsliste|du brauchst|ihr braucht)\b", re.I)
SCHRITTE_RE = re.compile(r"\b(zubereitung|so geht'?s|so wird'?s gemacht|so wird.{0,30}gemacht|so gelingt|so backt|so backen|"
                         r"so macht|so kocht|so funktioniert|bereitet|zubereiten|anleitung|instructions|directions|schritt für schritt|und so geht)", re.I)
UEBERSCHRIFTEN = ["h1", "h2", "h3", "h4", "h5", "h6"]
# Nur ganze Wörter: „teilen“ steckt z. B. auch in „verteilen“ oder „in 3 Portionen teilen“.
LAERM = re.compile(r"\b(anzeige|newsletter|werbung|cookies?|weiterlesen|mehr zum thema|auch lecker|"
                   r"das könnte (dich|euch|sie) auch|bildquelle|jetzt (teilen|merken|pinnen))\b|©", re.I)


ZAHLWOERTER = {"ein": "1", "eine": "1", "einen": "1", "zwei": "2", "drei": "3", "vier": "4", "fünf": "5",
               "sechs": "6", "acht": "8", "zehn": "10", "zwölf": "12"}


def microdata_recipe(soup):
    """schema.org/Recipe als Microdata (itemprop=...)."""
    zutaten = [text(t) for t in soup.select('[itemprop="recipeIngredient"], [itemprop="ingredients"]')]
    if not zutaten:
        return None
    schritte = []
    for t in soup.select('[itemprop="recipeInstructions"]'):
        lis = t.find_all("li")
        schritte += [text(li) for li in lis] if lis else [text(t)]
    name = soup.select_one('[itemtype*="Recipe"] [itemprop="name"]')
    yld = soup.select_one('[itemprop="recipeYield"]')
    zeit = {k: (soup.select_one(f'[itemprop="{k}"]') or {}).get("content") or (soup.select_one(f'[itemprop="{k}"]') or {}).get("datetime")
            for k in ("prepTime", "cookTime", "totalTime")}
    return {"name": text(name) if name else None, "recipeIngredient": zutaten,
            "recipeInstructions": [s for s in schritte if s],
            "recipeYield": (yld.get("content") or text(yld)) if yld else None, **zeit}


def _ist_ueberschrift(el):
    """Echte Überschrift oder ein kurzer, fett gedruckter Absatz, der wie eine aussieht."""
    if el.name in UEBERSCHRIFTEN:
        return True
    if el.name in ("p", "div") and len(el.get_text(strip=True)) < 60:
        kinder = [c for c in el.children if getattr(c, "name", None) or str(c).strip()]
        return len(kinder) == 1 and getattr(kinder[0], "name", None) in ("strong", "b")
    return False


def _rang(el):
    return int(el.name[1]) if el.name in UEBERSCHRIFTEN else 7


def _abschnitt(start, stop_re, zutaten_modus):
    """Sammelt nach einer Überschrift Listenpunkte (bei der Zubereitung ersatzweise Absätze),
    bis zur nächsten gleich- oder höherrangigen Überschrift oder einer, die stop_re trifft."""
    items, absaetze, rang = [], [], _rang(start)
    for el in start.find_all_next():
        if el.find_parent(["nav", "header", "footer", "aside"]):
            continue
        if _ist_ueberschrift(el):
            t = text(el).rstrip(":")
            if stop_re.search(t) or (el.name in UEBERSCHRIFTEN and _rang(el) <= rang):
                break
            if zutaten_modus and t and len(t) < 60:
                items.append("# " + t)  # Untergruppe, z. B. „Für den Teig“
            continue
        if el.name == "li" and not el.find_parent("li"):
            t = text(el)
            if t and len(t) < 600 and not LAERM.search(t):
                items.append(t)
        elif el.name == "tr" and zutaten_modus:
            t = text(el)
            if t and len(t) < 200:
                items.append(t)
        elif el.name == "p" and not zutaten_modus and not el.find_parent("li"):
            if any(not i.startswith("# ") for i in items):
                break  # Liste ist zu Ende, danach folgt Fließtext des Artikels
            t = text(el)
            if len(t) > 25 and not LAERM.search(t):
                absaetze.append(t)
    while items and items[-1].startswith("# "):
        items.pop()
    while items and items[0].startswith("# ") and zutaten_modus and len(items) > 1 and items[1].startswith("# "):
        items.pop(0)
    if not zutaten_modus and not any(not i.startswith("# ") for i in items):
        return absaetze
    return [i for i in items if zutaten_modus or not i.startswith("# ")]


def html_heuristik(soup):
    """Rezept aus normalem Artikel-HTML: Überschrift „Zutaten“ / „Zubereitung“ + Listen."""
    for t in soup(["script", "style", "noscript", "template", "svg", "form"]):
        t.decompose()
    haupt = soup.find("article") or soup.find("main") or soup.body or soup
    kandidaten = [el for el in haupt.find_all(UEBERSCHRIFTEN + ["p", "div"])
                  if _ist_ueberschrift(el) and len(text(el)) <= 90 and not el.find_parent(["nav", "aside"])]
    zutaten, schritte = [], []
    for el in kandidaten:
        t = text(el).rstrip(":")
        if not zutaten and ZUTATEN_RE.search(t):
            zutaten = _abschnitt(el, SCHRITTE_RE, True)
        elif not schritte and SCHRITTE_RE.search(t):
            schritte = _abschnitt(el, ZUTATEN_RE, False)
    if len([z for z in zutaten if not z.startswith("#")]) < 2:
        return None
    h1 = haupt.find("h1") or soup.find("h1")
    yld = None
    for el in kandidaten:
        if ZUTATEN_RE.search(text(el)):
            t = text(el).lower()
            for wort, zahl in ZAHLWOERTER.items():
                t = re.sub(rf"\b{wort}\b", zahl, t)
            m = re.search(r"(?:für|ca\.?|etwa)\s*(?:ca\.?|etwa)?\s*(\d+)", t)
            yld = m.group(1) if m else None
            break
    return {"name": text(h1) if h1 else None, "recipeIngredient": zutaten,
            "recipeInstructions": schritte, "recipeYield": yld, "_heuristik": True}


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


def leerer_platzhalter(url):
    """Ein früher angelegter Platzhalter (gleiche Quelle, noch ohne Zutaten) wird beim erneuten Import ersetzt."""
    for f in REZEPTE.glob("*.md"):
        meta, body = lese_rezept(f)
        if saubere_url(str(meta.get("quelle") or "")) == url and not parse_body(body)["zutaten"]:
            return f
    return None


def saubere_url(url):
    """Bei Instagram Tracking-Parameter (?igsh=, ?dmpr=, ?utm_…) entfernen."""
    return url.split("?")[0] if IG_RE.search(url) else url


def recipe_aus_beitrag(beschreibung, account=None, bild=None):
    """Rezept-Dict aus Fließtext (Instagram-Beschreibung oder ins Formular kopierter Text) oder None."""
    zutaten, schritte = rezept_aus_text(beschreibung)
    if len([z for z in zutaten if not z.startswith("# ")]) < 2:
        return None
    return {"name": titel_aus_text(beschreibung, account), "recipeIngredient": zutaten,
            "recipeInstructions": schritte, "image": bild, "keywords": ", ".join(hashtags(beschreibung)),
            "recipeYield": portionen_aus_text(beschreibung),
            "_heuristik": True}


def lade_seite(url):
    """Rezept aus der Webseite: JSON-LD → Microdata → HTML-Heuristik. → (recipe | None, og-Tags, Seitentitel)."""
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
    if not recipe:
        recipe = microdata_recipe(soup)
    og = {m.get("property"): m.get("content") for m in soup.find_all("meta") if m.get("property")}
    seitentitel = soup.title.string if soup.title else None
    if not recipe:
        recipe = html_heuristik(soup)
        if recipe:
            recipe.setdefault("image", urljoin(url, og.get("og:image") or "") if og.get("og:image") else None)
            recipe["description"] = og.get("og:description")
    return recipe, og, seitentitel


def haenge_screenshots_an(pfad, meta, screenshots):
    """Angehängte Screenshots (z. B. der Instagram-Beschreibung) als Bilder zum Rezept legen."""
    if not screenshots:
        return
    ziel = BILDER / pfad.stem
    ziel.mkdir(parents=True, exist_ok=True)
    meta.setdefault("bilder", [])
    for i, quelle in enumerate(screenshots, 1):
        name = f"screenshot-{i}{Path(quelle).suffix or '.jpg'}"
        (ziel / name).write_bytes(Path(quelle).read_bytes())
        meta["bilder"].append(f"../bilder/{pfad.stem}/{name}")


def importiere(url, notiz="", screenshot_text="", screenshots=()):
    """screenshot_text: per Texterkennung gelesener Text angehängter Screenshots (scripts/ocr_bilder.py)."""
    url = saubere_url(url)
    typ = quelle_typ(url)
    account = bild = None
    if IG_RE.search(url):
        # Die normale Instagram-Seite ist für Server nur eine Login-Seite – gleich die Einbett-Ansicht nehmen.
        og, seitentitel, recipe = {}, None, None
        beitrag = instagram_beitrag(url, UA)
        if beitrag:
            account, beschreibung, bild = beitrag
            typ = f"Instagram @{account}" if account else "instagram"
            recipe = recipe_aus_beitrag(beschreibung, account, bild)
            og = {"og:title": titel_aus_text(beschreibung, account), "og:description": beschreibung}
    else:
        recipe, og, seitentitel = lade_seite(url)
    if not recipe and notiz.strip():
        # Plan B: Rezepttext, den man selbst ins Notiz-Feld kopiert hat (z. B. die Instagram-Beschreibung).
        recipe = recipe_aus_beitrag(notiz, account, bild)
        if recipe:
            og.setdefault("og:title", recipe["name"])
            notiz = ""
    if not recipe and screenshot_text.strip():
        # Plan C: Text aus angehängten Screenshots (Instagram lässt die Beschreibung am Handy nicht kopieren).
        recipe = recipe_aus_beitrag(screenshot_text, account, bild)
        if recipe:
            recipe["_aus_screenshots"] = True

    heute = dt.date.today().isoformat()
    if not recipe:
        titel = og.get("og:title") or seitentitel or "Neues Rezept"
        if IG_RE.search(url) and (not og.get("og:title") or text(titel).lower() == "instagram"):
            titel = f"Instagram-Beitrag von @{account}" if account else "Instagram-Rezept"
        grund = ("Instagram-Beschreibung nicht lesbar – Rezepttext beim Import ins Notiz-Feld kopieren "
                 "oder hier ergänzen." if IG_RE.search(url) and not og.get("og:description")
                 else "Kein strukturiertes Rezept auf der Seite gefunden – bitte ergänzen.")
        meta = {"title": text(titel), "quelle": url, "quelle_typ": typ, "hinzugefuegt": heute,
                "pruefen": True, "pruefen_grund": grund}
        beschr = og.get("og:description", "")
        platzhalter = leerer_platzhalter(url)
        pfad = platzhalter or REZEPTE / f"{slugify(meta['title'])}.md"
        n = 2
        while pfad.exists() and pfad != platzhalter:  # nie ein echtes Rezept überschreiben
            pfad = REZEPTE / f"{slugify(meta['title'])}-{n}.md"
            n += 1
        if screenshot_text.strip():
            meta["pruefen_grund"] = "Aus den Screenshots ließ sich keine Zutatenliste lesen – erkannter Text steht unter Notizen."
            beschr = (beschr + "\n\nErkannter Text:\n" + screenshot_text.strip()).strip()
        haenge_screenshots_an(pfad, meta, screenshots)
        schreibe_rezept(pfad, meta, [], [], (beschr + "\n\n" + notiz).strip())
        return pfad, False

    titel = text(recipe.get("name") or og.get("og:title") or "Neues Rezept")
    zutaten = [z if str(z).startswith("# ") else text(z) for z in recipe.get("recipeIngredient") or recipe.get("ingredients") or []]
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
    meta["quelle_typ"] = typ
    meta["hinzugefuegt"] = heute
    meta["pruefen"] = True
    meta["pruefen_grund"] = "Automatisch importiert – Kategorien bitte kurz prüfen."
    if recipe.get("_heuristik"):
        meta["pruefen_grund"] = ("Ohne Rezept-Markup aus dem Seitentext gelesen – Zutaten, Schritte, "
                                 "Portionen und Kategorien bitte prüfen.")
        if recipe.get("_aus_screenshots"):
            meta["pruefen_grund"] = ("Per Texterkennung aus Screenshots gelesen – bitte mit den Bildern vergleichen "
                                     "(Mengen, Tippfehler, Portionen).")
        if not schritte:
            meta["pruefen_grund"] += " Zubereitung fehlt."

    slug = slugify(titel)
    platzhalter = leerer_platzhalter(url)
    pfad = platzhalter or REZEPTE / f"{slug}.md"
    n = 2
    while pfad.exists() and pfad != platzhalter:
        pfad = REZEPTE / f"{slug}-{n}.md"
        n += 1
    slug = pfad.stem

    bild = bild_url(recipe.get("image"))
    if bild:
        bild = urljoin(url, bild)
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

    haenge_screenshots_an(pfad, meta, screenshots)
    schreibe_rezept(pfad, meta, zutaten, schritte, notiz)
    return pfad, True


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    # Optional: Ordner mit Screenshots (bild-1.jpg …) und deren erkanntem Text (text.txt) aus ocr_bilder.py
    ordner = Path(os.environ["SCREENSHOT_ORDNER"]) if os.environ.get("SCREENSHOT_ORDNER") else None
    shots, ocr_text = [], ""
    if ordner and ordner.is_dir():
        shots = sorted(ordner.glob("bild-*.jpg"), key=lambda f: int(re.sub(r"\D", "", f.stem) or 0))
        if (ordner / "text.txt").exists():
            ocr_text = (ordner / "text.txt").read_text(encoding="utf-8")
    pfad, ok = importiere(sys.argv[1].strip(), " ".join(sys.argv[2:]), ocr_text, shots)
    print(pfad)
    sys.exit(0 if ok else 2)
