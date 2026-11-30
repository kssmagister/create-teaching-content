#!/usr/bin/env python3
"""check.py -- Rauchtest fuer Units: bauen + PDF-Text gegen editorial.json pruefen.

Baut jede Unit in zwei Varianten ueber build.py (also inkl. Schema-Validierung
und PDF/UA-1) und prueft den extrahierten PDF-Text:

- Lehrerversion mit Loesungen: ALLE Inhalte muessen vorkommen (Titel,
  Rubriken, Zwischentitel, Textanfaenge, Aufgaben, Loesungen, Glossar,
  Zeitleisten, Schaubilder, Lehrerhinweise, Belege ...).
- Schuelerversion: Inhalte fuer Schueler muessen vorkommen; Lehrerhinweise,
  Loesungen und Zeitleisten-Belege duerfen NICHT vorkommen.

Verglichen wird tolerant: nur Buchstaben/Ziffern, klein, Unicode-normalisiert
(Silbentrennung, Typografie, Ligaturen und Markdown-Zeichen spielen keine
Rolle). Bei langen Texten werden nur die ersten Woerter geprueft.

Aufruf (im Container, wo Typst installiert ist):
    python check.py                      # alle units/* + tests/fixtures/*
    python check.py units/<unit> [...]   # gezielt
Exit-Code 0 = alles in Ordnung, 1 = Fehler.
"""
import argparse
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

from pypdf import PdfReader

from src import teile as tl

ROOT = Path(__file__).resolve().parent
PRAEFIX_WOERTER = 8

VARIANTEN = [
    # (Bezeichnung, build.py-Argumente, Variante, mit Loesungen)
    ("Lehrerversion + Lösungen", ["--variant", "teacher", "--solutions"], "teacher", True),
    ("Schülerversion", ["--variant", "student"], "student", False),
]


# ---- Normalisierung ------------------------------------------------------
def norm(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).lower()
    return "".join(c for c in t if c.isalnum())


def klartext(md: str) -> str:
    """Markdown grob in Lesetext verwandeln (Links -> Linktext)."""
    md = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", md)
    return md


def anfang(md: str, n: int = PRAEFIX_WOERTER) -> str:
    """Erste n Woerter des ersten Absatzes, der keine Ueberschrift ist."""
    for absatz in re.split(r"\n\s*\n", md):
        zeilen = [z for z in absatz.splitlines()
                  if z.strip() and not re.match(r"\s*#{1,6}\s", z) and not re.fullmatch(r"\s*_{3,}\s*", z)]
        if zeilen:
            return " ".join(klartext(" ".join(zeilen)).split()[:n])
    return ""


def ueberschriften(md: str) -> list:
    return [m.group(1) for m in re.finditer(r"(?m)^\s*#{1,6}\s+(.+?)\s*$", md)]


# ---- Erwartungen aus editorial.json --------------------------------------
def erwartungen(data: dict, variant: str, solutions: bool):
    """Gibt (muss, darf_nicht) zurueck, jeweils Liste von (Beschreibung, Text)."""
    teacher = variant == "teacher"
    muss, darf_nicht = [], []

    def text_block(label, md):
        for h in ueberschriften(md):
            muss.append((f"{label}: Zwischentitel", h))
        a = anfang(md)
        if a:
            muss.append((f"{label}: Textanfang", a))

    # Mit Titelbild zeigt das Cover nur die Titelzeilen; meta.titel steht dann
    # nur in der Kopfzeile, die pdf_text() entfernt.
    titelseite = data["meta"].get("titelseite", {})
    if titelseite.get("bild"):
        muss += [("Titelzeile", z) for z in titelseite.get("zeilen", [])]
    else:
        muss.append(("Titel", data["meta"]["titel"]))
    muss.append(("Abschnitt", "Inhalt"))
    for z in data["lernziele"]["kognitiv"]:
        muss.append(("Lernziel", anfang(z)))
    if data.get("lernziele_schueler"):
        muss.append(("Kasten", "Lernziele für Schüler"))
        muss += [("Lernziel für Schüler", anfang(z)) for z in data["lernziele_schueler"]]

    lh = data.get("lehrerhinweis")
    if lh:
        if teacher:  # Ueberschriften nur positiv pruefen (Wort kann auch im Text stehen)
            muss.append(("Abschnitt", "Lehrerhinweise"))
        ziel = muss if teacher else darf_nicht
        if anfang(lh["text"]):
            ziel.append(("Lehrerhinweis: Textanfang", anfang(lh["text"])))

    if data.get("vorwissen"):
        muss.append(("Rubrik", "Vorwissen"))
        text_block("Vorwissen", data["vorwissen"]["text"])
    if data.get("einleitung"):
        muss.append(("Rubrik", "Einleitung"))
        text_block("Einleitung", data["einleitung"]["text"])

    muss.append(("Rubrik", tl.haupttext_titel(data["meta"])))
    for i, blk in enumerate(data["haupttext"], 1):
        typ, lab = blk["typ"], f"Haupttext-Block {i} ({blk['typ']})"
        if typ == "text":
            text_block(lab, blk["text"])
        elif typ == "quelle":
            muss.append((lab, anfang(blk["text"])))
        elif typ == "figur":
            muss.append((lab, blk["beschriftung"]))
        elif typ == "tabelle":
            muss += [(lab + ": Kopf", k) for k in blk["kopf"]]
            if blk.get("beschriftung"):
                muss.append((lab, blk["beschriftung"]))
        elif typ == "zeitleiste":
            for e in blk["eintraege"]:
                muss.append((lab, f'{e["datum"]} {e["ereignis"]}'))
                if e.get("beleg"):
                    (muss if teacher else darf_nicht).append((lab + ": Beleg", anfang(e["beleg"])))
        elif typ == "schaubild":
            ids = {k["id"] for k in blk["knoten"]}
            muss += [(lab + ": Knoten", k["text"]) for k in blk["knoten"]]
            muss += [(lab + ": Kante", e["text"]) for e in blk.get("kanten", [])
                     if e.get("text") and e["von"] in ids and e["nach"] in ids]

    if data.get("verstaendnisfragen"):
        muss.append(("Rubrik", "Verständnisfragen"))
        muss += [("Verständnisfrage", anfang(f)) for f in data["verstaendnisfragen"]]

    aufgaben = data.get("aufgaben", [])
    if aufgaben:
        muss.append(("Rubrik", "Aufgaben"))
        muss += [(f"Aufgabe {i}", anfang(a["text"])) for i, a in enumerate(aufgaben, 1)]
    loes = [(i, a) for i, a in enumerate(aufgaben, 1) if a.get("loesung")]
    if loes:
        if solutions:
            muss.append(("Rubrik", "Lösungen"))
        ziel = muss if solutions else darf_nicht
        ziel += [(f"Lösung {i}", anfang(a["loesung"])) for i, a in loes]

    if data.get("glossar"):
        muss.append(("Rubrik", "Glossar"))
        muss += [("Glossar", g["begriff"]) for g in data["glossar"]]
    if data.get("bibliografie"):
        muss.append(("Abschnitt", "Bibliografie"))
        muss += [("Bibliografie", b["titel"]) for b in data["bibliografie"]]

    # Verbotenes, das zugleich in sichtbaren Inhalten steht (z. B. ein Beleg,
    # der auch als Quellenzitat im Haupttext vorkommt), nicht als Fehler werten.
    sichtbar = norm(json.dumps(_sichtbare_daten(data, teacher, solutions), ensure_ascii=False))
    darf_nicht = [(b, t) for b, t in darf_nicht if norm(t) not in sichtbar]
    leer = lambda xs: [(b, t) for b, t in xs if norm(t)]  # noqa: E731
    return leer(muss), leer(darf_nicht)


