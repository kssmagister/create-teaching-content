#!/usr/bin/env python3
"""slides.py -- baut aus einer Unit (editorial.json v2) einen MARP-Foliensatz.

Dritter Renderer neben build.py (PDF/Typst) und export.py (DOCX/EPUB/ODT via
Pandoc). Gleiche Philosophie ("File Contract"): das LLM erzeugt nur Struktur
(hier das Feld `folien` in editorial.json, via agent.py --folien), dieser
Renderer ist deterministisch.

Ablauf:
  1. editorial.json laden + gegen schema/editorial.schema.json validieren.
  2. Aus meta + lernziele_schueler + folien ein MARP-Markdown erzeugen
     (Titelfolie und Lernziel-Agenda deterministisch aus meta, danach die
     vom LLM destillierten Folien). Bilder werden als data-URI eingebettet,
     damit die HTML-Datei vollstaendig eigenstaendig/portabel ist.
  3. Mit 'marp' (marp-cli) zu einer HTML-Praesentation kompilieren.

Die .slides.md bleibt als portables Artefakt liegen: sie laesst sich in jeder
MARP-Installation (VS-Code-Extension, lokale marp-cli) weiter bearbeiten und
nach PDF/PPTX exportieren.

Nutzung:
  python slides.py units/002-hellenismus
  python slides.py units/002-hellenismus --no-compile    # nur .slides.md
"""
import argparse
import base64
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

try:
    from src.validate import validate
except Exception:  # validate optional
    validate = None

SCHEMA = ROOT / "schema" / "editorial.schema.json"
SEP = "\n\n---\n\n"

_MIME = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
}

# Inline-Theme (Hausfarben/-fonts wie templates/theme.typ). Die Fonts werden
# ueber /fonts (gleiche Origin wie der Webserver) geladen; beim Praesentieren
# ueber den Server greifen sie, offline faellt es sauber auf Serif/Sans zurueck.
THEME = """\
<style>
@font-face{font-family:'Spectral';src:url('/fonts/Spectral-Regular.ttf') format('truetype');font-weight:400;font-display:swap}
@font-face{font-family:'Spectral';src:url('/fonts/Spectral-SemiBold.ttf') format('truetype');font-weight:600;font-display:swap}
@font-face{font-family:'Spectral';src:url('/fonts/Spectral-Bold.ttf') format('truetype');font-weight:700;font-display:swap}
@font-face{font-family:'Spectral';src:url('/fonts/Spectral-Italic.ttf') format('truetype');font-weight:400;font-style:italic;font-display:swap}
@font-face{font-family:'Libre Franklin';src:url('/fonts/LibreFranklin.ttf') format('truetype');font-weight:400 700;font-display:swap}
:root{--accent:#2c5282;--ink:#1f2933;--muted:#5b6b7a;--soft:#eef3f8;--line:#d5dbe1}
section{font-family:'Spectral',Georgia,serif;color:var(--ink);background:#fff;padding:56px 72px;font-size:27px;line-height:1.42}
section h1,section h2,section h3{font-family:'Spectral',Georgia,serif;color:var(--ink);font-weight:700;line-height:1.12}
section h1{font-size:52px;margin:0 0 .3em}
section h2{font-size:38px;border-bottom:3px solid var(--accent);padding-bottom:.22em;margin:0 0 .6em}
section h3{font-size:30px}
section ul,section ol{margin:.2em 0 0;padding-left:1.1em}
section li{margin:.34em 0}
section strong{color:var(--accent);font-weight:700}
section em{font-style:italic}
section a{color:var(--accent)}
.kicker{font-family:'Libre Franklin',sans-serif;font-size:20px;letter-spacing:.13em;text-transform:uppercase;color:var(--accent);font-weight:700}
.meta{font-family:'Libre Franklin',sans-serif;font-size:22px;color:var(--muted);margin-top:.7em}
.lead-in{font-family:'Libre Franklin',sans-serif;font-size:22px;color:var(--muted);margin:0 0 .4em}
img{display:block;margin:.2em auto}
figcaption,.cap{font-family:'Libre Franklin',sans-serif;font-size:19px;color:var(--muted);text-align:center;margin-top:.5em}
.cite{font-family:'Libre Franklin',sans-serif;font-size:21px;color:var(--muted);margin-top:.8em}
section blockquote{font-size:33px;font-style:italic;border-left:6px solid var(--accent);padding-left:.6em;margin:0;color:var(--ink)}
section.lead{display:flex;flex-direction:column;justify-content:center;background:linear-gradient(135deg,#f7fafc,#eef3f8)}
section.lead h1{font-size:58px}
section.quote{background:var(--soft)}
section.part{display:flex;flex-direction:column;justify-content:center;background:var(--accent);color:#fff}
section.part h1,section.part h2{color:#fff;border:0}
section.part .meta{color:rgba(255,255,255,.85)}
section::after{font-family:'Libre Franklin',sans-serif;color:var(--muted);font-size:16px}
section footer{font-family:'Libre Franklin',sans-serif;font-size:15px;color:var(--muted)}
</style>
"""


