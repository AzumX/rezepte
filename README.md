# Rezepte

Meine Rezeptdatenbank – eine Markdown-Datei pro Rezept, dazu eine Web-App fürs Handy.

**App:** https://azumx.github.io/rezepte/ (auf Android in Chrome öffnen → Menü → „Zum Startbildschirm hinzufügen“)

## Neues Rezept hinzufügen

- **Per Link:** In der App auf **＋** tippen, Link einfügen → GitHub-Formular → *Create*. Ein paar Minuten später ist das Rezept da.
- **Per Teilen (Android):** Ist die App installiert, erscheint sie im „Teilen“-Menü. Rezeptseite teilen → *Rezepte* wählen.
- **Von Hand:** Neue Datei in `rezepte/` anlegen (Vorlage: eine vorhandene Datei kopieren).

Funktioniert am besten mit Rezept-Webseiten (Chefkoch, Lecker, Kitchen Stories, Blogs …). Bei Instagram/TikTok wird ein Platzhalter angelegt.

## Aufbau

```
rezepte/<name>.md     ein Rezept: YAML-Frontmatter + Markdown (Obsidian-kompatibel)
bilder/<name>/        Original-Screenshots bzw. Titelbild
app/                  Web-App (statisch, GitHub Pages)
scripts/              Index bauen, Import per URL, Import aus Screenshots
```

### Rezeptformat

```yaml
---
title: Blumenkohl-Bolognese
gang: Hauptgericht            # Frühstück, Vorspeise, Suppe, Salat, Hauptgericht, Beilage, Soße & Dip, Snack, Dessert, Kuchen & Gebäck, Brot & Brötchen, Getränk
kueche: Italienisch           # Deutsch, Italienisch, Mediterran, Asiatisch, Indisch, Orientalisch, Mexikanisch, Amerikanisch, International
ernaehrung: [vegetarisch, vegan]   # + glutenfrei, laktosefrei, low carb, high protein
aufwand: schnell              # schnell (≤30 Min.), mittel (≤60), aufwendig
saison: [Herbst]              # Frühling, Sommer, Herbst, Winter, Weihnachten, ganzjährig
hauptzutat: Gemüse            # Fleisch, Geflügel, Fisch & Meeresfrüchte, Pasta, Reis, Kartoffeln, Gemüse, Hülsenfrüchte, Eier, Käse, Tofu, Obst, Schokolade
geraet: [One Pot]             # Backofen, Airfryer, Thermomix, Slow Cooker, Grill, One Pot, Ohne Kochen
tags: [blumenkohl, nudeln]
portionen: 4
zeit_gesamt: 20               # Minuten
quelle: https://…
pruefen: true                 # noch nicht kontrolliert
---
## Zutaten
- 1 Blumenkohl
- 800 g stückige Tomaten
### Für die Soße            (optionale Zwischenüberschrift)
- …
## Zubereitung
1. …
## Notizen
```

Die Mengen werden automatisch erkannt („1 ½ EL“, „2-3 Zehen“, „200ml“) – so funktionieren Portionsrechner und Einkaufsliste.

## Einrichtung (einmalig)

1. Repo öffentlich machen (Settings → General → Danger Zone → Change visibility).
2. Settings → Pages → Source: **GitHub Actions**.
