"""Erzeugt für jedes Rezept eine eigene statische Seite r/<id>.html mit schema.org-Recipe (inkl. Nährwerten).

So können Kalorien-Apps mit Rezept-Import per Link (MyFitnessPal, Cronometer, Yazio …) das Rezept einlesen.
Menschen werden per JavaScript direkt in die App weitergeleitet.
Aufruf: python scripts/build_seiten.py <site-ordner> <basis-url>
"""
import html
import json
import sys
from pathlib import Path

NW = {"kcal": ("calories", "kcal"), "fett": ("fatContent", "g"), "kohlenhydrate": ("carbohydrateContent", "g"),
      "zucker": ("sugarContent", "g"), "ballaststoffe": ("fiberContent", "g"), "eiweiss": ("proteinContent", "g")}


def main(site: Path, basis: str):
    daten = json.loads((site / "rezepte.json").read_text(encoding="utf-8"))
    ziel = site / "r"
    ziel.mkdir(exist_ok=True)
    for r in daten["rezepte"]:
        ld = {
            "@context": "https://schema.org", "@type": "Recipe", "name": r["title"],
            "recipeYield": f'{r.get("portionen") or 1} {r.get("portionen_einheit") or "Portionen"}',
            "recipeIngredient": [z["text"] for z in r.get("zutaten", [])],
            "recipeInstructions": [{"@type": "HowToStep", "text": s} for s in r.get("schritte", [])],
            "recipeCategory": r.get("gang"), "recipeCuisine": r.get("kueche"),
            "keywords": ", ".join(r.get("tags") or []),
        }
        if r.get("bilder") and not r.get("privat"):
            ld["image"] = [basis + b for b in r["bilder"]]
        if r.get("zeit_gesamt"):
            ld["totalTime"] = f'PT{r["zeit_gesamt"]}M'
        nw = r.get("naehrwerte")
        if nw:
            n = {"@type": "NutritionInformation"}
            if nw.get("portion_g"):
                n["servingSize"] = f'{nw["portion_g"]} g'
            for k, (feld, einheit) in NW.items():
                if nw["pro_portion"].get(k) is not None:
                    n[feld] = f'{nw["pro_portion"][k]} {einheit}'
            ld["nutrition"] = n
        e = html.escape
        zutaten = "".join(f"<li>{e(z['text'])}</li>" for z in r.get("zutaten", []))
        schritte = "".join(f"<li>{e(s)}</li>" for s in r.get("schritte", []))
        nw_html = ""
        if nw:
            nw_html = "<h2>Nährwerte pro Portion</h2><ul>" + "".join(
                f"<li>{k}: {nw['pro_portion'].get(k)} {ein}</li>" for k, (_, ein) in NW.items()) + "</ul>"
        app = f"../#/r/{r['id']}"
        seite = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(r['title'])}</title>
<link rel="canonical" href="{e(basis)}r/{e(r['id'])}.html">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>
<script>location.replace({json.dumps(app)});</script>
</head><body>
<h1>{e(r['title'])}</h1>
<p><a href="{e(app)}">In der Rezepte-App öffnen</a></p>
<h2>Zutaten ({e(ld['recipeYield'])})</h2><ul>{zutaten}</ul>
<h2>Zubereitung</h2><ol>{schritte}</ol>
{nw_html}
</body></html>
"""
        (ziel / f"{r['id']}.html").write_text(seite, encoding="utf-8")
    print(f"{len(daten['rezepte'])} Rezeptseiten -> {ziel}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "https://azumx.github.io/rezepte/")