def _esc_html(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def data_uri(path: Path) -> str | None:
    mime = _MIME.get(path.suffix.lower())
    if mime is None or not path.is_file():
        return None
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _bild(unit: Path, name: str, hoehe: str = "460px") -> str | None:
    """MARP-Bild als eingebettetes data-URI; None wenn Datei fehlt."""
    uri = data_uri(unit / "images" / name)
    if uri is None:
        print(f"  [Warnung] Bild '{name}' nicht in images/ gefunden - Folie ohne Bild.")
        return None
    return f"![h:{hoehe}]({uri})"


def _titelfolie(meta: dict, unit: Path) -> str:
    titelseite = meta.get("titelseite", {}) or {}
    kicker = titelseite.get("kicker") or " · ".join(
        x for x in [meta.get("fach"), meta.get("stufe")] if x)
    L = ["<!-- _class: lead -->", "<!-- _paginate: false -->", '<!-- _footer: "" -->', ""]
    if kicker:
        L.append(f'<span class="kicker">{_esc_html(kicker)}</span>')
        L.append("")
    L.append(f'# {meta["titel"]}')
    fuss = " · ".join(x for x in [titelseite.get("autor"), meta.get("dauer")] if x)
    if fuss:
        L += ["", f'<div class="meta">{_esc_html(fuss)}</div>']
    return "\n".join(L)


def _agenda(ziele: list) -> str:
    L = ["## Lernziele", "", '<div class="lead-in">Nach dieser Einheit kannst du …</div>', ""]
    L += ["- " + z for z in ziele]
    return "\n".join(L)


def folie_md(f: dict, unit: Path) -> str | None:
    """Eine folien-Struktur -> MARP-Markdown fuer eine Folie."""
    typ = f.get("typ")
    L = []
    if typ == "abschnitt":
        L += ["<!-- _class: part -->", "", f'# {f["titel"]}']
        if f.get("untertitel"):
            L += ["", f'<div class="meta">{_esc_html(f["untertitel"])}</div>']
    elif typ == "inhalt":
        L.append(f'## {f["titel"]}')
        punkte = f.get("stichpunkte", [])
        if punkte:
            L.append("")
            L += ["- " + p for p in punkte]
    elif typ == "zitat":
        L += ["<!-- _class: quote -->", "", "> " + "\n> ".join(f["text"].splitlines())]
        if f.get("quelle"):
            L += ["", f'<div class="cite">— {_esc_html(f["quelle"])}</div>']
    elif typ == "figur":
        if f.get("titel"):
            L += [f'## {f["titel"]}', ""]
        bild = _bild(unit, f["bild"])
        if bild is None:
            return None
        L.append(bild)
        if f.get("bildunterschrift"):
            L.append(f'<div class="cap">{_esc_html(f["bildunterschrift"])}</div>')
    else:
        return None
    if f.get("notizen"):
        L += ["", f"<!-- {f['notizen']} -->"]
    return "\n".join(L)


def build_marp(data: dict, unit: Path) -> str:
    meta = data["meta"]
    folien = data.get("folien") or []
    fm = [
        "---", "marp: true", "paginate: true", 'lang: "de"',
        f'footer: "{meta.get("titel", "").replace(chr(34), "")}"', "---", "",
        THEME,
    ]
    slides = [_titelfolie(meta, unit)]
    if data.get("lernziele_schueler"):
        slides.append(_agenda(data["lernziele_schueler"]))
    for f in folien:
        md = folie_md(f, unit)
        if md:
            slides.append(md)
    return "\n".join(fm) + "\n" + SEP.join(slides) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Baut aus einer Unit einen MARP-Foliensatz (HTML).")
    ap.add_argument("unit")
    ap.add_argument("--no-compile", action="store_true", help="nur .slides.md, kein HTML")
    ap.add_argument("--open", action="store_true")
    args = ap.parse_args()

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

    if not data.get("folien"):
        sys.exit("FEHLER: In editorial.json fehlt das Feld `folien`. Zuerst erzeugen: "
                 "python agent.py units/<unit> --folien (oder im UI 'Folien erzeugen').")

    out_dir = unit / "out"
    out_dir.mkdir(exist_ok=True)
    md_path = out_dir / f"{unit.name}-slides.md"
    md_path.write_text(build_marp(data, unit), encoding="utf-8")
    print(f"  MARP-Markdown geschrieben: {md_path}")

    if args.no_compile:
        print("  --no-compile gesetzt: kein HTML erzeugt.")
        return

    if shutil.which("marp") is None:
        sys.exit("FEHLER: 'marp' (marp-cli) nicht gefunden. Im Container enthalten; "
                 "lokal: npm i -g @marp-team/marp-cli.")

    out_path = out_dir / f"{unit.name}-slides.html"
    cmd = ["marp", str(md_path), "-o", str(out_path), "--html"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print((res.stdout + res.stderr).strip())
        sys.exit(res.returncode)
    print(f"\nFertig: {out_path}")

    if args.open:
        try:
            import os
            os.startfile(out_path)  # noqa: S606 (nur lokal/Windows)
        except AttributeError:
            subprocess.run(["xdg-open", str(out_path)])


if __name__ == "__main__":
    main()
