"""Rezepte aus Social-Media-Beiträgen: Instagram-Beschreibung holen und Zutaten/Schritte aus Fließtext lesen.

Instagram zeigt Servern ohne Login nur eine Anmeldeseite (Titel „Instagram“, kein Text).
Versucht wird die offizielle Einbett-Ansicht /p/<code>/embed/captioned/. Von GitHub-Servern aus
liefert Instagram dort aktuell (Dez. 2026) aber nur eine Fehlerseite – der verlässliche Weg ist,
die Beschreibung ins Notiz-Feld des Formulars zu kopieren; rezept_aus_text() liest sie dann.
"""
from __future__ import annotations

import html
import re

import requests
from bs4 import BeautifulSoup

IG_RE = re.compile(r"instagram\.com/(?:[\w.]+/)?(?:p|reels?|tv)/([\w-]+)")

ZUTATEN_KOPF = re.compile(r"\b(zutaten|ingredients|das brauchst du|das braucht ihr|du brauchst|ihr braucht|einkaufsliste)\b", re.I)
SCHRITTE_KOPF = re.compile(r"\b(zubereitung|so geht'?s|so wird'?s gemacht|so gelingt|anleitung|instructions|"
                           r"directions|method|bereitet|zubereiten|und so geht)\b", re.I)
# Aufzählungszeichen und Emojis am Zeilenanfang („- “, „• “, „✅ “, „👉 “ …)
AUFZAEHLUNG = re.compile(r"^(?:[\s\-–—•·*▪▫◾◽▶►➡→✓✔☑]|[\U0001F000-\U0001FAFF☀-➿⭐️‍⃣])+")
EMOJI = re.compile(r"[\U0001F000-\U0001FAFF☀-➿⭐️‍⃣]+")
MENGE = re.compile(r"^(\d|½|¼|¾|⅓|⅔|⅛|ein\b|eine\b|einen\b|etwas\b|prise\b|1/2|handvoll\b|n\.\s?b\.|nach belieben)", re.I)
SCHRITT_NR = re.compile(r"^(?:schritt\s*)?\d{1,2}\s*[.):]\s+|^\d️?⃣\s*", re.I)
HASHTAGS = re.compile(r"(?:^|\s)#[\w-]+")


def instagram_beitrag(url: str, ua: str) -> tuple[str | None, str, str | None] | None:
    """→ (account, beschreibung, bild_url) aus der öffentlichen Einbett-Ansicht, sonst None."""
    m = IG_RE.search(url)
    if not m:
        return None
    try:
        r = requests.get(f"https://www.instagram.com/p/{m.group(1)}/embed/captioned/",
                         headers={"User-Agent": ua, "Accept-Language": "de-DE,de;q=0.9"}, timeout=30)
        r.raise_for_status()
    except requests.RequestException:
        return None
    soup = BeautifulSoup(r.text, "html.parser")
    cap = soup.select_one(".Caption")
    if not cap:
        return None
    acc = cap.select_one(".CaptionUsername")
    account = acc.get_text(strip=True) if acc else None
    for t in cap.select(".CaptionUsername, .CaptionComments"):
        t.decompose()
    for br in cap.find_all("br"):
        br.replace_with("\n")
    beschreibung = html.unescape(cap.get_text()).strip()
    if not beschreibung:
        return None
    img = soup.select_one("img.EmbeddedMediaImage")
    return account, beschreibung, (img.get("src") if img else None)


# Zeilen aus der Instagram-Oberfläche, die auf Screenshots mitgelesen werden
UI_ZEILE = re.compile(r"(gefällt|likes?\b|kommentar|antworten|folgen\b|follow|original-audio|original audio|"
                      r"übersetzung|mehr ansehen|\bmehr\b$|gesponsert|vor \d+ (tag|woche|std|min))", re.I)


def _sauber(z: str) -> str:
    z = re.sub(r"^\s*(\d{1,2})\ufe0f?\u20e3\s*", r"\1. ", z)  # 1️⃣ → „1. “
    # Aufzählungspunkte, die die Texterkennung als «, ©, e, o … liest
    z = re.sub(r"^\s*(?:[«»©®°~=+]|[eoa](?=\s+\d))\s*", "", z)
    return re.sub(r"\s{2,}", " ", EMOJI.sub("", AUFZAEHLUNG.sub("", z))).strip()


