#!/usr/bin/env python3
"""build.py -- baut aus einer Unit (editorial.json v2) ein PDF (Reader-Modell).

Ablauf:
  1. editorial.json laden + gegen schema/editorial.schema.json validieren
  2. Bilder (Cover + Figuren) nach out/ kopieren
  3. Typst-Quelle erzeugen (ein durchpaginiertes Dokument)
  4. mit 'typst' zu PDF kompilieren

Nutzung:
  python build.py units/001-schweiz-2wk
  python build.py units/001-schweiz-2wk --variant student
  python build.py units/001-schweiz-2wk --solutions          # Loesungs-Anhang
  python build.py units/001-schweiz-2wk --variant teacher --solutions --open
  python build.py units/001-schweiz-2wk --no-compile          # nur .typ
  python build.py units/001-schweiz-2wk --ohne lernziele,glossar   # Teile weglassen
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.markup import md_to_typst, tstr, inline
from src import schaubild as sb
from src import teile as tl
from src.bildopt import optimize_image

try:
    from src.validate import validate
except Exception:  # validate optional
    validate = None

SCHEMA = ROOT / "schema" / "editorial.schema.json"
THEME = ROOT / "templates" / "theme.typ"


def tstr_num(v):
    return tstr(str(v))


def tarr(strings):
    return "(" + "".join(tstr(s) + ", " for s in strings) + ")"


def tdict(d, keys):
    parts = []
    for k in keys:
        if k in d and d[k] not in (None, ""):
            parts.append(f"{k}: {tstr(str(d[k]))}")
    return "(" + ", ".join(parts) + ")"


def objectives_body(lo):
    out = ["*Kognitive Lernziele* \\"]
    for o in lo["kognitiv"]:
        out.append("- " + inline(o))
    if lo.get("fertigkeiten"):
        out += ["", "*Fähigkeiten* \\"] + ["- " + inline(o) for o in lo["fertigkeiten"]]
    if lo.get("metakognitiv"):
        out += ["", "*Metakognition / Reflexion* \\"] + ["- " + inline(o) for o in lo["metakognitiv"]]
    return out


def objectives_schueler_body(ziele):
    out = ["*Nach dieser Einheit kannst du …* \\"]
    out += ["- " + inline(z) for z in ziele]
    return out


def zeitleiste_typst(blk, teacher):
    """Zeitleisten-Block -> Typst. Belege nur in der Lehrerversion."""
    eintraege = blk["eintraege"]
    jahre = [e["jahr"] for e in eintraege if isinstance(e.get("jahr"), int)]
    if any(b < a for a, b in zip(jahre, jahre[1:])):
        print(f"  [Warnung] Zeitleiste '{blk.get('beschriftung', '')}': Einträge nicht chronologisch sortiert.")
    items = []
    for e in eintraege:
        beleg = tstr(e["beleg"]) if teacher and e.get("beleg") else "none"
        warn = "true" if e.get("beleg_gefunden") is False else "false"
        items.append(f'(datum: {tstr(e["datum"])}, ereignis: [{inline(e["ereignis"])}], '
                     f'beleg: {beleg}, warn: {warn}), ')
    bsc = f', beschriftung: {tstr(blk["beschriftung"])}' if blk.get("beschriftung") else ""
    return [f'#zeitleiste(({"".join(items)}){bsc})', ""]


def schaubild_typst(blk):
    """Schaubild-Block -> Typst (fletcher). Alt-Text wird aus der Struktur erzeugt."""
    kanten, warnungen = sb.pruefe(blk)
    for w in warnungen:
        print(f"  [Warnung] {w}")
    kanten = sb.entzerre_gegenkanten(kanten)

    def knotentext(t):
        return " \\ ".join(inline(z.strip()) for z in t.split("\n"))  # Typst-Zeilenumbruch

    kn = "".join(
        f'(id: {tstr(k["id"])}, text: [{knotentext(k["text"])}], zeile: {int(k["zeile"])}, '
        f'spalte: {int(k["spalte"])}, stil: {tstr(k.get("stil", "standard"))}), '
        for k in blk["knoten"])
    ka = "".join(
        f'(von: {tstr(e["von"])}, nach: {tstr(e["nach"])}, '
        f'text: {"[" + inline(e["text"]) + "]" if e.get("text") else "none"}, '
        f'marks: {tstr(sb.marks(e))}, biegung: {int(e.get("biegung", 0))}), '
        for e in kanten)
    alt = blk.get("alt") or sb.beschreibe(blk, kanten)
    bsc = f', beschriftung: {tstr(blk["beschriftung"])}' if blk.get("beschriftung") else ""
    return [f'#schaubild(({kn}), ({ka}), alt: {tstr(alt)}{bsc})', ""]


def build_typst(data, variant, solutions, figures, ohne=frozenset()):
    """figures: dict {bildname -> relativer Pfad in out/ oder None wenn fehlt}.
    ohne: Teile, die weggelassen werden (siehe src/teile.py)."""
    teacher = variant == "teacher"
    mit = lambda teil: teil not in ohne  # noqa: E731
    meta = data["meta"]
    L = ['#import "theme.typ": *', ""]
    L.append(f'#show: doc => conf(titel: {tstr(meta["titel"])}, variant: {tstr(variant)}, doc)')
    L.append("")

    # --- Cover ---
    titelseite = meta.get("titelseite", {})
    cimg = figures.get("__cover__")
    img_arg = f", bild: {tstr(cimg)}" if cimg else ""
    L.append(
        f'#cover(titel: {tstr(meta["titel"])}, fach: {tstr(meta.get("fach", ""))}, '
        f'stufe: {tstr(meta.get("stufe", ""))}, dauer: {tstr(meta.get("dauer", ""))}, '
        f'zeilen: {tarr(titelseite.get("zeilen", []))}, variant: {tstr(variant)}{img_arg}, '
        f'kicker: {tstr(titelseite.get("kicker", ""))}, autor: {tstr(titelseite.get("autor", ""))}, '
        f'klasse: {tstr(titelseite.get("klasse", ""))}, email: {tstr(titelseite.get("email", ""))})'
    )
    L.append("")

    # --- Ueberblick: Lernziele + Inhalt ---
    schueler = data.get("lernziele_schueler") if mit("lernziele_schueler") else None
    if mit("lernziele") or schueler or mit("inhaltsverzeichnis"):
        inhalt = "true" if mit("inhaltsverzeichnis") else "false"
        lz = ["["] + objectives_body(data["lernziele"]) + ["]"] if mit("lernziele") else ["none"]
        ls = ["["] + objectives_schueler_body(schueler) + ["]"] if schueler else ["none"]
        L.append("#overview(")
        L += lz + [", schueler: "] + ls + [f", inhalt: {inhalt})", ""]

    # --- Lehrerteil (nur teacher) ---
    if teacher and mit("lehrerhinweise") and (data.get("lehrerhinweis") or data.get("evidenzbasis")):
        L.append("#pagebreak()")
        L.append('#abschnitt[Lehrerhinweise]')
        L.append("")
        lh = data.get("lehrerhinweis")
        if lh:
            L.append("#teacher-box[")
            # Zwischentitel im Lehrerteil nicht ins Inhaltsverzeichnis.
            L.append("#set heading(outlined: false)")
            L.append(md_to_typst(lh["text"]))
            if lh.get("kernpunkte"):
                L += ["", "*Kernpunkte* \\"] + ["- " + inline(k) for k in lh["kernpunkte"]]
            L += ["]", ""]
        eb = data.get("evidenzbasis")
        if eb and eb.get("studien"):
            L.append('#warn-box(title: "Evidenzbasis – vor Gebrauch prüfen")[')
            L.append("Effektstärken und Studien können vom LLM stammen. Nur ✓-markierte Angaben sind geprüft. \\")
            for r in eb["studien"]:
                mark = "✓ " if r.get("geprueft") else "⚠ "
                es = r.get("effektstaerke")
                es_txt = f" (d = {es})" if es not in (None, "", "-") else ""
                L.append("- " + mark + "*" + inline(r["prinzip"]) + "*" + inline(es_txt) + " — " + inline(r["studie"]))
                if r.get("anwendung"):
                    L.append("  " + inline(r["anwendung"]))
            L += ["]", ""]

    # --- Vorwissen ---
    if mit("vorwissen") and data.get("vorwissen"):
        L.append("#rubrik[Vorwissen]")
        L.append("#prior-box[")
        L.append(md_to_typst(data["vorwissen"]["text"]))
        L += ["]", ""]

    # --- Einleitung ---
    if mit("einleitung") and data.get("einleitung"):
        L.append("#rubrik[Einleitung]")
        L.append(md_to_typst(data["einleitung"]["text"]))
        L.append("")

    # --- Haupttext (Bloecke) ---
    if mit("haupttext"):
        L.append(f"#rubrik[{inline(tl.haupttext_titel(meta))}]")
        L.append("")
    for blk in (data["haupttext"] if mit("haupttext") else []):
        typ = blk["typ"]
        if typ == "text":
            L.append(md_to_typst(blk["text"]))
            L.append("")
        elif typ == "quelle":
            args = []
            if blk.get("autor"):
                args.append(f'autor: {tstr(blk["autor"])}')
            if blk.get("titel"):
                args.append(f'titel: {tstr(blk["titel"])}')
            head = "#quelle(" + ", ".join(args) + (", " if args else "") + ")["
            L.append(head if args else "#quelle[")
            L.append(md_to_typst(blk["text"]))
            L += ["]", ""]
        elif typ == "figur":
            rel = figures.get(blk["bild"])
            if rel is None:
                L += [f"#warn-box[Fehlendes Bild: `{blk['bild']}` (nicht in images/).]", ""]
                continue
            q = f', quelle: {tstr(blk["quelle"])}' if blk.get("quelle") else ""
            b = f', breite: {blk["breite"]}' if blk.get("breite") else ""
            # PDF/UA-1 verlangt Alt-Text; Rueckfall auf die Beschriftung.
            alt = blk.get("alt") or blk.get("beschriftung") or blk["bild"]
            if not blk.get("alt"):
                print(f"  [Hinweis] Bild '{blk['bild']}' ohne 'alt' - Beschriftung dient als Alt-Text.")
            L.append(f'#abbildung({tstr(rel)}, beschriftung: {tstr(blk.get("beschriftung",""))}, alt: {tstr(alt)}{q}{b})')
            L.append("")
        elif typ == "tabelle":
            kopf = tarr(blk["kopf"])
            zeilen = "(" + "".join("(" + "".join(tstr(c) + ", " for c in row) + "), " for row in blk["zeilen"]) + ")"
            bsc = f', beschriftung: {tstr(blk["beschriftung"])}' if blk.get("beschriftung") else ""
            L.append(f"#tabelle(kopf: {kopf}, zeilen: {zeilen}{bsc})")
            L.append("")
        elif typ == "zeitleiste":
            L += zeitleiste_typst(blk, teacher)
        elif typ == "schaubild":
            L += schaubild_typst(blk)

    # --- Verstaendnisfragen ---
    if mit("verstaendnisfragen") and data.get("verstaendnisfragen"):
        L.append("#rubrik[Verständnisfragen]")
        # Kein Kastentitel: die Rubrik heisst bereits so.
        L.append("#questions-box[")
        L.append("#set enum(numbering: \"1.\")")
        for f in data["verstaendnisfragen"]:
            L.append("+ " + inline(f))
        L += ["]", ""]

    # --- Aufgaben ---
    aufgaben = data.get("aufgaben", [])
    if mit("aufgaben") and aufgaben:
        L.append("#rubrik[Aufgaben]")
        L.append("")
        for i, a in enumerate(aufgaben, 1):
            L.append(f'#aufgabe({i}, {a["afb"]})[')
            L.append(md_to_typst(a["text"]))
            L += ["]", ""]

    # --- Glossar ---
    if mit("glossar") and data.get("glossar"):
        arr = "(" + "".join(tdict(e, ["begriff", "definition"]) + ", " for e in data["glossar"]) + ")"
        L.append("#rubrik[Glossar]")
        L.append(f"#glossar({arr})")
        L.append("")

    # --- Loesungen (nur mit --solutions) ---
    if solutions:
        loes = [(i, a) for i, a in enumerate(aufgaben, 1) if a.get("loesung")]
        if loes:
            L.append("#rubrik[Lösungen]")
            L.append("#set enum(numbering: \"1.\")")
            for i, a in loes:
                L.append(f"{i}. " + inline(a["loesung"]))
            L.append("")

    # --- Apparat: Bibliografie + Verzeichnisse ---
    if mit("bibliografie") and data.get("bibliografie"):
        arr = "(" + "".join(tdict(e, ["autor", "titel", "jahr", "ort", "verlag", "url"]) + ", " for e in data["bibliografie"]) + ")"
        L.append("#pagebreak(weak: true)")
        L.append('#abschnitt[Bibliografie]')
        L.append(f"#bibliografie({arr})")
        L.append("")
    if mit("verzeichnisse"):
        L.append("#bildverzeichnis()")
        L.append("#tabellenverzeichnis()")
    L.append("")
    return "\n".join(L)


def copy_images(unit, data, out_dir, optimize=True):
    """Stellt Cover- und Figur-Bilder in out/ bereit. Gibt {name -> rel. Pfad|None}.

    optimize=True (Default) schreibt verkleinerte/neu komprimierte Build-Kopien
    (src/bildopt.py); die Originale in units/<unit>/images/ bleiben unberuehrt.
    optimize=False kopiert verbatim (Notausgang --no-image-opt)."""
    figures = {}
    img_dir = out_dir / "img"

    def stage(src, dst_dir, stem):
        """Legt src als dst_dir/<stem+Endung> ab (optimiert oder verbatim),
        gibt den geschriebenen Dateinamen zurueck."""
        if optimize:
            return optimize_image(src, dst_dir, stem)
        name = stem + src.suffix.lower()
        shutil.copyfile(src, dst_dir / name)
        return name

    # Cover
    cb = data["meta"].get("titelseite", {}).get("bild")
    if cb:
        src = unit / "images" / cb
        if src.exists():
            dst = stage(src, out_dir, "cover")
            figures["__cover__"] = dst
        else:
            print(f"  [Warnung] Titelbild '{cb}' nicht gefunden (units/<unit>/images/).")
    # Figuren
    fig_names = [b["bild"] for b in data.get("haupttext", []) if b.get("typ") == "figur"]
    if fig_names:
        img_dir.mkdir(exist_ok=True)
    for name in fig_names:
        src = unit / "images" / name
        if src.exists():
            out_name = stage(src, img_dir, Path(name).stem)
            figures[name] = f"img/{out_name}"
        else:
            figures[name] = None
            print(f"  [Warnung] Bild '{name}' nicht in images/ gefunden.")
    return figures


def main():
    ap = argparse.ArgumentParser(description="Baut eine Unterrichtseinheit zu PDF.")
    ap.add_argument("unit")
    ap.add_argument("--variant", choices=["teacher", "student"], default="teacher")
    ap.add_argument("--solutions", action="store_true", help="Loesungs-Anhang einfuegen")
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--no-compile", action="store_true")
    ap.add_argument("--ohne", default="", metavar="TEILE",
                    help="Teile weglassen, kommagetrennt: " + ",".join(tl.SCHLUESSEL))
    ap.add_argument("--no-pdfua", action="store_true",
                    help="Ohne PDF/UA-1-Pruefung kompilieren (Notausgang, falls Typst den Build ablehnt)")
    ap.add_argument("--no-image-opt", action="store_true",
                    help="Bilder verbatim einbetten statt verkleinern (Notausgang)")
    args = ap.parse_args()

    try:
        ohne = tl.parse_ohne(args.ohne)
    except ValueError as e:
        sys.exit(f"FEHLER: {e}")

    unit = Path(args.unit).resolve()
    ed_path = unit / "editorial.json"
    if not ed_path.exists():
        sys.exit(f"FEHLER: {ed_path} nicht gefunden.")
    data = json.loads(ed_path.read_text(encoding="utf-8"))

    if validate is not None:
        errors, warnings = validate(data, SCHEMA)
        for w in warnings:
            print(f"  [Warnung] {w}")
        if errors:
            print("FEHLER: editorial.json entspricht nicht dem Schema:")
            for e in errors:
                print(f"  - {e}")
            sys.exit(1)

    out_dir = unit / "out"
    out_dir.mkdir(exist_ok=True)
    shutil.copyfile(THEME, out_dir / "theme.typ")
    figures = copy_images(unit, data, out_dir, optimize=not args.no_image_opt)

    if ohne:
        print(f"  Ohne: {', '.join(sorted(ohne))}")
    typ = build_typst(data, args.variant, args.solutions, figures, ohne)
    suffix = tl.datei_suffix(args.variant, args.solutions, ohne)
    main_typ = out_dir / f"main-{suffix}.typ"
    main_typ.write_text(typ, encoding="utf-8")
    print(f"  Typst geschrieben: {main_typ}")

    if args.no_compile:
        print("  --no-compile gesetzt: kein PDF erzeugt.")
        return

    if shutil.which("typst") is None:
        print("\nFEHLER: 'typst' nicht gefunden. Installieren: winget install --id Typst.Typst")
        sys.exit(2)

    pdf = out_dir / f"{unit.name}-{suffix}.pdf"
    cmd = ["typst", "compile", "--font-path", str(ROOT / "assets" / "fonts"),
           # Gebuendelte Pakete (fletcher, cetz): kein Download, reproduzierbar.
           "--package-cache-path", str(ROOT / "assets" / "typst-packages")]
    if not args.no_pdfua:
        # Barrierefreies PDF: Typst prueft Alt-Texte, Ueberschriften-Hierarchie, Sprache, Titel.
        cmd += ["--pdf-standard", "ua-1"]
    cmd += [str(main_typ), str(pdf)]
    res = subprocess.run(cmd)
    if res.returncode != 0:
        sys.exit(res.returncode)
    print(f"\nFertig: {pdf}")

    if args.open:
        try:
            import os
            os.startfile(pdf)
        except AttributeError:
            subprocess.run(["xdg-open", str(pdf)])


if __name__ == "__main__":
    main()
