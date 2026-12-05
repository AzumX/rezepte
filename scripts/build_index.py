"""Baut app/rezepte.json aus allen rezepte/*.md (läuft in der GitHub Action vor dem Deploy)."""
import json
import sys

from rezeptlib import KATEGORIEN, LISTEN_FELDER, REZEPTE, ROOT, aufwand_aus_zeit, lese_rezept, parse_body


def main(ziel):
    rezepte, warnungen = [], []
    for pfad in sorted(REZEPTE.glob("*.md")):
        meta, body = lese_rezept(pfad)
        if not meta.get("title"):
            warnungen.append(f"{pfad.name}: kein title")
            continue
        for f in LISTEN_FELDER:
            if isinstance(meta.get(f), str):
                meta[f] = [meta[f]]
        if not meta.get("aufwand"):
            meta["aufwand"] = aufwand_aus_zeit(meta.get("zeit_gesamt"))
        for kat, werte in KATEGORIEN.items():
            v = meta.get(kat)
            for x in (v if isinstance(v, list) else [v] if v else []):
                if x not in werte:
                    warnungen.append(f"{pfad.name}: unbekannter Wert {kat}={x!r}")
        teile = parse_body(body)
        r = {k: v for k, v in meta.items() if not hasattr(v, "isoformat")}
        if meta.get("hinzugefuegt"):
            r["hinzugefuegt"] = str(meta["hinzugefuegt"])
        r["id"] = pfad.stem
        r["datei"] = f"rezepte/{pfad.name}"
        r["bilder"] = [b.replace("../", "") for b in meta.get("bilder", [])]
        r.update(teile)
        rezepte.append(r)
    ziel.write_text(json.dumps({"kategorien": KATEGORIEN, "rezepte": rezepte}, ensure_ascii=False),
                    encoding="utf-8")
    for w in warnungen:
        print("WARNUNG:", w, file=sys.stderr)
    print(f"{len(rezepte)} Rezepte -> {ziel}")


if __name__ == "__main__":
    from pathlib import Path
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "app" / "rezepte.json")