def rezept_aus_text(text: str) -> tuple[list[str], list[str]]:
    """Zutaten (mit „# Gruppe“-Einträgen) und Schritte aus einer Beitragsbeschreibung."""
    zutaten: list[str] = []
    schritte: list[str] = []
    modus = None
    nummeriert = False
    for roh in text.splitlines():
        roh = roh.strip()
        z = _sauber(roh)
        if not z or re.fullmatch(r"(#[\w-]+\s*)+|[.\s]+", z):
            continue
        buchstaben = re.search(r"[A-Za-zÄÖÜäöüß]{3}", z) or (MENGE.match(z) and re.search(r"[A-Za-zÄÖÜäöüß]{2}", z))
        if not buchstaben or (UI_ZEILE.search(z) and len(z) < 40):
            continue  # Statusleiste, Likes, „Original-Audio“ … von Screenshots
        kopf = z.rstrip(":").strip()
        kurz = len(kopf) <= 60
        if kurz and ZUTATEN_KOPF.search(kopf) and not MENGE.match(kopf):
            modus = "z"
            continue
        if kurz and SCHRITTE_KOPF.search(kopf) and not SCHRITT_NR.match(z):
            modus = "s"
            continue
        if modus == "z":
            if z.endswith(":") and len(z) <= 40:
                zutaten.append("# " + kopf)  # Untergruppe, z. B. „Für die Soße:“
            elif SCHRITT_NR.match(z) and zutaten:
                modus = "s"
                schritte.append(SCHRITT_NR.sub("", z))
            elif len(z) <= 120:
                zutaten.append(z)
            else:
                modus = None  # langer Fließtext: Zutatenliste ist vorbei
        elif modus == "s" or SCHRITT_NR.match(z):
            modus = "s"
            if SCHRITT_NR.match(z):
                nummeriert = True
                schritte.append(SCHRITT_NR.sub("", z))
            elif nummeriert and schritte:
                schritte[-1] += " " + z  # umbrochene Zeile gehört zum vorigen Schritt
            else:
                schritte.append(z)
        elif MENGE.match(z) and len(z) <= 80:
            zutaten.append(z)  # Zutatenliste ohne Überschrift
        elif zutaten and len(z.split()) >= 4:
            modus = "s"  # Fließtext nach einer Zutatenliste ohne Überschriften: die Zubereitung
            schritte.append(z)
    schritte = [HASHTAGS.sub("", s).strip() for s in schritte]
    schritte = [s for s in schritte if len(s) > 3]
    zutaten = [HASHTAGS.sub("", s).strip() for s in zutaten]
    zutaten = [s for s in zutaten if s and s != "#"]
    while zutaten and zutaten[-1].startswith("# "):
        zutaten.pop()
    return zutaten, schritte


def titel_aus_text(text: str, account: str | None = None) -> str:
    """Erste sinnvolle Zeile der Beschreibung, gekürzt."""
    for roh in text.splitlines():
        z = _sauber(roh).strip(" :!-–")
        if (len(z) < 4 or z.startswith("#") or ZUTATEN_KOPF.search(z) and len(z) < 30
                or not re.search(r"[A-Za-zÄÖÜäöüß]{4}", z) or UI_ZEILE.search(z) or MENGE.match(z)
                or re.fullmatch(r"[\w.]+", z) and "." in z):  # Kontoname wie koch.mit.lisa
            continue
        z = HASHTAGS.sub("", z).strip()
        z = re.split(r"(?<=[.!?])\s", z)[0].strip(" .!?")
        if len(z) >= 4:
            return z if len(z) <= 70 else z[:67].rsplit(" ", 1)[0] + " …"
    return f"Rezept von @{account}" if account else "Instagram-Rezept"


def portionen_aus_text(text: str) -> int | None:
    m = re.search(r"\bfür\s+(?:ca\.\s*|etwa\s*)?(\d{1,2})\s*(personen|portionen|pers\.|leute|stück)", text, re.I)
    return int(m.group(1)) if m else None


def hashtags(text: str) -> list[str]:
    return [t.lstrip("#").lower() for t in re.findall(r"#[\w-]+", text)]