def _sichtbare_daten(data: dict, teacher: bool, solutions: bool) -> dict:
    """Kopie von editorial.json ohne das, was in dieser Variante fehlen soll."""
    d = json.loads(json.dumps(data))
    if not teacher:
        d.pop("lehrerhinweis", None)
        d.pop("evidenzbasis", None)
        for blk in d.get("haupttext", []):
            for e in blk.get("eintraege", []):
                e.pop("beleg", None)
    if not solutions:
        for a in d.get("aufgaben", []):
            a.pop("loesung", None)
    return d


# ---- PDF-Text ------------------------------------------------------------
def pdf_text(pdf: Path) -> str:
    """Seitentexte ohne Kopfzeile (ab Seite 2) und Seitenzahl, damit
    seitenuebergreifende Absaetze am Stueck verglichen werden koennen."""
    seiten = []
    for nr, page in enumerate(PdfReader(pdf).pages):
        zeilen = (page.extract_text() or "").splitlines()
        if nr > 0 and zeilen and zeilen[0].rstrip().endswith(("Lehrerversion", "Schülerversion")):
            zeilen = zeilen[1:]
        if zeilen and zeilen[-1].strip().isdigit():
            zeilen = zeilen[:-1]
        seiten.append("\n".join(zeilen))
    return "\n".join(seiten)


# ---- Ablauf --------------------------------------------------------------
def pruefe_unit(unit: Path) -> list:
    fehler = []
    data = json.loads((unit / "editorial.json").read_text(encoding="utf-8"))
    for bez, args, variant, solutions in VARIANTEN:
        res = subprocess.run([sys.executable, str(ROOT / "build.py"), str(unit), *args],
                             cwd=ROOT, capture_output=True, text=True)
        if res.returncode != 0:
            log = (res.stdout + res.stderr).strip().splitlines()
            fehler.append(f"{bez}: Build fehlgeschlagen\n      " + "\n      ".join(log[-12:]))
            continue
        suffix = variant + ("-loesung" if solutions else "")
        pdf = unit / "out" / f"{unit.name}-{suffix}.pdf"
        text = norm(pdf_text(pdf))
        muss, darf_nicht = erwartungen(data, variant, solutions)
        for b, t in muss:
            if norm(t) not in text:
                fehler.append(f"{bez}: fehlt – {b}: „{t}“")
        for b, t in darf_nicht:
            if norm(t) in text:
                fehler.append(f"{bez}: darf nicht vorkommen – {b}: „{t}“")
    return fehler


def main():
    ap = argparse.ArgumentParser(description="Baut Units und prüft den PDF-Text gegen editorial.json.")
    ap.add_argument("units", nargs="*", help="Unit-Ordner (Standard: units/* und tests/fixtures/*)")
    args = ap.parse_args()

    if args.units:
        units = [Path(u).resolve() for u in args.units]
    else:
        units = sorted(p.parent for pat in ("units/*/editorial.json", "tests/fixtures/*/editorial.json")
                       for p in ROOT.glob(pat))
    if not units:
        sys.exit("Keine Units mit editorial.json gefunden.")

    gesamt = 0
    for unit in units:
        if not (unit / "editorial.json").exists():
            print(f"✗ {unit.name}: editorial.json fehlt")
            gesamt += 1
            continue
        fehler = pruefe_unit(unit)
        gesamt += len(fehler)
        print(f"{'✓' if not fehler else '✗'} {unit.name}" + (f" ({len(fehler)} Fehler)" if fehler else ""))
        for f in fehler:
            print(f"    - {f}")
    print(f"\n{len(units)} Unit(s) geprüft, {gesamt} Fehler.")
    sys.exit(1 if gesamt else 0)


if __name__ == "__main__":
    main()
