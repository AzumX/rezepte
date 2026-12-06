"""Entfernt pruefen/pruefen_grund aus einem Rezept (aufgerufen von der GitHub Action "Rezept geprüft")."""
import re
import sys

from rezeptlib import REZEPTE


def main(rezept_id: str) -> int:
    rezept_id = rezept_id.strip()
    if not re.fullmatch(r"[a-z0-9-]+", rezept_id):
        print(f"Ungültige Rezept-ID: {rezept_id!r}", file=sys.stderr)
        return 1
    pfad = REZEPTE / f"{rezept_id}.md"
    if not pfad.exists():
        print(f"Rezept nicht gefunden: {pfad.name}", file=sys.stderr)
        return 1
    text = pfad.read_text(encoding="utf-8")
    m = re.match(r"^(---\s*\n)(.*?)(\n---\s*\n.*)$", text, re.S)
    if not m:
        return 1
    zeilen = m.group(2).split("\n")
    neu, ueberspringen = [], False
    for z in zeilen:
        if re.match(r"^pruefen(_grund)?\s*:", z):
            ueberspringen = True
            continue
        if ueberspringen and z.startswith((" ", "\t")):  # Fortsetzungszeile
            continue
        ueberspringen = False
        neu.append(z)
    if neu == zeilen:
        print("War schon geprüft.")
        return 0
    pfad.write_text(m.group(1) + "\n".join(neu) + m.group(3), encoding="utf-8")
    print(pfad)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
